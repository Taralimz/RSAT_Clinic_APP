"""All people, rules and drugs here are fictional and are not clinical guidance."""
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core.context import actor_context, site_scope
from followup.models import (
    Appointment,
    AppointmentType,
    Referral,
    ResultFollowUp,
    ResultNotification,
    Treatment,
)
from followup.services import FollowUpError, add_result_follow_up, record_treatment
from modules.testing.notification import record_notification
from lab.models import Diagnosis, LabOrder, ResultSet
from rules.models import Rule
from tests.lab_helpers import choice_test, collect, confirm, report, staff
from visits.models import ServiceSession, Visit
from modules.testing.pretest import save_pretest
from visits.services import VisitError, move_visit, open_session, start_visit

S = Visit.Status
RULE = "fictional_two_way"
LOGIC = {"if": [{"==": [{"var": "t1"}, "reactive"]}, "positive", "negative"]}
CASES = [
    {"facts": {"t1": "reactive"}, "expected": "positive"},
    {"facts": {"t1": "nonreactive"}, "expected": "negative"},
]
PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))


@pytest.fixture
def counselor(site_a):
    return staff("fictional_cns", site_a, "CNS")


@pytest.fixture
def admin(site_a):
    return staff("fictional_su", site_a, "SU")


@pytest.fixture
def ruled_test(admin, site_a):
    approver = staff("fictional_approver", site_a, "MD", license_number="FICTION-AP")
    approver.is_rule_approver = True
    approver.save()
    rule = Rule.objects.create(code=RULE, name="กฎสมมติ", category=Rule.Category.INTERPRETATION)
    with actor_context(admin.pk):
        version = rule.new_draft(
            logic=LOGIC, allowed_results=["positive", "negative"], test_cases=CASES
        )
    with actor_context(approver.pk):
        version.approve()
    return choice_test("fictional_ruled", rule_code=RULE)


@pytest.fixture
def configured(admin, site_a, ruled_test):
    with actor_context(admin.pk), site_scope({site_a.pk}):
        add_result_follow_up(ruled_test, result="positive", action=ResultFollowUp.Action.REFERRAL)
        add_result_follow_up(
            ruled_test,
            result="negative",
            action=ResultFollowUp.Action.RETEST_IF_IN_WINDOW,
            appointment_type=AppointmentType.objects.get(code="window_retest"),
        )
        add_result_follow_up(
            ruled_test,
            result="negative",
            action=ResultFollowUp.Action.APPOINTMENT,
            appointment_type=AppointmentType.objects.get(code="retest_3m"),
        )
    return ruled_test


def visit_with_result(site, counselor, test_type, raw, last_risk_date=None):
    with site_scope({site.pk}):
        with actor_context(counselor.pk):
            client = register_client(PERSON, site)
            visit = start_visit(client.pk, open_session(site, ServiceSession.Kind.FIXED), "walk_in")
            move_visit(visit.pk, S.PRETEST)
            save_pretest(
                visit.pk, last_risk_date=last_risk_date, kp="msm", test_type_ids=[test_type.pk]
            )
            move_visit(visit.pk, S.SPECIMEN)
        collect(visit)
        order = LabOrder.objects.get(visit=visit)
        result_set = confirm(report(order, {"t1": raw}))
        with actor_context(counselor.pk):
            move_visit(visit.pk, S.WAITING_RESULT)
            move_visit(visit.pk, S.POSTTEST)
    return visit, result_set


@pytest.fixture
def as_counselor(counselor, site_a):
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        yield


def test_positive_result_creates_referral_when_recorded(site_a, counselor, configured):
    visit, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        assert not Referral.objects.exists()
        record_notification(result_set.pk, True)
        referral = Referral.objects.get()
    assert referral.visit == visit
    assert referral.diagnosis.result == "positive"
    assert referral.status == Referral.Status.PENDING


def test_unnotified_positive_still_creates_referral(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, False, "ผู้รับบริการกลับก่อน")
        assert Referral.objects.count() == 1


def test_negative_in_window_books_retest_at_window_end(site_a, counselor, configured):
    risk = timezone.localdate() - timedelta(days=3)
    _, result_set = visit_with_result(site_a, counselor, configured, "nonreactive", risk)
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, True)
        dates = dict(Appointment.objects.values_list("appointment_type__code", "due_date"))
    assert dates["window_retest"] == risk + timedelta(days=14)
    assert dates["retest_3m"] == timezone.localdate() + timedelta(days=90)


