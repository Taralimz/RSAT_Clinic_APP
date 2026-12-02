"""R4b generic referral: external and internal. All people, sites and modules are fictional."""
from contextlib import contextmanager
from datetime import date

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core import modules
from core.context import actor_context, site_scope
from core.models import DomainEvent, ServiceModule, SiteServiceModule
from core.modules import ModuleSpec
from core.permissions import Perm
from followup import linkage
from followup.linkage import FollowUpError, change_status, create_referral, save_facility
from followup.models import Referral, ReferralEvent
from modules.testing.notification import record_notification
from tests.lab_helpers import staff
from tests.test_followup import (  # noqa: F401  (pytest fixtures)
    admin,
    configured,
    counselor,
    ruled_test,
    visit_with_result,
)
from visits.encounter import add_service
from visits.models import ServiceSession
from visits.services import open_session, start_visit

PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))
CARE = "fictional_prep"
OTHER = "fictional_other"
S = Referral.Status


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def care_modules(site_a):
    """Two fictional modules at site A: a continuous one and another."""
    rows = [
        ServiceModule.objects.create(code=CARE, name="ป้องกันสมมติ", kind="continuous"),
        ServiceModule.objects.create(code=OTHER, name="บริการอื่นสมมติ", kind="episodic"),
    ]
    for row in rows:
        modules.register(ModuleSpec(row.code, Perm.COUNSELING_RECORD))
    with site_scope({site_a.pk}):
        for row in rows:
            SiteServiceModule.objects.create(site=site_a, module=row)
    yield rows
    for row in rows:
        modules.unregister(row.code)


@pytest.fixture
def client_a(site_a, counselor):
    with as_user(counselor, site_a):
        return register_client(PERSON, site_a)


@pytest.fixture
def visit_a(site_a, counselor, client_a):
    with as_user(counselor, site_a):
        return start_visit(client_a.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")


def refer_inside(counselor, site, client, code=CARE):
    with as_user(counselor, site):
        return create_referral(client.pk, site, reason="ส่งต่อสมมติ", target_module_code=code)


# Creating


def test_internal_referral_links_open_visit_and_publishes_event(
    site_a, counselor, client_a, visit_a, care_modules
):
    referral = refer_inside(counselor, site_a, client_a)
    assert referral.is_internal
    assert referral.target_module.code == CARE
    assert referral.visit == visit_a
    assert referral.facility is None
    with site_scope({site_a.pk}):
        event = DomainEvent.objects.get(name="referral.created")
    assert event.payload == {"referral_id": referral.pk, "client_id": client_a.pk, "target_module": CARE}


def test_external_referral_without_visit_counts_from_creation(site_a, counselor, client_a):
    with as_user(counselor, site_a):
        referral = create_referral(client_a.pk, site_a, reason="ส่งต่อภายนอกสมมติ")
        timing = linkage.timing(referral, linkage.alert_days())
    assert referral.visit is None and not referral.is_internal
    assert timing.known_on == timezone.localdate()
    assert timing.days_waiting == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"reason": " "},
        {"reason": "x", "target_module_code": "fictional_missing"},
        {"reason": "x", "target_module_code": CARE, "facility_id": 1},
        {"reason": "x", "facility_id": 999999},
        {"reason": "x", "source_record_id": 999999},
    ],
)
def test_invalid_referral_is_rejected(site_a, counselor, client_a, care_modules, kwargs):
    with as_user(counselor, site_a), pytest.raises(FollowUpError):
        create_referral(client_a.pk, site_a, **kwargs)


def test_facility_of_another_site_is_rejected(site_a, site_b, counselor, client_a):
    sa_b = staff("fictional_sa_b", site_b, "SA")
    with as_user(sa_b, site_b):
        other = save_facility(site_b, name="โรงพยาบาลสมมติ B")
    with as_user(counselor, site_a), pytest.raises(FollowUpError):
        create_referral(client_a.pk, site_a, reason="x", facility_id=other.pk)


def test_module_turned_off_at_site_cannot_be_a_target(site_a, counselor, client_a, care_modules):
    with site_scope({site_a.pk}):
        SiteServiceModule.objects.filter(module__code=CARE).delete()
    with pytest.raises(FollowUpError):
        refer_inside(counselor, site_a, client_a)


@pytest.mark.parametrize("role", ["LNK", "REC", "LAB"])
def test_only_full_linkage_staff_create_referrals(site_a, client_a, care_modules, role):
    user = staff(f"fictional_{role.lower()}", site_a, role)
    with as_user(user, site_a), pytest.raises(PermissionDenied):
        create_referral(client_a.pk, site_a, reason="x", target_module_code=CARE)


