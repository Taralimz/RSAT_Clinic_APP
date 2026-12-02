"""M6 referral and linkage. All people, sites and facilities here are fictional."""
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from clients.models import ClientAssignment
from core.context import actor_context, site_scope
from followup import linkage
from followup.linkage import (
    FollowUpError,
    alert_days,
    assign,
    change_status,
    referrals_for_actor,
    save_alert_days,
    save_facility,
    timing,
    unassign,
    update_details,
)
from followup.models import LinkageSetting, Referral, ReferralEvent, ReferralFacility
from modules.testing.notification import record_notification
from lab.models import Diagnosis
from tests.lab_helpers import staff
from tests.test_followup import (  # noqa: F401  (pytest fixtures)
    admin,
    configured,
    counselor,
    ruled_test,
    visit_with_result,
)

S = Referral.Status


@pytest.fixture
def referral(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, True)
        return Referral.objects.get()


@pytest.fixture
def facility(site_a):
    sa = staff("fictional_sa", site_a, "SA")
    with actor_context(sa.pk), site_scope({site_a.pk}):
        return save_facility(site_a, name="โรงพยาบาลสมมติ")


@pytest.fixture
def worker(site_a):
    return staff("fictional_lnk", site_a, "LNK")


@contextmanager
def as_user(user, site):
    """Act as a user inside the site scope, like a request does."""
    with actor_context(user.pk), site_scope({site.pk}):
        yield


def with_facility(referral, facility, user):
    with as_user(user, referral.site):
        return update_details(
            referral.pk, facility_id=facility.pk, destination_response=""
        )


# Status flow