def test_negative_outside_window_gets_no_window_retest(site_a, counselor, configured):
    risk = timezone.localdate() - timedelta(days=60)
    _, result_set = visit_with_result(site_a, counselor, configured, "nonreactive", risk)
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, True)
        codes = set(Appointment.objects.values_list("appointment_type__code", flat=True))
    assert codes == {"retest_3m"}


def test_follow_ups_are_created_once(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, False, "ยังติดต่อไม่ได้")
        record_notification(result_set.pk, True)
        assert Referral.objects.count() == 1


def test_notification_sets_diagnosis_time_once(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, True)
        assert Diagnosis.objects.get().notified_at is not None
        with pytest.raises(FollowUpError):
            record_notification(result_set.pk, True)


def test_not_notified_needs_reason(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}), pytest.raises(FollowUpError):
        record_notification(result_set.pk, False, " ")


@pytest.mark.parametrize("role", ["REC", "LAB", "MT", "MD", "SA"])
def test_only_counselor_records_notification(role, site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    user = staff(f"fictional_{role.lower()}", site_a, role, license_number="FICTION-X")
    with actor_context(user.pk), site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        record_notification(result_set.pk, True)


def test_superseded_result_cannot_be_notified(site_a, counselor, configured):
    visit, first = visit_with_result(site_a, counselor, configured, "nonreactive")
    with site_scope({site_a.pk}):
        confirm(report(LabOrder.objects.get(visit=visit), {"t1": "reactive"}, "บันทึกผิด"))
        with actor_context(counselor.pk), pytest.raises(FollowUpError):
            record_notification(first.pk, True)


def test_corrected_result_needs_its_own_notification(site_a, counselor, configured):
    visit, first = visit_with_result(site_a, counselor, configured, "nonreactive")
    with site_scope({site_a.pk}):
        with actor_context(counselor.pk):
            record_notification(first.pk, True)
        corrected = confirm(report(LabOrder.objects.get(visit=visit), {"t1": "reactive"}, "บันทึกผิด"))
        with actor_context(counselor.pk):
            with pytest.raises(VisitError):
                move_visit(visit.pk, S.DONE)
            record_notification(corrected.pk, True)
            assert Referral.objects.filter(diagnosis__result_set=corrected).exists()
            assert move_visit(visit.pk, S.DONE).status == S.DONE


def test_visit_cannot_finish_with_unrecorded_result(site_a, counselor, configured):
    visit, _ = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}), pytest.raises(VisitError):
        move_visit(visit.pk, S.DONE)


def test_pending_result_needs_reason_and_reason_is_kept(site_a, counselor, configured):
    extra = choice_test("fictional_extra")
    with site_scope({site_a.pk}):
        with actor_context(counselor.pk):
            client = register_client(PERSON, site_a)
            visit = start_visit(client.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
            move_visit(visit.pk, S.PRETEST)
            save_pretest(visit.pk, last_risk_date=None, kp="msm",
                         test_type_ids=[configured.pk, extra.pk])
            move_visit(visit.pk, S.SPECIMEN)
        collect(visit)
        result_set = confirm(report(LabOrder.objects.get(visit=visit, test_type=configured), {"t1": "nonreactive"}))
        with actor_context(counselor.pk):
            move_visit(visit.pk, S.WAITING_RESULT)
            move_visit(visit.pk, S.POSTTEST)
            record_notification(result_set.pk, True)
            with pytest.raises(VisitError):
                move_visit(visit.pk, S.DONE)
            done = move_visit(visit.pk, S.DONE, "รอผล Lab นอก")
    assert done.pending_results_note == "รอผล Lab นอก"


def test_notification_history_is_append_only_in_database(site_a, counselor, configured):
    _, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        record_notification(result_set.pk, True)
    for sql in ("UPDATE result_notification SET outcome = 'not_notified'",
                "DELETE FROM result_notification"):
        with pytest.raises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)
    with site_scope({site_a.pk}):
        assert ResultNotification.objects.get().outcome == "notified"


# Treatment


