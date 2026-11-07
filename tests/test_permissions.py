"""All people and numbers here are fictional."""
from datetime import date

import pytest
from django.core.exceptions import PermissionDenied

from clients.models import Client
from clients.services import (
    PII_DENIED,
    ClientIdentity,
    assign_client,
    find_matches,
    link_existing_client,
    register_client,
    reveal_pii,
    update_client_identity,
)
from core.context import actor_context, site_scope
from core.models import AuditLog, Role, User
from core.permissions import ASSIGNED, FULL, ROLE_PERMISSIONS, Perm, site_levels

PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))


@pytest.fixture
def client_a(member, site_a):
    registrar = member("fictional_registrar", site_a, "REC")
    with actor_context(registrar.pk), site_scope({site_a.pk}):
        return register_client(PERSON, site_a)


def test_every_role_in_code_is_seeded_and_every_seeded_role_is_in_code(db):
    assert set(Role.objects.values_list("code", flat=True)) == set(ROLE_PERMISSIONS)


@pytest.mark.parametrize("role", ["REC", "CNS", "MT", "MD"])
def test_clinical_roles_can_reveal_pii(role, member, site_a, client_a):
    user = member("fictional_user", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}):
        assert reveal_pii(client_a.pk)["first_name"] == "กมล"


@pytest.mark.parametrize("role", ["LAB", "SA", "ME", "RES", "FA", "SU"])
def test_other_roles_cannot_reveal_pii_and_attempt_is_audited(role, member, site_a, client_a):
    user = member("fictional_user", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            reveal_pii(client_a.pk)
    entry = AuditLog.objects.get(action=PII_DENIED)
    assert entry.user == user
    assert entry.object_pk == str(client_a.pk)


def test_superuser_flag_cannot_reveal_pii(site_a, client_a):
    admin = User.objects.create_superuser("fictional_root", password="fictional-pass-9")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            reveal_pii(client_a.pk)


def test_service_without_an_actor_is_denied(site_a, client_a):
    with site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            reveal_pii(client_a.pk)
        with pytest.raises(PermissionDenied):
            register_client(PERSON, site_a)
        with pytest.raises(PermissionDenied):
            find_matches(PERSON)


@pytest.mark.parametrize("role", ["LAB", "MT", "LNK", "MD", "SA", "ME", "RES", "FA", "SU"])
def test_only_reception_and_counselor_can_register(role, member, site_a):
    user = member("fictional_user", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            register_client(PERSON, site_a)


def test_lab_cannot_link_or_edit(member, site_a, site_b, client_a):
    lab_at_b = member("fictional_lab", site_b, "LAB")
    with actor_context(lab_at_b.pk), site_scope({site_b.pk}):
        with pytest.raises(PermissionDenied):
            link_existing_client(PERSON, client_a.pk, site_b)
    lab_at_a = member("fictional_lab_a", site_a, "LAB")
    with actor_context(lab_at_a.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            update_client_identity(client_a.pk, PERSON)


def test_only_medical_technologist_can_confirm_lab_results():
    holders = {
        role for role, granted in ROLE_PERMISSIONS.items() if Perm.LAB_CONFIRM in granted
    }
    assert holders == {"MT"}


def test_reception_cannot_see_lab_results():
    granted = ROLE_PERMISSIONS["REC"]
    assert Perm.LAB_VIEW_CONFIRMED not in granted
    assert Perm.LAB_VIEW_UNCONFIRMED not in granted
    assert Perm.RESULT_VIEW_CROSS_SITE not in granted


def test_counselor_cannot_see_unconfirmed_results():
    assert Perm.LAB_VIEW_UNCONFIRMED not in ROLE_PERMISSIONS["CNS"]


def test_no_role_can_export_identified_data_alone():
    assert not any("identified" in p and "deidentified" not in p for p in Perm)


def test_multiple_roles_at_one_site_combine(member, site_a, client_a):
    user = member("fictional_user", site_a, "LAB", "REC")
    with actor_context(user.pk), site_scope({site_a.pk}):
        assert reveal_pii(client_a.pk)["first_name"] == "กมล"


def test_role_at_one_site_gives_nothing_at_another(member, site_a, site_b, client_a):
    user = member("fictional_user", site_a, "LAB")
    member("fictional_user", site_b, "REC")
    with actor_context(user.pk), site_scope({site_a.pk, site_b.pk}):
        assert set(site_levels(Perm.PII_REVEAL)) == {site_b.pk}
        with pytest.raises(Client.DoesNotExist):
            reveal_pii(client_a.pk)


def test_revoked_role_gives_nothing(member, site_a, client_a):
    user = member("fictional_user", site_a, "REC")
    user.site_roles.get().delete()
    with actor_context(user.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            reveal_pii(client_a.pk)


def test_linkage_worker_has_assigned_level_only(member, site_a):
    user = member("fictional_linkage", site_a, "LNK")
    with actor_context(user.pk), site_scope({site_a.pk}):
        assert site_levels(Perm.PII_REVEAL) == {site_a.pk: ASSIGNED}


def test_linkage_worker_cannot_open_unassigned_client(member, site_a, client_a):
    user = member("fictional_linkage", site_a, "LNK")
    with actor_context(user.pk), site_scope({site_a.pk}):
        with pytest.raises(Client.DoesNotExist):
            reveal_pii(client_a.pk)
    assert AuditLog.objects.filter(action=PII_DENIED, user=user).exists()


def assign(manager, client, worker, site):
    with actor_context(manager.pk), site_scope({site.pk}):
        return assign_client(client.pk, worker, site)


def test_linkage_worker_can_open_assigned_client(member, site_a, client_a):
    manager = member("fictional_counselor", site_a, "CNS")
    worker = member("fictional_linkage", site_a, "LNK")
    assign(manager, client_a, worker, site_a)
    with actor_context(worker.pk), site_scope({site_a.pk}):
        assert reveal_pii(client_a.pk)["first_name"] == "กมล"


def test_removed_assignment_removes_access(member, site_a, client_a):
    manager = member("fictional_counselor", site_a, "CNS")
    worker = member("fictional_linkage", site_a, "LNK")
    assignment = assign(manager, client_a, worker, site_a)
    with site_scope({site_a.pk}):
        assignment.delete()
    with actor_context(worker.pk), site_scope({site_a.pk}):
        with pytest.raises(Client.DoesNotExist):
            reveal_pii(client_a.pk)


def test_assignment_of_another_worker_gives_no_access(member, site_a, client_a):
    manager = member("fictional_counselor", site_a, "CNS")
    assign(manager, client_a, member("fictional_linkage", site_a, "LNK"), site_a)
    other = member("fictional_linkage_2", site_a, "LNK")
    with actor_context(other.pk), site_scope({site_a.pk}):
        with pytest.raises(Client.DoesNotExist):
            reveal_pii(client_a.pk)


def test_linkage_worker_cannot_assign_themselves(member, site_a, client_a):
    worker = member("fictional_linkage", site_a, "LNK")
    with actor_context(worker.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            assign_client(client_a.pk, worker, site_a)


def test_cannot_assign_someone_from_another_site(member, site_a, site_b, client_a):
    manager = member("fictional_counselor", site_a, "CNS")
    outsider = member("fictional_linkage", site_b, "LNK")
    with pytest.raises(PermissionDenied):
        assign(manager, client_a, outsider, site_a)


def test_levels_are_only_full_or_assigned():
    for granted in ROLE_PERMISSIONS.values():
        assert set(granted.values()) <= {FULL, ASSIGNED}
