"""R4a: per-site identifiers (HN) and the insurance right on the client.

All people, numbers and sites here are fictional.
"""
from contextlib import contextmanager
from datetime import date

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection

from client360.services import build_profile
from clients.models import Client, ClientIdentifier
from clients.services import (
    ClientDataError,
    ClientIdentity,
    link_existing_client,
    register_client,
    reveal_pii,
    set_identifier,
    set_insurance_right,
)
from core.context import actor_context, site_scope
from core.models import AuditLog
from tests.lab_helpers import staff

PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))
OTHER = ClientIdentity(first_name="สมชาย", last_name="ทดสอบ", birth_date=date(1998, 7, 1))


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def rec_a(site_a):
    return staff("fictional_rec", site_a, "REC")


@pytest.fixture
def rec_b(site_b):
    return staff("fictional_rec_b", site_b, "REC")


@pytest.fixture
def client_a(site_a, rec_a):
    with as_user(rec_a, site_a):
        return register_client(PERSON, site_a)


@pytest.fixture
def linked_b(client_a, site_b, rec_b):
    with as_user(rec_b, site_b):
        link_existing_client(PERSON, client_a.pk, site_b)
    return client_a


# Identifiers (D80)


def test_hn_is_stored_encrypted_and_audited_without_value(site_a, rec_a, client_a):
    with as_user(rec_a, site_a):
        set_identifier(client_a.pk, site_a, "hn", "HN-FICTION-1")
        row = ClientIdentifier.objects.get()
    with connection.cursor() as cursor:
        cursor.execute("SELECT value FROM client_identifier WHERE id = %s", [row.pk])
        assert "HN-FICTION-1" not in cursor.fetchone()[0]
    entry = AuditLog.objects.filter(model_label="clients.ClientIdentifier", action="create").get()
    assert entry.changes["value"] == {"changed": True}
    assert "HN-FICTION-1" not in str(entry.changes)


def test_same_hn_cannot_be_reused_at_one_site_but_may_at_another(
    site_a, site_b, rec_a, rec_b, client_a
):
    with as_user(rec_a, site_a):
        other = register_client(OTHER, site_a)
        set_identifier(client_a.pk, site_a, "hn", "123")
        with pytest.raises(ClientDataError):
            set_identifier(other.pk, site_a, "hn", "123")
    with as_user(rec_b, site_b):
        link_existing_client(OTHER, other.pk, site_b)
        set_identifier(other.pk, site_b, "hn", "123")
        assert ClientIdentifier.objects.get().client_id == other.pk


def test_changing_hn_soft_deletes_the_old_one(site_a, rec_a, client_a):
    with as_user(rec_a, site_a):
        set_identifier(client_a.pk, site_a, "hn", "111")
        set_identifier(client_a.pk, site_a, "hn", "111")
        set_identifier(client_a.pk, site_a, "hn", "222")
        assert ClientIdentifier.objects.count() == 1
        assert ClientIdentifier.all_objects.count() == 2


@pytest.mark.parametrize("kind, value", [("forged", "1"), ("hn", " "), ("hn", "x" * 51)])
def test_invalid_identifier_is_rejected(site_a, rec_a, client_a, kind, value):
    with as_user(rec_a, site_a), pytest.raises(ClientDataError):
        set_identifier(client_a.pk, site_a, kind, value)


def test_identifier_needs_client_edit_and_a_reachable_client(site_a, site_b, rec_b, client_a):
    lab = staff("fictional_lab", site_a, "LAB")
    with as_user(lab, site_a), pytest.raises(PermissionDenied):
        set_identifier(client_a.pk, site_a, "hn", "1")
    with as_user(rec_b, site_b), pytest.raises(Client.DoesNotExist):
        set_identifier(client_a.pk, site_b, "hn", "1")


