"""All people, kits and rules here are fictional and are not real testing guidelines."""
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core.context import actor_context, site_scope
from core.models import AuditLog
from lab.models import (
    Assay,
    Diagnosis,
    LabOrder,
    LabRecordLocked,
    ResultSet,
    ResultValue,
    Specimen,
    TestKit,
)
from lab.services import add_assay, add_kit, set_interpretation_rule
from lab.workflow import (
    LabError,
    ReportedValue,
    confirm_results,
    confirmed_results,
    preview,
    record_specimen,
    reject_results,
    report_results,
)
from rules.models import Rule
from tests.lab_helpers import choice_test, collect, confirm, lab_users, report, staff, to_step
from visits.models import ServiceSession, Visit
from modules.testing.pretest import save_pretest
from modules.testing.pretest import testing_record as record_of
from visits.services import VisitError, open_session, start_visit

S = Visit.Status
RULE = "fictional_three_step"
LOGIC = {
    "if": [
        {"==": [{"var": "a1"}, "nonreactive"]},
        "negative",
        {"and": [{"==": [{"var": "a2"}, "reactive"]}, {"==": [{"var": "a3"}, "reactive"]}]},
        "positive",
        "inconclusive",
    ]
}
CASES = [
    {"facts": {"a1": "nonreactive"}, "expected": "negative"},
    {"facts": {"a1": "reactive", "a2": "reactive", "a3": "reactive"}, "expected": "positive"},
    {"facts": {"a1": "reactive", "a2": "nonreactive"}, "expected": "inconclusive"},
]
PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))


@pytest.fixture
def counselor(site_a):
    return staff("fictional_cns", site_a, "CNS")


@pytest.fixture
def live_rule(site_a):
    author = staff("fictional_su", site_a, "SU")
    approver = staff("fictional_approver", site_a, "MD", license_number="FICTION-AP")
    approver.is_rule_approver = True
    approver.save()
    rule = Rule.objects.create(code=RULE, name="กฎสมมติ", category=Rule.Category.INTERPRETATION)
    with actor_context(author.pk):
        version = rule.new_draft(
            logic=LOGIC, allowed_results=["positive", "negative", "inconclusive"], test_cases=CASES
        )
    with actor_context(approver.pk):
        version.approve()
    return rule


@pytest.fixture
def hiv_like(live_rule):
    return choice_test("fictional_hiv", rule_code=RULE, assay_codes=("a1", "a2", "a3"))


@pytest.fixture
def plain_test(db):
    return choice_test("fictional_plain")


def visit_at_specimen(site, counselor, tests):
    with actor_context(counselor.pk), site_scope({site.pk}):
        client = register_client(PERSON, site)
        session = open_session(site, ServiceSession.Kind.FIXED)
        visit = start_visit(client.pk, session, "walk_in")
        to_step(visit, "pretest")
        save_pretest(visit.pk, last_risk_date=None, kp="msm", test_type_ids=[t.pk for t in tests])
        return to_step(visit, "specimen")


@pytest.fixture
def in_site(site_a):
    with site_scope({site_a.pk}):
        yield


@pytest.fixture
def hiv_visit(in_site, site_a, counselor, hiv_like):
    visit = visit_at_specimen(site_a, counselor, [hiv_like])
    collect(visit)
    return visit


@pytest.fixture
def hiv_order(hiv_visit):
    return LabOrder.objects.get(visit=hiv_visit)


# Specimens


def test_specimen_number_uses_site_code_date_and_sequence(in_site, site_a, counselor, plain_test):
    first = collect(visit_at_specimen(site_a, counselor, [plain_test]))
    assert first.number == f"TA-{timezone.localdate():%y%m%d}-001"
    assert LabOrder.objects.get(visit=first.visit).specimen == first


def test_specimen_only_at_specimen_step(in_site, hiv_visit):
    reporter, _ = lab_users(hiv_visit.site)
    with actor_context(reporter.pk), pytest.raises(LabError):
        record_specimen(hiv_visit.pk, "venous_blood", timezone.now())