def test_doctor_records_treatment_as_prescriber(site_a, counselor, configured):
    visit, _ = visit_with_result(site_a, counselor, configured, "reactive")
    doctor = staff("fictional_md", site_a, "MD")
    with actor_context(doctor.pk), site_scope({site_a.pk}):
        treatment = record_treatment(
            visit.pk, drug="ยาสมมติ", dose="ขนาดสมมติ", diagnosis_id=Diagnosis.objects.get().pk
        )
    assert treatment.created_by == doctor


@pytest.mark.parametrize("role", ["CNS", "LAB", "MT", "REC"])
def test_only_doctor_records_treatment(role, site_a, counselor, configured):
    visit, _ = visit_with_result(site_a, counselor, configured, "reactive")
    user = staff(f"fictional_{role.lower()}", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        record_treatment(visit.pk, drug="ยาสมมติ", dose="ขนาดสมมติ")


def test_treatment_needs_drug_and_dose(site_a, counselor, configured):
    visit, _ = visit_with_result(site_a, counselor, configured, "reactive")
    doctor = staff("fictional_md", site_a, "MD")
    with actor_context(doctor.pk), site_scope({site_a.pk}), pytest.raises(FollowUpError):
        record_treatment(visit.pk, drug="ยาสมมติ", dose="")


# Configuration


def test_follow_up_result_must_be_a_rule_output(admin, site_a, ruled_test):
    with actor_context(admin.pk), site_scope({site_a.pk}), pytest.raises(FollowUpError):
        add_result_follow_up(ruled_test, result="maybe", action=ResultFollowUp.Action.REFERRAL)


def test_appointment_follow_up_needs_type(admin, site_a, ruled_test):
    with actor_context(admin.pk), site_scope({site_a.pk}), pytest.raises(FollowUpError):
        add_result_follow_up(ruled_test, result="negative", action=ResultFollowUp.Action.APPOINTMENT)


def test_follow_up_needs_a_live_rule(admin, site_a):
    plain = choice_test("fictional_plain")
    with actor_context(admin.pk), site_scope({site_a.pk}), pytest.raises(FollowUpError):
        add_result_follow_up(plain, result="positive", action=ResultFollowUp.Action.REFERRAL)


def test_only_super_admin_configures_follow_ups(site_a, ruled_test, counselor):
    with actor_context(counselor.pk), site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        add_result_follow_up(ruled_test, result="positive", action=ResultFollowUp.Action.REFERRAL)


# Pages


def test_posttest_page_records_notification_and_finishes(login_as, site_a, counselor, configured):
    visit, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    client = login_as(counselor)
    page = client.get(f"/visits/{visit.pk}/posttest/").content.decode()
    assert "positive" in page
    assert "ยังไม่บันทึก" in page
    client.post(f"/visits/{visit.pk}/posttest/", {"action": "notified", "result_set": result_set.pk})
    assert "ส่งต่อ" in client.get(f"/visits/{visit.pk}/posttest/").content.decode()
    client.post(f"/visits/{visit.pk}/move/", {"to": "done"})
    visit.refresh_from_db()
    assert visit.status == S.DONE


def test_posttest_page_rejects_result_set_of_another_visit(login_as, site_a, counselor, configured):
    visit, _ = visit_with_result(site_a, counselor, configured, "reactive")
    response = login_as(counselor).post(
        f"/visits/{visit.pk}/posttest/", {"action": "notified", "result_set": 999999}
    )
    assert response.status_code == 404


def test_posttest_page_hidden_from_reception(login_as, site_a, counselor, configured):
    visit, _ = visit_with_result(site_a, counselor, configured, "reactive")
    reception = staff("fictional_rec", site_a, "REC")
    assert login_as(reception).get(f"/visits/{visit.pk}/posttest/").status_code == 403


def test_super_admin_adds_follow_up_on_catalog_page(login_as, admin, ruled_test):
    client = login_as(admin)
    client.post(
        f"/settings/tests/{ruled_test.pk}/",
        {"action": "add_follow_up", "result": "positive", "follow_up_action": "referral"},
    )
    assert ResultFollowUp.objects.filter(test_type=ruled_test, result="positive").exists()


def test_appointment_type_days_editable_by_super_admin(login_as, admin):
    item = AppointmentType.objects.get(code="inconclusive_retest")
    login_as(admin).post(
        "/settings/appointment-types/",
        {"appointment_type": item.pk, "name": item.name, "default_days": "21", "is_active": "on"},
    )
    item.refresh_from_db()
    assert item.default_days == 21