def test_search_finds_client_by_hn_only_at_the_issuing_site(
    login_as, site_a, site_b, rec_a, rec_b, linked_b
):
    with as_user(rec_a, site_a):
        set_identifier(linked_b.pk, site_a, "hn", "HN-777")
    assert linked_b.uic in login_as(rec_a).get("/clients/?q=HN-777").content.decode()
    assert linked_b.uic not in login_as(rec_b).get("/clients/?q=HN-777").content.decode()


def test_reveal_shows_hn_of_own_sites_and_logs_each(site_a, site_b, rec_a, rec_b, linked_b):
    with as_user(rec_a, site_a):
        set_identifier(linked_b.pk, site_a, "hn", "HN-A")
    with as_user(rec_b, site_b):
        set_identifier(linked_b.pk, site_b, "hn", "HN-B")
    with actor_context(rec_a.pk), site_scope({site_a.pk}):
        revealed = reveal_pii(linked_b.pk, reason="ตรวจสอบ")
    assert [row[2] for row in revealed["identifiers"]] == ["HN-A"]
    assert AuditLog.objects.filter(
        model_label="clients.ClientIdentifier", action="view_pii", user=rec_a
    ).count() == 1


def test_profile_shows_whether_hn_is_recorded_not_its_value(login_as, site_a, rec_a, client_a):
    client = login_as(rec_a)
    client.post(f"/clients/{client_a.pk}/identifier/", {"kind": "hn", "value": "HN-SECRET"})
    page = client.get(f"/clients/{client_a.pk}/").content.decode()
    assert "บันทึกแล้ว" in page
    assert "HN-SECRET" not in page


# Insurance right (D81)


def test_linked_site_sets_insurance_right_on_home_site_client(
    site_a, site_b, rec_b, linked_b
):
    with as_user(rec_b, site_b):
        set_insurance_right(linked_b.pk, site_b, "uc")
    linked_b = Client.all_sites.get(pk=linked_b.pk)
    assert linked_b.insurance_right == "uc"
    entry = AuditLog.objects.filter(
        model_label="clients.Client", action="update", changes__has_key="insurance_right"
    ).get()
    assert entry.user == rec_b
    assert entry.site_id == site_a.pk
    assert entry.changes["insurance_right"] == {"before": "", "after": "uc"}


def test_insurance_right_needs_a_reachable_client(site_b, rec_b, client_a):
    with as_user(rec_b, site_b), pytest.raises(Client.DoesNotExist):
        set_insurance_right(client_a.pk, site_b, "uc")


def test_insurance_right_needs_permission_and_valid_option(site_a, rec_a, client_a):
    lab = staff("fictional_lab", site_a, "LAB")
    with as_user(lab, site_a), pytest.raises(PermissionDenied):
        set_insurance_right(client_a.pk, site_a, "uc")
    with as_user(rec_a, site_a), pytest.raises(ClientDataError):
        set_insurance_right(client_a.pk, site_a, "made_up")


def test_assigned_linkage_worker_needs_assignment(site_a, client_a):
    from clients.models import ClientAssignment

    worker = staff("fictional_lnk", site_a, "LNK")
    with as_user(worker, site_a):
        with pytest.raises(Client.DoesNotExist):
            set_insurance_right(client_a.pk, site_a, "uc")
        ClientAssignment.objects.create(client=client_a, user=worker, site=site_a)
        set_insurance_right(client_a.pk, site_a, "uc")


def test_profile_shows_and_edits_insurance_right(login_as, site_a, rec_a, client_a):
    client = login_as(rec_a)
    client.post(f"/clients/{client_a.pk}/insurance/", {"insurance_right": "social_security"})
    page = client.get(f"/clients/{client_a.pk}/").content.decode()
    assert "ประกันสังคม" in page
    with as_user(rec_a, site_a):
        assert build_profile(client_a.pk, site_a).insurance_label == "ประกันสังคม"


def test_insurance_page_is_404_for_unreachable_client(login_as, site_b, rec_b, client_a):
    response = login_as(rec_b).post(f"/clients/{client_a.pk}/insurance/", {"insurance_right": "uc"})
    assert response.status_code == 404