def test_specimen_blocked_before_specimen_step_and_worklist_follows_step(
    in_site, site_a, counselor, plain_test, login_as
):
    with actor_context(counselor.pk):
        client = register_client(PERSON, site_a)
        visit = start_visit(client.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
        to_step(visit, "pretest")
        save_pretest(visit.pk, last_risk_date=None, kp="msm", test_type_ids=[plain_test.pk])
    reporter, _ = lab_users(site_a)
    with actor_context(reporter.pk), pytest.raises(LabError, match="ขั้นเจาะเลือด"):
        record_specimen(visit.pk, "venous_blood", timezone.now())
    page = login_as(reporter)
    assert client.uic not in page.get("/lab/").content.decode()
    with actor_context(counselor.pk):
        to_step(visit, "specimen")
    assert client.uic in page.get("/lab/").content.decode()
    assert collect(visit).visit == visit


@pytest.mark.parametrize("offset", [timedelta(minutes=5), -timedelta(days=1)])
def test_collection_time_must_be_real(in_site, site_a, counselor, plain_test, offset):
    visit = visit_at_specimen(site_a, counselor, [plain_test])
    reporter, _ = lab_users(site_a)
    with actor_context(reporter.pk), pytest.raises(LabError):
        record_specimen(visit.pk, "venous_blood", timezone.now() + offset)


def test_collection_in_the_minute_the_visit_started_is_accepted(
    in_site, site_a, counselor, plain_test
):
    """The form takes minutes only, so its own default must pass right after check-in."""
    visit = visit_at_specimen(site_a, counselor, [plain_test])
    same_minute = timezone.localtime(visit.created_at).replace(second=0, microsecond=0)
    reporter, _ = lab_users(site_a)
    with actor_context(reporter.pk):
        with pytest.raises(LabError):
            record_specimen(visit.pk, "venous_blood", same_minute - timedelta(minutes=1))
        assert record_specimen(visit.pk, "venous_blood", same_minute).collected_at == same_minute


def test_unknown_collection_method_is_rejected(in_site, site_a, counselor, plain_test):
    visit = visit_at_specimen(site_a, counselor, [plain_test])
    reporter, _ = lab_users(site_a)
    with actor_context(reporter.pk), pytest.raises(LabError):
        record_specimen(visit.pk, "forged", timezone.now())


def test_counselor_cannot_record_specimen(in_site, site_a, counselor, plain_test):
    visit = visit_at_specimen(site_a, counselor, [plain_test])
    with actor_context(counselor.pk), pytest.raises(PermissionDenied):
        record_specimen(visit.pk, "venous_blood", timezone.now())


def test_visit_needs_specimen_before_waiting_result(in_site, site_a, counselor, plain_test):
    visit = visit_at_specimen(site_a, counselor, [plain_test])
    with actor_context(counselor.pk), pytest.raises(VisitError):
        to_step(visit, "waiting_result")


# Reporting


def test_report_creates_pending_version(hiv_order):
    result_set = report(hiv_order, {"a1": "nonreactive"})
    hiv_order.refresh_from_db()
    assert result_set.version == 1
    assert result_set.status == ResultSet.Status.REPORTED
    assert hiv_order.status == LabOrder.Status.REPORTED


def test_report_rejects_value_outside_options(hiv_order):
    with pytest.raises(LabError):
        report(hiv_order, {"a1": "positive"})


def test_report_rejects_assay_of_another_test(hiv_order, plain_test):
    reporter, _ = lab_users(hiv_order.site)
    other = plain_test.assays.get()
    with actor_context(reporter.pk), pytest.raises(LabError):
        report_results(hiv_order.pk, [ReportedValue(other.pk, None, "reactive")])


def test_report_needs_at_least_one_value(hiv_order):
    with pytest.raises(LabError):
        report(hiv_order, {})


def test_second_pending_report_is_blocked(hiv_order):
    report(hiv_order, {"a1": "nonreactive"})
    with pytest.raises(LabError):
        report(hiv_order, {"a1": "nonreactive"})


def test_counselor_cannot_report(hiv_order, counselor):
    assay = Assay.objects.get(test_type=hiv_order.test_type, code="a1")
    with actor_context(counselor.pk), pytest.raises(PermissionDenied):
        report_results(hiv_order.pk, [ReportedValue(assay.pk, None, "nonreactive")])


@pytest.fixture
def numeric_order(in_site, site_a, counselor):
    test_type = choice_test("fictional_numeric", assay_codes=())
    admin = staff("fictional_su", site_a, "SU")
    with actor_context(admin.pk):
        number = add_assay(test_type, code="cd4", name="CD4", kind=Assay.Kind.NUMBER,
                           unit="cells/uL", min_value=0, max_value=3000)
        titer = add_assay(test_type, code="rpr", name="RPR", kind=Assay.Kind.TITER)
    visit = visit_at_specimen(site_a, counselor, [test_type])
    collect(visit)
    return LabOrder.objects.get(visit=visit), number, titer


@pytest.mark.parametrize("raw", ["-1", "3000.5", "abc", "NaN", "Infinity"])
def test_number_outside_range_or_not_a_number_is_rejected(numeric_order, raw):
    order, number, _ = numeric_order
    reporter, _ = lab_users(order.site)
    with actor_context(reporter.pk), pytest.raises(LabError):
        report_results(order.pk, [ReportedValue(number.pk, None, raw)])


@pytest.mark.parametrize("raw, stored", [("1:8", 8), ("16", 16), ("1 : 32", 32)])
def test_titer_accepts_common_forms(numeric_order, raw, stored):
    order, _, titer = numeric_order
    reporter, _ = lab_users(order.site)
    with actor_context(reporter.pk):
        result_set = report_results(order.pk, [ReportedValue(titer.pk, None, raw)])
    assert result_set.values.get().titer == stored


@pytest.mark.parametrize("raw", ["1:0", "1:", "x:8", "8:1"])
def test_bad_titer_is_rejected(numeric_order, raw):
    order, _, titer = numeric_order
    reporter, _ = lab_users(order.site)
    with actor_context(reporter.pk), pytest.raises(LabError):
        report_results(order.pk, [ReportedValue(titer.pk, None, raw)])


@pytest.fixture
def kits(hiv_order):
    admin = staff("fictional_su", hiv_order.site, "SU")
    assay = Assay.objects.get(test_type=hiv_order.test_type, code="a1")
    with actor_context(admin.pk):
        good = add_kit(assay, brand="ยี่ห้อสมมติ", lot="L1", expiry_date=timezone.localdate())
        expired = add_kit(assay, brand="ยี่ห้อสมมติ", lot="L0",
                          expiry_date=timezone.localdate() - timedelta(days=1))
    return assay, good, expired


def test_kit_is_required_once_kits_exist(kits, hiv_order):
    assay, _, _ = kits
    reporter, _ = lab_users(hiv_order.site)
    with actor_context(reporter.pk), pytest.raises(LabError):
        report_results(hiv_order.pk, [ReportedValue(assay.pk, None, "nonreactive")])


def test_expired_kit_is_rejected(kits, hiv_order):
    assay, _, expired = kits
    reporter, _ = lab_users(hiv_order.site)
    with actor_context(reporter.pk), pytest.raises(LabError):
        report_results(hiv_order.pk, [ReportedValue(assay.pk, expired.pk, "nonreactive")])


def test_valid_kit_and_lot_are_recorded(kits, hiv_order):
    assay, good, _ = kits
    reporter, _ = lab_users(hiv_order.site)
    with actor_context(reporter.pk):
        result_set = report_results(hiv_order.pk, [ReportedValue(assay.pk, good.pk, "nonreactive")])
    assert result_set.values.get().kit == good


# Two-person confirmation


def test_reporter_cannot_confirm_own_result(hiv_order):
    result_set = report(hiv_order, {"a1": "nonreactive"})
    reporter, _ = lab_users(hiv_order.site)
    reporter.license_number = "FICTION-LAB"
    reporter.save()
    staff(reporter.username, hiv_order.site, "MT")
    with actor_context(reporter.pk), pytest.raises(PermissionDenied):
        confirm_results(result_set.pk)


def test_confirmer_needs_license(hiv_order):
    result_set = report(hiv_order, {"a1": "nonreactive"})
    unlicensed = staff("fictional_mt_nolicense", hiv_order.site, "MT")
    with actor_context(unlicensed.pk), pytest.raises(PermissionDenied):
        confirm_results(result_set.pk)


@pytest.mark.parametrize("role", ["LAB", "CNS", "MD", "SA"])
def test_only_medical_technologist_confirms(role, hiv_order):
    result_set = report(hiv_order, {"a1": "nonreactive"})
    user = staff(f"fictional_{role.lower()}", hiv_order.site, role, license_number="FICTION-X")
    with actor_context(user.pk), pytest.raises(PermissionDenied):
        confirm_results(result_set.pk)


def test_database_rejects_same_person_as_reporter_and_reviewer(hiv_order):
    result_set = report(hiv_order, {"a1": "nonreactive"})
    with pytest.raises(IntegrityError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE result_set SET status='confirmed', reviewed_by_id=reported_by_id, "
                "reviewed_at=now() WHERE id=%s",
                [result_set.pk],
            )


# Interpretation


@pytest.mark.parametrize(
    "values, expected",
    [
        ({"a1": "nonreactive"}, "negative"),
        ({"a1": "reactive", "a2": "reactive", "a3": "reactive"}, "positive"),
        ({"a1": "reactive", "a2": "nonreactive"}, "inconclusive"),
    ],
)
def test_confirmation_creates_diagnosis_from_rule(hiv_order, values, expected):
    result_set = confirm(report(hiv_order, values))
    diagnosis = Diagnosis.objects.get(order=hiv_order)
    assert diagnosis.result == expected
    assert diagnosis.result_set == result_set
    assert diagnosis.rule_version.rule.code == RULE
    assert not diagnosis.is_correction


def test_reviewer_sees_interpretation_before_confirming(hiv_order):
    result_set = report(hiv_order, {"a1": "nonreactive"})
    interpreted, problem = preview(result_set)
    assert interpreted.value == "negative"
    assert problem == ""
    assert not Diagnosis.objects.exists()


def test_missing_needed_result_blocks_confirmation(hiv_order):
    result_set = report(hiv_order, {"a1": "reactive", "a2": "reactive"})
    _, problem = preview(result_set)
    assert "a3" in problem
    with pytest.raises(LabError):
        confirm(result_set)
    result_set.refresh_from_db()
    assert result_set.status == ResultSet.Status.REPORTED
    assert not Diagnosis.objects.exists()


def test_no_approved_rule_blocks_confirmation(in_site, site_a, counselor):
    unapproved = choice_test("fictional_norule", rule_code="fictional_missing_rule")
    visit = visit_at_specimen(site_a, counselor, [unapproved])
    collect(visit)
    result_set = report(LabOrder.objects.get(visit=visit), {"t1": "reactive"})
    with pytest.raises(LabError):
        confirm(result_set)


def test_test_without_rule_confirms_values_only(in_site, site_a, counselor, plain_test):
    visit = visit_at_specimen(site_a, counselor, [plain_test])
    collect(visit)
    order = LabOrder.objects.get(visit=visit)
    confirm(report(order, {"t1": "reactive"}))
    order.refresh_from_db()
    assert order.status == LabOrder.Status.CONFIRMED
    assert not Diagnosis.objects.exists()


def test_diagnosis_cannot_be_edited_or_deleted(hiv_order):
    confirm(report(hiv_order, {"a1": "nonreactive"}))
    diagnosis = Diagnosis.objects.get()
    diagnosis.result = "positive"
    with pytest.raises(LabRecordLocked):
        diagnosis.save()
    with pytest.raises(LabRecordLocked):
        Diagnosis.objects.get().delete()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE diagnosis SET result = 'positive'",
        "UPDATE diagnosis SET rule_version_id = rule_version_id + 1000",
        "DELETE FROM diagnosis",
        "UPDATE result_value SET option_code = 'reactive'",
        "DELETE FROM result_value",
        "UPDATE result_set SET reported_by_id = reviewed_by_id",
        "UPDATE result_set SET status = 'reported'",
        "DELETE FROM result_set",
    ],
)
def test_database_rejects_tampering_with_results(hiv_order, sql):
    confirm(report(hiv_order, {"a1": "nonreactive"}))
    with pytest.raises(DatabaseError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql)
    assert Diagnosis.objects.get().result == "negative"