def test_full_flow_records_events_and_days(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    today = timezone.localdate()
    with as_user(counselor, referral.site):
        change_status(referral.pk, S.SENT)
        change_status(referral.pk, S.ARRIVED)
        done = change_status(referral.pk, S.TREATMENT_STARTED, event_date=today)
        events = list(ReferralEvent.objects.values_list("from_status", "to_status"))
    assert done.status == S.TREATMENT_STARTED
    assert done.treatment_started_on == today
    assert events == [(S.PENDING, S.SENT), (S.SENT, S.ARRIVED), (S.ARRIVED, S.TREATMENT_STARTED)]
    assert timing(done, 7).days_to_treatment == 0


def test_sending_needs_a_facility(referral, counselor):
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        change_status(referral.pk, S.SENT)


def test_forward_steps_may_be_skipped(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site):
        change_status(referral.pk, S.TREATMENT_STARTED, event_date=timezone.localdate())
        assert Referral.objects.get().status == S.TREATMENT_STARTED


def test_status_cannot_move_backward(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site):
        change_status(referral.pk, S.ARRIVED)
        with pytest.raises(FollowUpError):
            change_status(referral.pk, S.SENT)


@pytest.mark.parametrize("closed", [S.TREATMENT_STARTED, S.REFUSED])
def test_closed_referral_never_changes(closed, referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site):
        change_status(referral.pk, closed, event_date=timezone.localdate(), note="สมมติ")
        with pytest.raises(FollowUpError):
            change_status(referral.pk, S.LOST, note="สมมติ")
        with pytest.raises(FollowUpError):
            update_details(
                referral.pk, facility_id=None, destination_response="x"
            )


@pytest.mark.parametrize("status", [S.LOST, S.REFUSED])
def test_lost_and_refused_need_a_reason(status, referral, counselor):
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        change_status(referral.pk, status, note="  ")


def test_lost_client_found_again_can_continue(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site):
        change_status(referral.pk, S.SENT)
        change_status(referral.pk, S.LOST, note="ติดต่อไม่ได้ 3 ครั้ง")
        change_status(referral.pk, S.ARRIVED)
        assert Referral.objects.get().status == S.ARRIVED


def test_treatment_start_needs_a_date(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        change_status(referral.pk, S.TREATMENT_STARTED)


@pytest.mark.parametrize("offset", [1, -1])
def test_treatment_date_between_result_known_and_today(offset, referral, facility, counselor):
    """Tomorrow is in the future; yesterday is before the result was told today."""
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        change_status(
            referral.pk,
            S.TREATMENT_STARTED,
            event_date=timezone.localdate() + timedelta(days=offset),
        )


def test_referral_events_are_append_only_in_database(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site):
        change_status(referral.pk, S.SENT)
    for sql in ("UPDATE referral_event SET note = 'x'", "DELETE FROM referral_event"):
        with pytest.raises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)


# Days to treatment and alerts


def _in_memory(notified_on, started_on=None, status=S.PENDING):
    notified_at = timezone.make_aware(datetime.combine(notified_on, datetime.min.time()))
    diagnosis = Diagnosis(pk=1, notified_at=notified_at)
    return Referral(diagnosis=diagnosis, status=status, treatment_started_on=started_on)


def test_days_to_treatment_counts_from_first_notification():
    known = timezone.localdate() - timedelta(days=20)
    result = timing(_in_memory(known, known + timedelta(days=5), S.TREATMENT_STARTED), 7)
    assert result.known_on == known
    assert result.days_to_treatment == 5
    assert not result.overdue


@pytest.mark.parametrize(
    ("waited", "status", "overdue"),
    [(7, S.PENDING, False), (8, S.PENDING, True), (8, S.LOST, True), (30, S.REFUSED, False)],
)
def test_overdue_only_after_threshold_while_waiting(waited, status, overdue):
    known = timezone.localdate() - timedelta(days=waited)
    result = timing(_in_memory(known, status=status), 7)
    assert result.overdue is overdue


def test_untold_result_has_no_count(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with as_user(counselor, site_a):
        record_notification(result_set.pk, False, "กลับก่อนฟังผล")
        result = timing(Referral.objects.get(), 7)
    assert result.known_on is None and not result.overdue


def test_alert_days_set_by_super_admin_only(site_a, admin, counselor):
    assert alert_days() == 7
    with as_user(counselor, site_a), pytest.raises(PermissionDenied):
        save_alert_days(10)
    with as_user(admin, site_a):
        with pytest.raises(FollowUpError):
            save_alert_days(0)
        save_alert_days(10)
    assert LinkageSetting.objects.get(pk=1).alert_days == 10 == alert_days()


# Access by site and assignment


def test_linkage_worker_sees_only_assigned_clients(referral, counselor, worker):
    with as_user(worker, referral.site):
        assert not referrals_for_actor().exists()
        with pytest.raises(PermissionDenied):
            change_status(referral.pk, S.LOST, note="สมมติ")
    with as_user(counselor, referral.site):
        assign(referral.pk, worker)
    with as_user(worker, referral.site):
        assert list(referrals_for_actor()) == [referral]
        change_status(referral.pk, S.LOST, note="ติดต่อไม่ได้")
    with as_user(counselor, referral.site):
        unassign(referral.pk, ClientAssignment.objects.get().pk)
    with as_user(worker, referral.site):
        assert not referrals_for_actor().exists()


def test_linkage_worker_cannot_assign(referral, worker, counselor):
    with as_user(counselor, referral.site):
        assign(referral.pk, worker)
    other = staff("fictional_lnk2", referral.site, "LNK")
    with as_user(worker, referral.site), pytest.raises(PermissionDenied):
        assign(referral.pk, other)


def test_only_linkage_staff_can_be_assigned(referral, counselor):
    doctor = staff("fictional_md", referral.site, "MD")
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        assign(referral.pk, doctor)


def test_assignment_at_another_site_gives_no_access(referral, counselor, site_b):
    worker_b = staff("fictional_lnk_b", site_b, "LNK")
    staff("fictional_lnk_b", referral.site, "REC")
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        assign(referral.pk, worker_b)


@pytest.mark.parametrize("role", ["REC", "LAB", "MT", "SA"])
def test_roles_without_linkage_cannot_manage(role, referral):
    user = staff(f"fictional_{role.lower()}", referral.site, role, license_number="FICTION-X")
    with as_user(user, referral.site), pytest.raises(PermissionDenied):
        change_status(referral.pk, S.LOST, note="สมมติ")


def test_counselor_at_another_site_cannot_see(referral, site_b):
    other = staff("fictional_cns_b", site_b, "CNS")
    with actor_context(other.pk), site_scope({site_b.pk}):
        assert not referrals_for_actor().exists()
        with pytest.raises(PermissionDenied):
            change_status(referral.pk, S.LOST, note="สมมติ")


# Facilities and details


def test_facility_of_another_site_is_rejected(referral, counselor, site_b):
    sa_b = staff("fictional_sa_b", site_b, "SA")
    with actor_context(sa_b.pk), site_scope({site_b.pk}):
        other = save_facility(site_b, name="โรงพยาบาลสมมติ B")
    with as_user(counselor, referral.site), pytest.raises(FollowUpError):
        update_details(referral.pk, facility_id=other.pk, destination_response="")


def test_insurance_right_must_be_a_configured_option(referral, counselor):
    from clients.services import ClientDataError, set_insurance_right

    with as_user(counselor, referral.site), pytest.raises(ClientDataError):
        set_insurance_right(referral.client_id, referral.site, "made_up")


def test_facility_cannot_be_cleared_once_sent(referral, facility, counselor):
    with_facility(referral, facility, counselor)
    with as_user(counselor, referral.site):
        change_status(referral.pk, S.SENT)
        with pytest.raises(FollowUpError):
            update_details(referral.pk, facility_id=None, destination_response="")


def test_only_site_settings_role_manages_facilities(site_a, counselor):
    with as_user(counselor, site_a), pytest.raises(PermissionDenied):
        save_facility(site_a, name="โรงพยาบาลสมมติ")


def test_site_admin_cannot_edit_another_sites_facility(site_a, site_b, facility):
    sa_b = staff("fictional_sa_b", site_b, "SA")
    with actor_context(sa_b.pk), site_scope({site_a.pk, site_b.pk}):
        with pytest.raises(PermissionDenied):
            save_facility(site_a, name="แก้ชื่อ", facility=facility)
        with pytest.raises(PermissionDenied):
            save_facility(site_b, name="แก้ชื่อ", facility=facility)


# Pages


def test_referral_pages_for_counselor(login_as, referral, facility, counselor):
    client = login_as(counselor)
    assert referral.client.uic in client.get("/referrals/").content.decode()
    url = f"/referrals/{referral.pk}/"
    client.post(url, {"action": "details", "facility": facility.pk})
    client.post(url, {"action": "insurance", "insurance_right": "uc"})
    client.post(url, {"action": "status", "status": "sent"})
    page = client.get(url).content.decode()
    assert "โรงพยาบาลสมมติ" in page and "ส่งแล้ว" in page
    with site_scope({referral.site_id}):
        assert Referral.objects.get().status == S.SENT
        referral.client.refresh_from_db()
    assert referral.client.insurance_right == "uc"


def test_unassigned_worker_gets_404_on_detail(login_as, referral, worker):
    client = login_as(worker)
    assert client.get(f"/referrals/{referral.pk}/").status_code == 404
    assert referral.client.uic not in client.get("/referrals/").content.decode()


def test_referral_list_hidden_from_reception(login_as, referral):
    reception = staff("fictional_rec", referral.site, "REC")
    assert login_as(reception).get("/referrals/").status_code == 403


def test_overdue_filter_lists_only_late_referrals(login_as, referral, counselor, admin):
    with as_user(admin, referral.site):
        save_alert_days(1)
    page = login_as(counselor).get("/referrals/?show=overdue").content.decode()
    assert referral.client.uic not in page


def test_site_admin_adds_facility_on_page(login_as, site_a):
    sa = staff("fictional_sa", site_a, "SA")
    login_as(sa).post("/settings/facilities/", {"name": "คลินิกสมมติ", "is_active": "on"})
    with site_scope({site_a.pk}):
        assert ReferralFacility.objects.get().name == "คลินิกสมมติ"


def test_linkage_module_lists_lnk_as_assignable(site_a, worker):
    staff("fictional_cns_x", site_a, "CNS")
    users = {m.user for m in linkage.assignable_staff(site_a.pk)}
    assert users == {worker}
