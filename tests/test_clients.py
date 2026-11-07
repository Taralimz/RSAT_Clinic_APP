"""All people, numbers and dates here are fictional."""
import re
from datetime import date
from pathlib import Path

import pytest
from django.conf import settings
from django.core.exceptions import FieldError, PermissionDenied
from django.db import connection

from clients.models import Client, ClientPII
from clients.services import (
    LAYER_NAME_OR_PHONE,
    LAYER_NATIONAL_ID,
    LAYER_UIC,
    VIEW_MATCH,
    ClientIdentity,
    UnconfirmedMatches,
    find_matches,
    link_existing_client,
    register_client,
    reveal_pii,
    update_client_identity,
)
from core.context import SiteScopeRequired, actor_context, site_scope
from core.fields import EncryptedTextField
from core.models import AuditLog

BIRTH = date(2000, 3, 5)
PERSON = ClientIdentity(
    first_name="กมล",
    last_name="รักดี",
    nickname="ก้อน",
    national_id="0-0000-00000-00-1",
    phone="0800000001",
    line_id="fictional_line",
    birth_date=BIRTH,
    sex_at_birth="code_a",
    gender_identity="code_b",
)
OTHER_PERSON = ClientIdentity(first_name="กมล", last_name="รับทราบ", birth_date=BIRTH)


@pytest.fixture(autouse=True)
def staff(member, site_a, site_b):
    """A Counselor at both sites, acting by default in these tests."""
    user = member("fictional_staff", site_a, "CNS")
    member("fictional_staff", site_b, "CNS")
    with actor_context(user.pk):
        yield user


@pytest.fixture
def client_a(site_a):
    with site_scope({site_a.pk}):
        return register_client(PERSON, site_a)


def test_registration_generates_uic_and_splits_pii(client_a, site_a):
    assert client_a.uic == "กร050343"
    assert client_a.birth_year == 2000
    assert client_a.nickname == "ก้อน"
    with site_scope({site_a.pk}):
        assert reveal_pii(client_a.pk)["first_name"] == "กมล"


def test_client_table_has_no_direct_identifiers():
    names = {field.name for field in Client._meta.get_fields()}
    assert not names & {"first_name", "last_name", "national_id", "phone", "line_id"}


def test_sex_and_gender_are_separate_and_kp_is_not_stored_on_client(client_a):
    assert client_a.sex_at_birth == "code_a"
    assert client_a.gender_identity == "code_b"
    assert "kp" not in {field.name for field in Client._meta.get_fields()}


def test_pii_is_encrypted_in_the_database(client_a):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT first_name, national_id, phone, birth_date, national_id_hash "
            "FROM client_pii WHERE client_id = %s",
            [client_a.pk],
        )
        row = " ".join(cursor.fetchone())
    for plain in ("กมล", "0000000000001", "0800000001", "2000-03-05"):
        assert plain not in row


def test_loaded_pii_stays_sealed_until_revealed(client_a, site_a):
    with site_scope({site_a.pk}):
        pii = ClientPII.objects.get(client=client_a)
    assert "กมล" not in str(pii.first_name)


def test_encrypted_field_cannot_be_searched(client_a, site_a):
    with site_scope({site_a.pk}), pytest.raises(FieldError):
        ClientPII.objects.filter(first_name="กมล").exists()


def test_every_encrypted_field_is_kept_out_of_audit_log():
    for field in ClientPII._meta.fields:
        if isinstance(field, EncryptedTextField):
            assert field.attname in ClientPII.audit_sensitive_fields
            assert field.name in ClientPII.ENCRYPTED_FIELDS


def test_pii_never_appears_in_audit_log(client_a):
    logged = " ".join(str(entry.changes) for entry in AuditLog.objects.all())
    for plain in ("กมล", "ก้อน", "0000000000001", "0800000001", "fictional_line"):
        assert plain not in logged


def test_reveal_is_audited_with_actor_and_reason(client_a, site_a, user_a):
    with actor_context(user_a.pk, "192.0.2.30"), site_scope({site_a.pk}):
        reveal_pii(client_a.pk, reason="ตรวจสิทธิ")
    entry = AuditLog.objects.filter(action="view_pii").get()
    assert entry.user == user_a
    assert entry.ip_address == "192.0.2.30"
    assert entry.detail == "ตรวจสิทธิ"