# Rejection and correction


def test_rejected_result_can_be_reported_again(hiv_order):
    first = report(hiv_order, {"a1": "reactive"})
    _, confirmer = lab_users(hiv_order.site)
    with actor_context(confirmer.pk):
        reject_results(first.pk, "เลือกผลผิดช่อง")
    hiv_order.refresh_from_db()
    assert hiv_order.status == LabOrder.Status.ORDERED
    second = report(hiv_order, {"a1": "nonreactive"})
    assert second.version == 2


def test_rejection_needs_reason(hiv_order):
    result_set = report(hiv_order, {"a1": "reactive"})
    _, confirmer = lab_users(hiv_order.site)
    with actor_context(confirmer.pk), pytest.raises(LabError):
        reject_results(result_set.pk, " ")


def test_correction_needs_reason(hiv_order):
    confirm(report(hiv_order, {"a1": "nonreactive"}))
    with pytest.raises(LabError):
        report(hiv_order, {"a1": "reactive", "a2": "reactive", "a3": "reactive"})


def test_correction_supersedes_and_marks_new_diagnosis(hiv_order):
    first = confirm(report(hiv_order, {"a1": "nonreactive"}))
    pending = report(
        hiv_order, {"a1": "reactive", "a2": "reactive", "a3": "reactive"}, "บันทึกผลสลับเคส"
    )
    assert Diagnosis.objects.get(status=Diagnosis.Status.CURRENT).result == "negative"

    confirm(pending)
    first.refresh_from_db()
    assert first.status == ResultSet.Status.SUPERSEDED
    old, new = Diagnosis.objects.order_by("pk")
    assert old.status == Diagnosis.Status.SUPERSEDED
    assert old.result == "negative"
    assert new.status == Diagnosis.Status.CURRENT
    assert new.result == "positive"
    assert new.is_correction
    assert ResultValue.objects.filter(result_set=first).exists()


