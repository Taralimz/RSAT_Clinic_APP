"""R4c M7 appointments. All people, sites, modules and dates here are fictional."""
from contextlib import contextmanager
from datetime import date, timedelta
from unittest import mock

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from clients.models import ClientAssignment
from clients.services import ClientIdentity, register_client
from core import modules
from core.context import actor_context, site_scope
from core.models import ServiceModule, SiteServiceModule
from core.modules import ModuleSpec
from core.permissions import Perm
from followup import appointments as appt
from followup.models import Appointment, AppointmentType
from followup.services import FollowUpError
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
A = Appointment.Status


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


def today():
    return timezone.localdate()


@pytest.fixture
def care(site_a):
    row = ServiceModule.objects.create(code=CARE, name="ป้องกันสมมติ", kind="continuous")
    modules.register(ModuleSpec(CARE, Perm.COUNSELING_RECORD))
    with site_scope({site_a.pk}):
        SiteServiceModule.objects.create(site=site_a, module=row)
    yield row
    modules.unregister(CARE)


@pytest.fixture
def reception(site_a):
    return staff("fictional_rec", site_a, "REC")


@pytest.fixture
def client_a(site_a, reception):
    with as_user(reception, site_a):
        return register_client(PERSON, site_a)


@pytest.fixture
def kind(db):
    return AppointmentType.objects.get(code="retest_3m")


def make(user, site, client, kind, due=None, module_code=""):
    with as_user(user, site):
        return appt.create_appointment(
            client.pk, site, type_id=kind.pk, due_date=due or today(), module_code=module_code
        )


def make_past(user, site, client, kind, days):
    """Fictional history: an appointment booked earlier, due `days` days ago."""
    past = today() - timedelta(days=days)
    with mock.patch("django.utils.timezone.localdate", return_value=past):
        return make(user, site, client, kind, past)


# Creating


