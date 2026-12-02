"""All people, tests and dates here are fictional. Windows are test values only."""
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core.context import actor_context, site_scope
from core.models import ChoiceOption
from lab.models import LabOrder, TestType
from lab.services import save_test_type
from visits.models import RiskAssessment, ServiceSession, Visit
from modules.testing.pretest import save_pretest, window_end
from tests.lab_helpers import to_step
from visits.services import VisitError, open_session, start_visit

S = Visit.Status
PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))


@pytest.fixture
def counselor(member, site_a):
    return member("fictional_cns", site_a, "CNS")


@pytest.fixture
def at_a(counselor, site_a):
    with actor_context(counselor.pk), site_scope({site_a.pk}):
        yield


@pytest.fixture
def tests_14_and_30(db):
    short = TestType.objects.create(code="fictional_short", name="ตรวจสมมติ ก", window_days=14)
    long = TestType.objects.create(code="fictional_long", name="ตรวจสมมติ ข", window_days=30)
    return short, long


@pytest.fixture
def visit_at_pretest(at_a, site_a):
    client = register_client(PERSON, site_a)
    session = open_session(site_a, ServiceSession.Kind.FIXED)
    visit = start_visit(client.pk, session, "walk_in")
    return to_step(visit, "pretest")


def record(visit, tests, last_risk_date=None, kp="msm"):
    return save_pretest(
        visit.pk,
        last_risk_date=last_risk_date,
        kp=kp,
        test_type_ids=[test.pk for test in tests],
    )


def orders_of(visit):
    return set(LabOrder.objects.filter(visit=visit).values_list("test_type__code", flat=True))


def test_window_end_uses_longest_window_of_tests_ordered(tests_14_and_30):
    risk = date(2026, 1, 1)
    assert window_end(risk, tests_14_and_30) == date(2026, 1, 31)
    assert window_end(risk, tests_14_and_30[:1]) == date(2026, 1, 15)


def test_window_end_unknown_without_risk_date_or_tests(tests_14_and_30):
    assert window_end(None, tests_14_and_30) is None
    assert window_end(date(2026, 1, 1), []) is None


def test_pretest_saves_kp_orders_and_window(visit_at_pretest, tests_14_and_30):
    risk = timezone.localdate() - timedelta(days=3)
    assessment = record(visit_at_pretest, tests_14_and_30[:1], risk, kp="tgw")
    visit_at_pretest.refresh_from_db()
    assert visit_at_pretest.kp == "tgw"
    assert assessment.window_end_date == risk + timedelta(days=14)
    assert orders_of(visit_at_pretest) == {"fictional_short"}


def test_saving_again_replaces_orders_and_keeps_history(visit_at_pretest, tests_14_and_30):
    short, long = tests_14_and_30
    record(visit_at_pretest, [short])
    record(visit_at_pretest, [long])
    assert orders_of(visit_at_pretest) == {"fictional_long"}
    assert LabOrder.all_objects.filter(visit=visit_at_pretest).count() == 2
    assert RiskAssessment.objects.filter(visit=visit_at_pretest).count() == 1


def test_future_risk_date_is_rejected(visit_at_pretest, tests_14_and_30):
    with pytest.raises(VisitError):
        record(visit_at_pretest, tests_14_and_30, timezone.localdate() + timedelta(days=1))


@pytest.mark.parametrize("kp", ["", "forged"])
def test_kp_must_be_a_configured_option(visit_at_pretest, tests_14_and_30, kp):
    with pytest.raises(VisitError):
        record(visit_at_pretest, tests_14_and_30, kp=kp)


def test_deactivated_kp_option_is_rejected(visit_at_pretest, tests_14_and_30):
    option = ChoiceOption.objects.get(group=ChoiceOption.Group.KP, code="msm")
    option.is_active = False
    option.save()
    with pytest.raises(VisitError):
        record(visit_at_pretest, tests_14_and_30, kp="msm")


def test_inactive_test_cannot_be_ordered(visit_at_pretest, tests_14_and_30):
    short = tests_14_and_30[0]
    short.is_active = False
    short.save()
    with pytest.raises(VisitError):
        record(visit_at_pretest, [short])


