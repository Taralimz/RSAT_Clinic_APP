"""R5 reports and indicators. All people, sites and results here are fictional."""
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core.context import actor_context, site_scope
from core.models import AuditLog, UserSite
from followup.models import Referral
from followup.linkage import change_status, save_facility, update_details
from lab.models import LabOrder
from modules.testing.notification import record_notification
from modules.testing.pretest import save_pretest
from reports import dashboard, indicators
from reports.models import ResultClass
from reports.services import ReportConfigError, set_report_group, set_result_class
from tests.lab_helpers import collect, confirm, report, staff, to_step
from tests.test_followup import (  # noqa: F401  (pytest fixtures)
    admin,
    configured,
    counselor,
    ruled_test,
)
from visits.models import ServiceSession
from visits.services import open_session, open_sessions, start_visit

PEOPLE = [
    ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5), sex_at_birth="male"),
    ClientIdentity(first_name="สมชาย", last_name="ทดสอบ", birth_date=date(1980, 7, 1), sex_at_birth="male"),
    ClientIdentity(first_name="มานี", last_name="สมมติ", birth_date=date(2008, 1, 9), sex_at_birth="female"),
]


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def hiv_config(admin, configured, ruled_test):
    with actor_context(admin.pk):
        set_report_group(ruled_test, "hiv")
        set_result_class(ruled_test, result="positive", category="positive")
        set_result_class(ruled_test, result="negative", category="negative")
    return ruled_test


def person_tested(site, counselor, test_type, identity, raw, kp="msm", notify=True):
    """One fictional person tested, confirmed and (by default) told the result."""
    with as_user(counselor, site):
        client = register_client(identity, site)
        clinic = open_sessions(site).filter(kind=ServiceSession.Kind.FIXED).first()
        clinic = clinic or open_session(site, ServiceSession.Kind.FIXED)
        visit = start_visit(client.pk, clinic, "walk_in")
        to_step(visit, "pretest")
        save_pretest(visit.pk, last_risk_date=None, kp=kp, test_type_ids=[test_type.pk])
        to_step(visit, "specimen")
    with site_scope({site.pk}):
        collect(visit)
        result_set = confirm(report(LabOrder.objects.get(visit=visit), {"t1": raw}))
    if notify:
        with as_user(counselor, site):
            record_notification(result_set.pk, True)
    return client, visit


@pytest.fixture
def me_a(site_a):
    return staff("fictional_me", site_a, "ME")


@contextmanager
def as_reporter(user):
    """Like the middleware: the actor's scope is every site they belong to."""
    sites = set(UserSite.objects.filter(user=user).values_list("site_id", flat=True))
    with actor_context(user.pk), site_scope(sites):
        yield


def summary_for(user, site_ids):
    today = timezone.localdate()
    with as_reporter(user):
        return indicators.summary(indicators.allowed_sites(site_ids), today, today)


# Configuration (D84)


def test_result_class_must_be_a_rule_result_and_needs_system_manage(admin, ruled_test, site_a, me_a):
    with actor_context(admin.pk):
        with pytest.raises(ReportConfigError):
            set_result_class(ruled_test, result="made_up", category="positive")
        with pytest.raises(ReportConfigError):
            set_report_group(ruled_test, "forged")
        first = set_result_class(ruled_test, result="positive", category="indeterminate")
        second = set_result_class(ruled_test, result="positive", category="positive")
    assert first.pk != second.pk and ResultClass.objects.count() == 1
    with actor_context(me_a.pk), pytest.raises(PermissionDenied):
        set_result_class(ruled_test, result="positive", category="positive")


def test_settings_page_saves_report_config(login_as, admin, ruled_test):
    client = login_as(admin)
    url = f"/settings/tests/{ruled_test.pk}/"
    client.post(url, {"action": "set_report_group", "report_group": "hiv"})
    client.post(url, {"action": "set_result_class", "result": "positive", "category": "positive"})
    ruled_test.refresh_from_db()
    assert ruled_test.report_group == "hiv"
    assert ResultClass.objects.get().category == "positive"
    assert "การนับในรายงาน" in client.get(url).content.decode()


# Indicators