# Visibility


def test_counselor_sees_only_confirmed_results(hiv_order, hiv_visit, counselor):
    report(hiv_order, {"a1": "nonreactive"})
    with actor_context(counselor.pk):
        assert confirmed_results(hiv_visit) == []
    confirm(ResultSet.objects.get())
    with actor_context(counselor.pk):
        [(result_set, diagnosis)] = confirmed_results(hiv_visit)
    assert diagnosis.result == "negative"


def test_reception_cannot_see_results(hiv_visit, site_a):
    reception = staff("fictional_rec", site_a, "REC")
    with actor_context(reception.pk), pytest.raises(PermissionDenied):
        confirmed_results(hiv_visit)


def test_posttest_needs_a_confirmed_result(hiv_order, hiv_visit, counselor):
    with actor_context(counselor.pk):
        to_step(hiv_visit, "waiting_result")
        with pytest.raises(VisitError):
            to_step(hiv_visit, "posttest")
    confirm(report(hiv_order, {"a1": "nonreactive"}))
    with actor_context(counselor.pk):
        to_step(hiv_visit, "posttest")
        assert record_of(hiv_visit).step == "posttest"


def test_catalog_rule_link_must_be_an_interpretation_rule(site_a, live_rule, plain_test):
    from lab.services import CatalogError

    admin = staff("fictional_su", site_a, "SU")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        with pytest.raises(CatalogError):
            set_interpretation_rule(plain_test, "no_such_rule")
        set_interpretation_rule(plain_test, RULE)
    plain_test.refresh_from_db()
    assert plain_test.interpretation_rule_code == RULE