def test_pretest_only_at_pretest_step(at_a, site_a, tests_14_and_30):
    client = register_client(PERSON, site_a)
    visit = start_visit(client.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
    with pytest.raises(VisitError):
        record(visit, tests_14_and_30)


def test_pretest_locked_after_moving_on(visit_at_pretest, tests_14_and_30):
    record(visit_at_pretest, tests_14_and_30)
    to_step(visit_at_pretest, "specimen")
    with pytest.raises(VisitError):
        record(visit_at_pretest, tests_14_and_30[:1])


@pytest.mark.parametrize("role", ["REC", "LAB", "MT", "SA"])
def test_only_counseling_roles_record_pretest(role, member, site_a, visit_at_pretest, tests_14_and_30):
    user = member("fictional_user", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        record(visit_at_pretest, tests_14_and_30)


def test_cannot_reach_specimen_without_pretest(visit_at_pretest):
    with pytest.raises(VisitError):
        to_step(visit_at_pretest, "specimen")


def test_cannot_reach_specimen_with_tests_removed(visit_at_pretest, tests_14_and_30):
    record(visit_at_pretest, tests_14_and_30)
    for order in LabOrder.objects.filter(visit=visit_at_pretest):
        order.delete()
    with pytest.raises(VisitError):
        to_step(visit_at_pretest, "specimen")


def test_window_change_affects_only_later_records(
    member, site_a, visit_at_pretest, tests_14_and_30
):
    short = tests_14_and_30[0]
    risk = date(2026, 1, 1)
    assessment = record(visit_at_pretest, [short], risk)
    admin = member("fictional_su", site_a, "SU")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        save_test_type(code="", name=short.name, window_days=45, test_type=short)
    assessment.refresh_from_db()
    assert assessment.window_end_date == date(2026, 1, 15)


@pytest.mark.parametrize("role", ["SA", "CNS", "MT"])
def test_only_super_admin_edits_catalog(role, member, site_a):
    user = member("fictional_user", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        save_test_type(code="fictional_x", name="ตรวจสมมติ", window_days=14)


def test_catalog_code_never_changes(member, site_a, tests_14_and_30):
    short = tests_14_and_30[0]
    admin = member("fictional_su", site_a, "SU")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        save_test_type(code="renamed", name="ชื่อใหม่", window_days=14, test_type=short)
    short.refresh_from_db()
    assert short.code == "fictional_short"
    assert short.name == "ชื่อใหม่"


# Pages


def test_pretest_page_saves_and_shows_window(login_as, counselor, visit_at_pretest, tests_14_and_30):
    client = login_as(counselor)
    risk = timezone.localdate() - timedelta(days=2)
    client.post(
        f"/visits/{visit_at_pretest.pk}/pretest/",
        {"last_risk_date": risk.isoformat(), "kp": "msm", "tests": [tests_14_and_30[0].pk]},
    )
    page = client.get(f"/visits/{visit_at_pretest.pk}/pretest/").content.decode()
    assert "ยังอยู่ใน Window period" in page
    assert orders_of(visit_at_pretest) == {"fictional_short"}


def test_pretest_page_rejects_buddhist_year_typed_as_date(
    login_as, counselor, visit_at_pretest, tests_14_and_30
):
    client = login_as(counselor)
    response = client.post(
        f"/visits/{visit_at_pretest.pk}/pretest/",
        {"last_risk_date": "2569-01-01", "kp": "msm", "tests": [tests_14_and_30[0].pk]},
    )
    assert "last_risk_date" in response.context["form"].errors
    assert not RiskAssessment.objects.exists()


def test_pretest_page_of_other_site_is_not_found(member, login_as, site_b, visit_at_pretest):
    client = login_as(member("fictional_cns_b", site_b, "CNS"))
    assert client.get(f"/visits/{visit_at_pretest.pk}/pretest/").status_code == 404


def test_pretest_page_forbidden_for_reception(member, login_as, site_a, visit_at_pretest):
    client = login_as(member("fictional_rec", site_a, "REC"))
    assert client.get(f"/visits/{visit_at_pretest.pk}/pretest/").status_code == 403


def test_catalog_and_option_pages_need_super_admin(member, login_as, site_a):
    client = login_as(member("fictional_sa", site_a, "SA"))
    assert client.get("/settings/tests/").status_code == 403
    assert client.get("/settings/options/").status_code == 403


def test_super_admin_adds_test_and_option(member, login_as, site_a):
    client = login_as(member("fictional_su", site_a, "SU"))
    client.post("/settings/tests/", {"code": "fictional_new", "name": "ตรวจใหม่", "window_days": "14", "is_active": "on"})
    client.post("/settings/options/", {"action": "add", "group": "kp", "code": "fictional_kp", "label": "กลุ่มสมมติ"})
    assert TestType.objects.filter(code="fictional_new", window_days=14).exists()
    assert ChoiceOption.objects.filter(group="kp", code="fictional_kp").exists()


@pytest.mark.parametrize("window_days", ["0", "366", "abc", "-1"])
def test_invalid_window_is_rejected(member, login_as, site_a, window_days):
    client = login_as(member("fictional_su", site_a, "SU"))
    client.post("/settings/tests/", {"code": "fictional_bad", "name": "ตรวจ", "window_days": window_days})
    assert not TestType.objects.filter(code="fictional_bad").exists()


def test_option_cannot_be_added_to_unknown_group(member, login_as, site_a):
    client = login_as(member("fictional_su", site_a, "SU"))
    client.post("/settings/options/", {"action": "add", "group": "forged", "code": "x", "label": "y"})
    assert not ChoiceOption.objects.filter(group="forged").exists()


def test_option_toggle_keeps_the_row(member, login_as, site_a):
    option = ChoiceOption.objects.get(group="kp", code="msm")
    client = login_as(member("fictional_su", site_a, "SU"))
    client.post("/settings/options/", {"action": "toggle", "option": option.pk})
    option.refresh_from_db()
    assert not option.is_active