def test_hts_tst_counts_people_told_and_positives(site_a, counselor, hiv_config, me_a):
    person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive")
    person_tested(site_a, counselor, hiv_config, PEOPLE[1], "nonreactive")
    person_tested(site_a, counselor, hiv_config, PEOPLE[2], "nonreactive", notify=False)
    result = summary_for(me_a, set())
    assert (result.hts_tst.tested, result.hts_tst.positive) == (2, 1)
    assert result.hts_tst.positivity == 50.0
    assert result.unnotified == 1
    assert result.people == 3 and result.encounters == 3
    assert result.records_by_module == []


def test_breakdowns_by_kp_age_and_sex(site_a, counselor, hiv_config, me_a):
    person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive", kp="msm")
    person_tested(site_a, counselor, hiv_config, PEOPLE[2], "nonreactive", kp="tgw")
    by_title = {b.title: b.rows for b in summary_for(me_a, set()).breakdowns}
    year = timezone.localdate().year
    first_band = indicators._age_band(year - 2000)
    assert (first_band, 1, 1) in by_title["ช่วงอายุ"]
    assert (indicators._age_band(year - 2008), 1, 0) in by_title["ช่วงอายุ"]
    assert sum(row[1] for row in by_title["กลุ่ม KP"]) == 2
    assert sum(row[2] for row in by_title["เพศกำเนิด"]) == 1


def test_unclassified_results_and_ungrouped_tests_do_not_count(site_a, counselor, configured, admin, me_a):
    person_tested(site_a, counselor, configured, PEOPLE[0], "reactive")
    assert summary_for(me_a, set()).groups == []
    with actor_context(admin.pk):
        set_report_group(configured, "hiv")
    row = summary_for(me_a, set()).hts_tst
    assert (row.tested, row.positive) == (1, 0)


def test_linkage_rate_and_median_days(site_a, counselor, hiv_config, me_a):
    person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive")
    person_tested(site_a, counselor, hiv_config, PEOPLE[1], "reactive")
    sa = staff("fictional_sa", site_a, "SA")
    with as_user(sa, site_a):
        facility = save_facility(site_a, name="โรงพยาบาลสมมติ")
    with as_user(counselor, site_a):
        referral = Referral.objects.order_by("pk").first()
        update_details(referral.pk, facility_id=facility.pk, destination_response="")
        change_status(referral.pk, "treatment_started", event_date=timezone.localdate())
    link = summary_for(me_a, set()).linkage
    assert (link.positives, link.started, link.rate, link.median_days) == (2, 1, 50.0, 0)


def test_dates_outside_the_period_are_left_out(site_a, counselor, hiv_config, me_a):
    person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive")
    yesterday = timezone.localdate() - timedelta(days=1)
    with as_reporter(me_a):
        result = indicators.summary({site_a.pk}, yesterday, yesterday)
    assert result.groups == [] and result.encounters == 0


# Site limits and permissions


def test_report_sites_follow_permission(site_a, site_b, me_a, counselor):
    with as_reporter(me_a):
        assert indicators.report_sites() == {site_a.pk}
        with pytest.raises(PermissionDenied):
            indicators.allowed_sites({site_b.pk})
    with as_reporter(counselor), pytest.raises(PermissionDenied):
        indicators.report_sites()


def test_other_sites_data_is_not_counted(site_a, site_b, counselor, hiv_config):
    person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive")
    me_b = staff("fictional_me_b", site_b, "ME")
    assert summary_for(me_b, set()).groups == []


def test_report_pages_need_permission_and_reject_foreign_sites(login_as, site_a, site_b, me_a, counselor):
    assert login_as(counselor).get("/reports/").status_code == 403
    client = login_as(me_a)
    assert client.get("/reports/").status_code == 200
    assert client.get(f"/reports/?site={site_b.pk}").status_code == 403
    assert client.get("/reports/?site=x").status_code == 404


def test_csv_export_is_audited_and_has_no_identifiers(login_as, site_a, counselor, hiv_config, me_a):
    client_row, _ = person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive")
    response = login_as(me_a).get("/reports/export.csv")
    body = response.content.decode("utf-8")
    assert body.startswith("﻿") and "HIV" in body
    assert client_row.uic not in body and "กมล" not in body
    assert AuditLog.objects.filter(action="export_report", user=me_a, site=site_a).count() == 1