# Pages


def test_lab_pages_show_uic_and_specimen_number_but_no_name(login_as, hiv_order):
    reporter, _ = lab_users(hiv_order.site)
    page = login_as(reporter).get("/lab/").content.decode()
    assert hiv_order.specimen.number in page
    assert "กร050343" in page
    assert "กมล" not in page


def test_report_and_confirm_through_pages(client, login_as, hiv_order):
    reporter, confirmer = lab_users(hiv_order.site)
    a1 = Assay.objects.get(test_type=hiv_order.test_type, code="a1")
    login_as(reporter).post(f"/lab/orders/{hiv_order.pk}/report/", {f"value_{a1.pk}": "nonreactive"})
    result_set = ResultSet.objects.get()
    review = login_as(reporter).get(f"/lab/results/{result_set.pk}/")
    assert review.status_code == 403

    page = login_as(confirmer).get(f"/lab/results/{result_set.pk}/").content.decode()
    assert "negative" in page
    login_as(confirmer).post(f"/lab/results/{result_set.pk}/", {"action": "confirm"})
    assert Diagnosis.objects.get().result == "negative"


def test_results_page_and_slip_hide_name_and_audit_printing(login_as, hiv_order, hiv_visit, counselor):
    confirm(report(hiv_order, {"a1": "nonreactive"}))
    client = login_as(counselor)
    assert "negative" in client.get(f"/visits/{hiv_visit.pk}/results/").content.decode()
    slip = client.get(f"/visits/{hiv_visit.pk}/slip/")
    content = slip.content.decode()
    assert "กร050343" in content
    assert "กมล" not in content
    assert "fictional_cns" in content
    assert "no-store" in slip["Cache-Control"]
    assert AuditLog.objects.filter(action="print_result_slip", user=counselor).exists()