def test_client_of_other_site_cannot_be_referred(site_b, client_a):
    other = staff("fictional_cns_b", site_b, "CNS")
    with as_user(other, site_b), pytest.raises(PermissionDenied):
        create_referral(client_a.pk, site_b, reason="x")


# Internal linkage closes by itself (D82)


def test_internal_referral_closes_when_target_module_starts(
    site_a, counselor, client_a, visit_a, care_modules
):
    referral = refer_inside(counselor, site_a, client_a)
    untouched = refer_inside(counselor, site_a, client_a, code=OTHER)
    with as_user(counselor, site_a):
        add_service(visit_a.pk, CARE)
        referral.refresh_from_db()
        untouched.refresh_from_db()
        event = ReferralEvent.objects.get(referral=referral)
    assert referral.status == S.TREATMENT_STARTED
    assert referral.treatment_started_on == timezone.localdate()
    assert event.from_status == S.PENDING and "อัตโนมัติ" in event.note
    assert event.created_by == counselor
    assert untouched.status == S.PENDING


def test_closed_or_refused_internal_referral_is_not_reopened(
    site_a, counselor, client_a, visit_a, care_modules
):
    referral = refer_inside(counselor, site_a, client_a)
    with as_user(counselor, site_a):
        change_status(referral.pk, S.REFUSED, note="ไม่ประสงค์รับบริการ")
        add_service(visit_a.pk, CARE)
        referral.refresh_from_db()
    assert referral.status == S.REFUSED


def test_internal_referral_lost_then_started_closes(site_a, counselor, client_a, visit_a, care_modules):
    referral = refer_inside(counselor, site_a, client_a)
    with as_user(counselor, site_a):
        change_status(referral.pk, S.LOST, note="ติดต่อไม่ได้")
        add_service(visit_a.pk, CARE)
        referral.refresh_from_db()
    assert referral.status == S.TREATMENT_STARTED


@pytest.mark.parametrize("status", [S.SENT, S.ARRIVED, S.TREATMENT_STARTED])
def test_staff_cannot_move_internal_referral_along_external_steps(
    site_a, counselor, client_a, care_modules, status
):
    referral = refer_inside(counselor, site_a, client_a)
    with as_user(counselor, site_a), pytest.raises(FollowUpError):
        change_status(referral.pk, status, event_date=timezone.localdate())


def test_internal_referral_has_no_facility(site_a, counselor, client_a, care_modules):
    referral = refer_inside(counselor, site_a, client_a)
    sa = staff("fictional_sa", site_a, "SA")
    with as_user(sa, site_a):
        facility = save_facility(site_a, name="โรงพยาบาลสมมติ")
    with as_user(counselor, site_a), pytest.raises(FollowUpError):
        linkage.update_details(referral.pk, facility_id=facility.pk, destination_response="")


# Referrals from results keep their source


def test_result_referral_links_testing_service_record(site_a, counselor, configured):
    visit, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with as_user(counselor, site_a):
        record_notification(result_set.pk, True)
        referral = Referral.objects.get()
    assert referral.source_service_record.module.code == "testing"
    assert referral.source_service_record.encounter_id == visit.pk


# Pages


def test_refer_from_profile(login_as, site_a, counselor, client_a, care_modules):
    client = login_as(counselor)
    page = client.get(f"/clients/{client_a.pk}/").content.decode()
    assert f'value="module:{CARE}"' in page
    response = client.post(
        f"/clients/{client_a.pk}/referrals/",
        {"reason": "ส่งต่อสมมติ", "destination": f"module:{CARE}"},
    )
    with site_scope({site_a.pk}):
        referral = Referral.objects.get()
    assert response.url == f"/referrals/{referral.pk}/"
    detail = client.get(response.url).content.decode()
    assert "(ภายใน ปิดเองเมื่อเริ่มบริการ)" in detail
    assert 'id="id_facility"' not in detail


def test_refer_form_hidden_and_post_404_without_permission(login_as, site_a, client_a):
    reception = staff("fictional_rec", site_a, "REC")
    client = login_as(reception)
    assert "client_refer" not in client.get(f"/clients/{client_a.pk}/").content.decode()
    assert 'name="destination"' not in client.get(f"/clients/{client_a.pk}/").content.decode()
    response = client.post(f"/clients/{client_a.pk}/referrals/", {"reason": "x"})
    assert response.status_code == 404


def test_forged_destination_is_not_found(login_as, counselor, client_a):
    response = login_as(counselor).post(
        f"/clients/{client_a.pk}/referrals/", {"reason": "x", "destination": "forged:1"}
    )
    assert response.status_code == 404