def test_case_list_uses_reference_code_and_is_audited(login_as, site_a, counselor, hiv_config, me_a):
    client_row, _ = person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive")
    person_tested(site_a, counselor, hiv_config, PEOPLE[1], "nonreactive")
    page = login_as(me_a).get("/reports/cases/?group=hiv&category=positive").content.decode()
    assert client_row.report_ref in page
    assert client_row.uic not in page
    assert page.count("<tr>") == 2  # header + one positive
    assert AuditLog.objects.filter(action="view_case_list", user=me_a, site=site_a).exists()


def test_case_list_needs_case_permission_and_valid_filters(login_as, site_a, admin):
    su = staff("fictional_su_a", site_a, "SU")
    assert login_as(su).get("/reports/cases/?group=hiv&category=positive").status_code == 403
    me = staff("fictional_me2", site_a, "ME")
    client = login_as(me)
    assert client.get("/reports/cases/?group=forged").status_code == 404
    assert client.get("/reports/cases/?group=hiv&category=forged").status_code == 404


def test_merged_client_counts_once(site_a, counselor, hiv_config, me_a):
    first, _ = person_tested(site_a, counselor, hiv_config, PEOPLE[0], "nonreactive")
    second, _ = person_tested(site_a, counselor, hiv_config, PEOPLE[1], "nonreactive")
    with as_user(counselor, site_a):
        second.merged_into = first
        second.save()
    assert summary_for(me_a, set()).hts_tst.tested == 1


# Reporting views have no PII (D86)


PII_COLUMNS = {"first_name", "last_name", "national_id", "phone", "line_id", "address", "birth_date",
               "uic", "nickname", "value", "value_hash", "client_id_hash"}


def test_reporting_views_expose_no_identifying_columns(db):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'reporting'"
        )
        columns = cursor.fetchall()
    assert {table for table, _ in columns} >= {"person", "encounter", "test_result", "referral"}
    assert not [(t, c) for t, c in columns if c in PII_COLUMNS]


def test_report_user_reads_views_but_not_tables(db, monkeypatch):
    monkeypatch.setenv("REPORT_DB_PASSWORD", "fictional-password-0123")
    call_command("create_report_user", "--username", "rsat_report_test")
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL ROLE rsat_report_test")
        cursor.execute("SELECT COUNT(*) FROM reporting.person")
        for table in ("client", "client_pii", "client_identifier", "audit_log"):
            with pytest.raises(DatabaseError), transaction.atomic():
                cursor.execute(f"SELECT 1 FROM {table} LIMIT 1")


def test_report_user_needs_a_strong_password(db, monkeypatch):
    from django.core.management.base import CommandError

    monkeypatch.setenv("REPORT_DB_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command("create_report_user")


# Daily dashboard (D87)


def test_dashboard_counts_today_for_current_site(login_as, site_a, counselor, hiv_config):
    person_tested(site_a, counselor, hiv_config, PEOPLE[0], "reactive", notify=False)
    sa = staff("fictional_sa", site_a, "SA")
    with as_reporter(sa):
        today = dashboard.today(site_a)
    assert dict(today.visits_by_status)["กำลังรับบริการ"] == 1
    assert today.unnotified == 1
    page = login_as(sa).get("/reports/today/").content.decode()
    assert "ภาพรวมวันนี้" in page
    assert login_as(counselor).get("/reports/today/").status_code == 403


def test_site_admin_sees_report_access_to_their_site(login_as, site_a, site_b, me_a):
    sa = staff("fictional_sa", site_a, "SA")
    staff("fictional_me", site_b, "ME")  # the same ME also reports on site B
    client = login_as(me_a)
    client.post("/site/select/", {"site": site_a.pk})
    client.get("/reports/cases/?group=hiv&category=positive")
    entries = AuditLog.objects.filter(action="view_case_list", user=me_a)
    assert set(entries.values_list("site_id", flat=True)) == {site_a.pk, site_b.pk}
    assert "fictional_me" in login_as(sa).get("/audit/?action=view_case_list").content.decode()