def test_no_pii_is_returned_if_audit_fails(client_a, site_a, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("clients.services.audit.log_access", fail)
    with site_scope({site_a.pk}), pytest.raises(RuntimeError):
        reveal_pii(client_a.pk)


def test_same_identity_is_blocked_until_reviewed(client_a, site_a):
    with site_scope({site_a.pk}), pytest.raises(UnconfirmedMatches) as error:
        register_client(PERSON, site_a)
    assert error.value.client_ids == {client_a.pk}


def test_different_person_moves_to_next_surname_letter(client_a, site_a):
    with site_scope({site_a.pk}):
        second = register_client(OTHER_PERSON, site_a, distinct_from=[client_a.pk])
    assert second.uic == "กบ050343"


def test_returning_second_person_finds_both_candidate_uics(client_a, site_a):
    with site_scope({site_a.pk}):
        second = register_client(OTHER_PERSON, site_a, distinct_from=[client_a.pk])
        found = {match.client_id for match in find_matches(OTHER_PERSON)}
    assert found == {client_a.pk, second.pk}


def test_no_letters_left_gives_separate_code(site_a):
    person = ClientIdentity(first_name="กมล", last_name="รร", birth_date=BIRTH)
    twin = ClientIdentity(first_name="กมล", last_name="ร", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        first = register_client(person, site_a)
        second = register_client(twin, site_a, distinct_from=[first.pk])
    assert first.uic == "กร050343"
    assert second.uic.startswith("R-")


@pytest.mark.parametrize(
    "identity",
    [
        ClientIdentity(nickname="นิรนาม"),
        ClientIdentity(first_name="กมล", last_name="รักดี"),
    ],
)
def test_anonymous_or_unknown_birth_date_gets_separate_code(site_a, identity):
    with site_scope({site_a.pk}):
        client = register_client(identity, site_a)
    assert client.uic.startswith("R-")
    assert client.birth_year is None


def test_two_anonymous_clients_do_not_match_each_other(site_a):
    with site_scope({site_a.pk}):
        register_client(ClientIdentity(), site_a)
        assert find_matches(ClientIdentity()) == []
        register_client(ClientIdentity(), site_a)


def test_soft_deleted_clients_uic_is_not_reused(client_a, site_a):
    with site_scope({site_a.pk}):
        Client.objects.get(pk=client_a.pk).delete()
        replacement = register_client(
            ClientIdentity(first_name="กมล", last_name="รับทราบ", birth_date=BIRTH), site_a
        )
    assert replacement.uic == "กบ050343"


def test_layer_2_finds_same_national_id_with_different_formatting(client_a, site_a):
    probe = ClientIdentity(first_name="ปอ", last_name="นา", national_id="0000000000001")
    with site_scope({site_a.pk}):
        assert find_matches(probe)[0].layer == LAYER_NATIONAL_ID


def test_layer_1_reports_uic_match(client_a, site_a):
    probe = ClientIdentity(first_name="กิตติ", last_name="รุ่ง", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        assert find_matches(probe)[0].layer == LAYER_UIC


def test_layer_3_finds_same_phone_and_birth_date(client_a, site_a):
    probe = ClientIdentity(first_name="ปอ", last_name="นา", phone="+66 80 000 0001", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        assert find_matches(probe)[0].layer == LAYER_NAME_OR_PHONE


def test_layer_3_finds_renamed_client_despite_vowel_typos(client_a, site_a):
    """After a rename the UIC no longer reflects the name, so only layer 3 can match."""
    renamed = ClientIdentity(first_name="สมร", last_name="มนตรี", birth_date=BIRTH)
    vowel_typo = ClientIdentity(first_name="สามร", last_name="มนตร", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        update_client_identity(client_a.pk, renamed)
        match = find_matches(vowel_typo)[0]
    assert match.client_id == client_a.pk
    assert match.layer == LAYER_NAME_OR_PHONE


def test_layer_3_does_not_catch_consonant_typos(client_a, site_a):
    """Known limit: hashes cannot do true fuzzy matching on encrypted names."""
    renamed = ClientIdentity(first_name="สมร", last_name="มนตรี", birth_date=BIRTH)
    consonant_typo = ClientIdentity(first_name="สมร", last_name="นลตรี", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        update_client_identity(client_a.pk, renamed)
        assert find_matches(consonant_typo) == []


def test_same_phone_with_different_birth_date_is_not_a_match(client_a, site_a):
    probe = ClientIdentity(first_name="ปอ", last_name="นา", phone="0800000001", birth_date=date(1990, 1, 1))
    with site_scope({site_a.pk}):
        assert find_matches(probe) == []


def test_other_site_sees_only_limited_match_details(client_a, site_b):
    with site_scope({site_b.pk}):
        match = find_matches(PERSON)[0]
    assert match.uic == client_a.uic
    assert match.nickname == "ก้อน"
    assert match.home_site_name == "สาขาสมมติ A"
    assert set(vars(match)) == {"client_id", "uic", "layer", "nickname", "home_site_name"}


def test_match_lookup_is_audited(client_a, site_b, staff):
    earlier_count = AuditLog.objects.filter(action=VIEW_MATCH).count()
    with site_scope({site_b.pk}):
        find_matches(PERSON)
    entries = AuditLog.objects.filter(action=VIEW_MATCH)
    assert entries.count() == earlier_count + 1
    assert entries.last().user == staff
    assert entries.last().object_pk == str(client_a.pk)


def test_other_site_cannot_read_client_before_linking(client_a, site_b):
    with site_scope({site_b.pk}):
        assert not Client.objects.filter(pk=client_a.pk).exists()
        with pytest.raises(Client.DoesNotExist):
            reveal_pii(client_a.pk)


def test_confirmed_link_gives_other_site_access(client_a, site_b):
    with site_scope({site_b.pk}):
        linked = link_existing_client(PERSON, client_a.pk, site_b)
        assert linked.uic == client_a.uic
        assert Client.objects.filter(pk=client_a.pk).exists()
        assert reveal_pii(client_a.pk)["last_name"] == "รักดี"


def test_link_is_scoped_to_that_site_only(client_a, site_b, role):
    from core.models import Site

    site_c = Site.objects.create(code="TC", name="สาขาสมมติ C", status=Site.Status.ACTIVE)
    with site_scope({site_b.pk}):
        link_existing_client(PERSON, client_a.pk, site_b)
    with site_scope({site_c.pk}):
        assert not Client.objects.filter(pk=client_a.pk).exists()


def test_link_needs_matching_details_so_id_alone_gives_no_access(client_a, site_b):
    stranger = ClientIdentity(first_name="ปอ", last_name="นา", birth_date=date(1990, 1, 1))
    with site_scope({site_b.pk}):
        with pytest.raises(PermissionDenied):
            link_existing_client(stranger, client_a.pk, site_b)
        assert not Client.objects.filter(pk=client_a.pk).exists()


def test_cannot_link_into_a_site_outside_scope(client_a, site_a, site_b):
    with site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        link_existing_client(PERSON, client_a.pk, site_b)


def test_linking_twice_is_harmless(client_a, site_b):
    with site_scope({site_b.pk}):
        link_existing_client(PERSON, client_a.pk, site_b)
        link_existing_client(PERSON, client_a.pk, site_b)
        assert Client.objects.filter(pk=client_a.pk).count() == 1


def test_name_change_keeps_uic_and_updates_search(client_a, site_a):
    renamed = ClientIdentity(first_name="ธนา", last_name="มั่นคง", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        update_client_identity(client_a.pk, renamed)
        assert Client.objects.get(pk=client_a.pk).uic == "กร050343"
        assert reveal_pii(client_a.pk)["first_name"] == "ธนา"
        assert client_a.pk in {m.client_id for m in find_matches(renamed)}


def test_identity_correction_is_audited_without_values(client_a, site_a):
    renamed = ClientIdentity(first_name="ธนา", last_name="มั่นคง", birth_date=BIRTH)
    with site_scope({site_a.pk}):
        update_client_identity(client_a.pk, renamed)
    entry = AuditLog.objects.filter(model_label="clients.ClientPII", action="update").get()
    assert entry.changes["first_name"] == {"changed": True}
    assert "ธนา" not in str(entry.changes)


def test_linked_site_cannot_edit_home_site_details(client_a, site_b):
    with site_scope({site_b.pk}):
        link_existing_client(PERSON, client_a.pk, site_b)
        with pytest.raises(PermissionDenied):
            update_client_identity(client_a.pk, OTHER_PERSON)


def test_client_managers_fail_closed_without_scope(client_a):
    with pytest.raises(SiteScopeRequired):
        list(Client.objects.all())
    with pytest.raises(SiteScopeRequired):
        list(Client._default_manager.all())
    with pytest.raises(SiteScopeRequired):
        list(ClientPII._default_manager.all())


def test_cross_site_managers_are_used_only_in_client_services():
    allowed = {Path("clients/services.py"), Path("clients/models.py")}
    root = Path(settings.BASE_DIR)
    for folder in ("clients", "core", "rules", "config"):
        for path in (root / folder).rglob("*.py"):
            relative = path.relative_to(root)
            if relative not in allowed and "migrations" not in relative.parts:
                assert not re.search(r"\.all_sites", path.read_text(encoding="utf-8")), relative


def test_reveal_is_the_only_caller_of_unseal():
    root = Path(settings.BASE_DIR)
    allowed = {Path("clients/services.py"), Path("core/fields.py")}
    for folder in ("clients", "core", "rules", "config"):
        for path in (root / folder).rglob("*.py"):
            relative = path.relative_to(root)
            if relative not in allowed:
                assert ".reveal()" not in path.read_text(encoding="utf-8"), relative