def test_other_site_cannot_open_lab_records(login_as, hiv_order, hiv_visit, site_b):
    outsider = staff("fictional_mt_site_b", site_b, "MT", license_number="FICTION-B")
    client = login_as(outsider)
    assert client.get(f"/lab/orders/{hiv_order.pk}/report/").status_code == 404
    assert client.get(f"/visits/{hiv_visit.pk}/results/").status_code == 404
    assert client.get(f"/lab/specimens/{hiv_order.specimen_id}/label/").status_code == 404


def test_super_admin_configures_assays_kits_and_rule(login_as, site_a, plain_test, live_rule):
    admin = staff("fictional_su", site_a, "SU")
    client = login_as(admin)
    url = f"/settings/tests/{plain_test.pk}/"
    client.post(url, {"action": "add_assay", "code": "rpr", "name": "RPR", "kind": "titer"})
    rpr = Assay.objects.get(code="rpr")
    client.post(url, {"action": "add_kit", "assay": rpr.pk, "brand": "ยี่ห้อสมมติ",
                      "lot": "L9", "expiry_date": "2099-01-01"})
    client.post(url, {"action": "set_rule", "rule_code": RULE})
    client.post(url, {"action": "add_assay", "code": "Bad Code", "name": "x", "kind": "choice"})
    plain_test.refresh_from_db()
    assert TestKit.objects.filter(assay=rpr, lot="L9").exists()
    assert plain_test.interpretation_rule_code == RULE
    assert not Assay.objects.filter(code="Bad Code").exists()


def test_catalog_page_forbidden_to_lab_staff(login_as, site_a, plain_test):
    reporter, confirmer = lab_users(site_a)
    assert login_as(confirmer).get(f"/settings/tests/{plain_test.pk}/").status_code == 403