def test_appointment_for_continuous_module_links_active_episode(
    site_a, counselor, client_a, kind, care
):
    with as_user(counselor, site_a):
        visit = start_visit(client_a.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
        record = add_service(visit.pk, CARE)
    appointment = make(counselor, site_a, client_a, kind, today() + timedelta(days=30), CARE)
    assert appointment.module == care
    assert appointment.episode_id == record.episode_id
    assert record.episode_id is not None


@pytest.mark.parametrize(
    "due, module_code",
    [(-1, ""), (None, ""), (1, "fictional_missing")],
)
def test_invalid_appointment_is_rejected(site_a, reception, client_a, kind, due, module_code):
    with as_user(reception, site_a), pytest.raises(FollowUpError):
        appt.create_appointment(
            client_a.pk,
            site_a,
            type_id=kind.pk,
            due_date=None if due is None else today() + timedelta(days=due),
            module_code=module_code,
        )


def test_inactive_type_is_rejected(site_a, reception, client_a, kind):
    kind.is_active = False
    kind.save()
    with pytest.raises(FollowUpError):
        make(reception, site_a, client_a, kind)


def test_roles_without_appointment_permission_cannot_make_one(site_a, client_a, kind):
    lab = staff("fictional_lab", site_a, "LAB")
    with pytest.raises(PermissionDenied):
        make(lab, site_a, client_a, kind)


def test_linkage_worker_only_for_assigned_clients(site_a, client_a, kind, reception):
    worker = staff("fictional_lnk", site_a, "LNK")
    with pytest.raises(PermissionDenied):
        make(worker, site_a, client_a, kind)
    with site_scope({site_a.pk}):
        ClientAssignment.objects.create(client=client_a, user=worker, site=site_a)
    appointment = make(worker, site_a, client_a, kind)
    with as_user(reception, site_a):
        other = register_client(
            ClientIdentity(first_name="สมชาย", last_name="ทดสอบ", birth_date=date(1990, 1, 1)), site_a
        )
    other_client_appointment = make(reception, site_a, other, kind)
    with as_user(worker, site_a):
        visible = set(appt.appointments_for_actor().values_list("pk", flat=True))
        with pytest.raises(PermissionDenied):
            appt.cancel(other_client_appointment.pk, "ไม่ใช่เคสของฉัน")
    assert visible == {appointment.pk}


def test_client_of_other_site_cannot_get_appointment(site_b, client_a, kind):
    other = staff("fictional_rec_b", site_b, "REC")
    with pytest.raises(PermissionDenied):
        make(other, site_b, client_a, kind)


# Status changes


def test_attend_missed_and_cancel_rules(site_a, reception, client_a, kind):
    future = make(reception, site_a, client_a, kind, today() + timedelta(days=30))
    past = make_past(reception, site_a, client_a, kind, 3)
    with as_user(reception, site_a):
        with pytest.raises(FollowUpError):
            appt.mark_attended(future.pk)
        with pytest.raises(FollowUpError):
            appt.mark_missed(future.pk)
        with pytest.raises(FollowUpError):
            appt.cancel(future.pk, " ")
        assert appt.mark_missed(past.pk, "ไม่มา").status == A.MISSED
        with pytest.raises(FollowUpError):
            appt.mark_attended(past.pk)
        cancelled = appt.cancel(future.pk, "ย้ายไปรับบริการที่อื่น")
    assert cancelled.status == A.CANCELLED and cancelled.closed_on == today()


def test_reschedule_keeps_history_and_links_new_date(site_a, reception, client_a, kind):
    first = make(reception, site_a, client_a, kind, today() + timedelta(days=2))
    with as_user(reception, site_a):
        with pytest.raises(FollowUpError):
            appt.reschedule(first.pk, first.due_date)
        new = appt.reschedule(first.pk, today() + timedelta(days=9), "ติดงาน")
        first.refresh_from_db()
    assert first.status == A.RESCHEDULED and first.rescheduled_to == new
    assert new.status == A.SCHEDULED and new.appointment_type == kind


def test_missed_appointment_followed_up_then_rebooked(site_a, reception, client_a, kind):
    missed = make_past(reception, site_a, client_a, kind, 2)
    with as_user(reception, site_a):
        appt.mark_missed(missed.pk)
        contact = appt.record_contact(missed.pk, channel="phone", reached=False, note="ไม่รับสาย")
        with pytest.raises(FollowUpError):
            appt.record_contact(missed.pk, channel="forged", reached=True)
        with pytest.raises(FollowUpError):
            appt.record_contact(
                missed.pk, channel="phone", reached=True, contacted_on=today() + timedelta(days=1)
            )
        new = appt.reschedule(missed.pk, today() + timedelta(days=5))
        missed.refresh_from_db()
        assert missed.status == A.MISSED and missed.rescheduled_to == new
        with pytest.raises(FollowUpError):
            appt.record_contact(missed.pk, channel="line", reached=True)
    assert contact.created_by == reception and not contact.reached


# Daily list


def test_daily_list_sections(site_a, reception, client_a, kind):
    due = make(reception, site_a, client_a, kind)
    overdue = make_past(reception, site_a, client_a, kind, 1)
    missed = make_past(reception, site_a, client_a, kind, 4)
    make(reception, site_a, client_a, kind, today() + timedelta(days=3))
    with as_user(reception, site_a):
        appt.mark_missed(missed.pk)
        work = appt.daily_list(site_a)
    assert [a.pk for a in work.due] == [due.pk]
    assert [a.pk for a in work.overdue] == [overdue.pk]
    assert [a.pk for a in work.missed] == [missed.pk]


def test_daily_list_is_per_site(site_b, site_a, reception, client_a, kind):
    make(reception, site_a, client_a, kind)
    other = staff("fictional_rec_b", site_b, "REC")
    with as_user(other, site_b):
        assert appt.daily_list(site_b).due == []


# Automatic attendance (D83)


def test_starting_the_service_marks_nearby_appointment_attended(
    site_a, counselor, client_a, kind, care
):
    near = make(counselor, site_a, client_a, kind, today() + timedelta(days=3), CARE)
    far = make(counselor, site_a, client_a, kind, today() + timedelta(days=30), CARE)
    other_service = make(counselor, site_a, client_a, kind)
    with as_user(counselor, site_a):
        visit = start_visit(client_a.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
        add_service(visit.pk, CARE)
        for row in (near, far, other_service):
            row.refresh_from_db()
    assert near.status == A.ATTENDED and "อัตโนมัติ" in near.close_reason
    assert far.status == A.SCHEDULED
    assert other_service.status == A.SCHEDULED


def test_result_follow_up_appointments_belong_to_testing(site_a, counselor, configured):
    visit, result_set = visit_with_result(site_a, counselor, configured, "nonreactive")
    with as_user(counselor, site_a):
        record_notification(result_set.pk, True)
        appointments = list(Appointment.objects.filter(visit=visit))
    assert appointments
    assert {a.module.code for a in appointments} == {"testing"}


# Pages


def test_profile_books_and_detail_page_records_outcome(login_as, site_a, reception, client_a, kind):
    client = login_as(reception)
    client.post(
        f"/clients/{client_a.pk}/appointments/",
        {"appointment_type": kind.pk, "due_date": today().isoformat(), "module": "testing"},
    )
    with site_scope({site_a.pk}):
        appointment = Appointment.objects.get()
    assert appointment.module.code == "testing"
    assert client_a.uic in client.get("/appointments/").content.decode()
    client.post(f"/appointments/{appointment.pk}/", {"action": "contact", "channel": "line", "reached": "yes"})
    response = client.post(f"/appointments/{appointment.pk}/", {"action": "attended"})
    assert response.url == f"/appointments/{appointment.pk}/"
    page = client.get(response.url).content.decode()
    assert "มาตามนัด" in page and "LINE" in page


def test_reschedule_page_goes_to_new_appointment(login_as, site_a, reception, client_a, kind):
    first = make(reception, site_a, client_a, kind)
    new_date = (today() + timedelta(days=7)).isoformat()
    response = login_as(reception).post(
        f"/appointments/{first.pk}/", {"action": "reschedule", "new_date": new_date}
    )
    with site_scope({site_a.pk}):
        new = Appointment.objects.get(due_date=today() + timedelta(days=7))
    assert response.url == f"/appointments/{new.pk}/"


def test_appointment_pages_need_permission_and_same_site(login_as, site_a, site_b, reception, client_a, kind):
    appointment = make(reception, site_a, client_a, kind)
    lab = login_as(staff("fictional_lab", site_a, "LAB"))
    assert lab.get("/appointments/").status_code == 403
    assert lab.get(f"/appointments/{appointment.pk}/").status_code == 403
    other = login_as(staff("fictional_rec_b", site_b, "REC"))
    assert other.get(f"/appointments/{appointment.pk}/").status_code == 404
    assert other.post(f"/appointments/{appointment.pk}/", {"action": "attended"}).status_code == 404


def test_unknown_action_is_not_found(login_as, site_a, reception, client_a, kind):
    appointment = make(reception, site_a, client_a, kind)
    response = login_as(reception).post(f"/appointments/{appointment.pk}/", {"action": "forged"})
    assert response.status_code == 404


def test_messages_show_with_their_own_level(login_as, site_a, reception, client_a, kind):
    client = login_as(reception)
    ok = client.post(
        f"/clients/{client_a.pk}/appointments/",
        {"appointment_type": kind.pk, "due_date": today().isoformat()},
        follow=True,
    ).content.decode()
    assert '<p class="info" role="status">บันทึกนัดแล้ว</p>' in ok
    bad = client.post(
        f"/clients/{client_a.pk}/appointments/",
        {"appointment_type": kind.pk, "due_date": "2000-01-01"},
        follow=True,
    ).content.decode()
    assert '<p class="error" role="alert">วันนัดต้องไม่ก่อนวันนี้</p>' in bad
