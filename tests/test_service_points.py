"""D94: several service points of one site open on the same day, each with its own
queue, staff and summary. Fictional data only."""
import json
from contextlib import contextmanager
from datetime import date

import pytest
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core.context import actor_context, site_scope
from tests.lab_helpers import staff
from visits.models import ServiceSession, Visit
from visits.services import (
    ALL_POINTS,
    VisitError,
    add_duty,
    end_duty,
    open_session,
    queue,
    resolve_point,
    service_points,
    session_summary,
    start_visit,
)

FIRST = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))
SECOND = ClientIdentity(first_name="สมชาย", last_name="ทดสอบ", birth_date=date(1990, 1, 1))
THIRD = ClientIdentity(first_name="วันดี", last_name="สมมติ", birth_date=date(1995, 7, 9))


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def rec(site_a):
    return staff("fictional_rec", site_a, "REC")


@pytest.fixture
def cns(site_a):
    return staff("fictional_cns", site_a, "CNS")


@pytest.fixture
def day(site_a, rec, cns):
    """A clinic and a mobile point open at once, one client at each."""
    with as_user(rec, site_a):
        clinic = open_session(site_a, ServiceSession.Kind.FIXED, staff_ids=[rec.pk])
        mobile = open_session(site_a, ServiceSession.Kind.MOBILE, "ตลาดสมมติ", staff_ids=[cns.pk])
        at_clinic = start_visit(register_client(FIRST, site_a).pk, clinic, "walk_in")
        at_mobile = start_visit(register_client(SECOND, site_a).pk, mobile, "walk_in")
    return clinic, mobile, at_clinic, at_mobile


def visit_ids(columns):
    return {entry.visit.pk for column in columns for entry in column.entries}


# Opening several points


def test_points_of_the_same_kind_need_different_names(site_a, rec):
    with as_user(rec, site_a):
        open_session(site_a, ServiceSession.Kind.FIXED)
        open_session(site_a, ServiceSession.Kind.FIXED, "ห้องตรวจ 2")
        open_session(site_a, ServiceSession.Kind.MOBILE, "ตลาดสมมติ")
        open_session(site_a, ServiceSession.Kind.MOBILE, "มหาวิทยาลัยสมมติ")
        with pytest.raises(VisitError, match="ชื่อนี้เปิดอยู่แล้ว"):
            open_session(site_a, ServiceSession.Kind.FIXED)
        with pytest.raises(VisitError, match="ชื่อนี้เปิดอยู่แล้ว"):
            open_session(site_a, ServiceSession.Kind.MOBILE, "  ตลาดสมมติ ")


def test_a_closed_point_name_can_open_again(site_a, rec):
    with as_user(rec, site_a):
        first = open_session(site_a, ServiceSession.Kind.FIXED)
        first.closed_at = timezone.now()
        first.save()
        assert open_session(site_a, ServiceSession.Kind.FIXED)


def test_point_name_has_no_date(day):
    clinic, mobile, *_ = day
    assert clinic.point_name == "ประจำที่"
    assert mobile.point_name == "Mobile ตลาดสมมติ"


# Each point has its own queue


def test_each_point_sees_only_its_own_queue(site_a, rec, day):
    clinic, mobile, at_clinic, at_mobile = day
    with as_user(rec, site_a):
        assert visit_ids(queue(site_a, clinic)) == {at_clinic.pk}
        assert visit_ids(queue(site_a, mobile)) == {at_mobile.pk}
        assert visit_ids(queue(site_a)) == {at_clinic.pk, at_mobile.pk}


def test_cases_left_from_closed_rounds_go_to_the_clinic(site_a, rec, day):
    clinic, mobile, *_ = day
    with as_user(rec, site_a):
        earlier = ServiceSession.objects.create(
            site=site_a, kind="mobile", location_name="รอบเช้า", closed_at=timezone.now()
        )
        waiting = Visit.objects.create(
            site=site_a, client=register_client(THIRD, site_a), session=earlier,
            status=Visit.Status.IN_SERVICE, source="walk_in",
        )
        assert waiting.pk in visit_ids(queue(site_a, clinic))
        assert waiting.pk not in visit_ids(queue(site_a, mobile))
        assert waiting.pk in visit_ids(queue(site_a))


def test_a_point_of_another_site_is_refused(site_a, site_b, rec, day):
    other = staff("fictional_rec_b", site_b, "REC")
    with as_user(other, site_b):
        foreign = open_session(site_b, ServiceSession.Kind.FIXED)
    with as_user(rec, site_a):
        with pytest.raises(VisitError):
            queue(site_a, foreign)


def test_summary_counts_only_the_point(site_a, rec, day):
    clinic, mobile, *_ = day
    with as_user(rec, site_a):
        assert sum(n for _, n in session_summary(mobile).counts) == 1
        assert sum(n for _, n in session_summary(clinic).counts) == 1


# Which point a user works at


def test_point_follows_choice_then_duty_then_all(site_a, rec, cns, day):
    clinic, mobile, *_ = day
    with as_user(rec, site_a):
        assert resolve_point(site_a, rec.pk) == clinic
        assert resolve_point(site_a, cns.pk) == mobile
        assert resolve_point(site_a, rec.pk, str(mobile.pk)) == mobile
        assert resolve_point(site_a, rec.pk, ALL_POINTS) is None
        assert resolve_point(site_a, rec.pk, "abc") == clinic
        end_duty(clinic.pk, rec.pk)
        assert resolve_point(site_a, rec.pk) is None
        add_duty(mobile.pk, rec.pk)
        assert resolve_point(site_a, rec.pk) == mobile


def test_a_closed_choice_falls_back(site_a, rec, day):
    clinic, mobile, *_ = day
    with as_user(rec, site_a):
        mobile.closed_at = timezone.now()
        mobile.save()
        assert resolve_point(site_a, rec.pk, str(mobile.pk)) == clinic


def test_points_list_counts_queue_staff_and_mine(site_a, rec, day):
    clinic, mobile, *_ = day
    with as_user(rec, site_a):
        points = {p.session: p for p in service_points(site_a, rec.pk)}
    assert points[clinic].unfinished == 1 and points[clinic].on_duty == 1 and points[clinic].mine
    assert points[mobile].unfinished == 1 and not points[mobile].mine


# API and pages


@pytest.fixture
def api(login_as):
    class Api:
        def __init__(self, user):
            self.http = login_as(user)

        def get(self, path, **params):
            return self.http.get(f"/api/v1/{path}", params)

        def post(self, path, body=None):
            return self.http.post(f"/api/v1/{path}", json.dumps(body or {}), content_type="application/json")

    return Api


def board_visits(board):
    return {e["visit"] for c in board["columns"] for e in c["entries"]}


def test_api_queue_defaults_to_the_duty_point(api, cns, day):
    clinic, mobile, at_clinic, at_mobile = day
    board = api(cns).get("queue/").json()
    assert board["point"] == mobile.pk and board_visits(board) == {at_mobile.pk}
    labels = {p["id"]: (p["label"], p["unfinished"], p["mine"]) for p in board["points"]}
    assert labels == {clinic.pk: ("ประจำที่", 1, False), mobile.pk: ("Mobile ตลาดสมมติ", 1, True)}


def test_api_choice_is_remembered(api, cns, day):
    clinic, mobile, at_clinic, at_mobile = day
    session = api(cns)
    assert session.post("queue/point/", {"point": clinic.pk}).json() == {"point": clinic.pk}
    assert board_visits(session.get("queue/").json()) == {at_clinic.pk}
    assert session.post("queue/point/", {"point": "all"}).json() == {"point": None}
    assert board_visits(session.get("queue/").json()) == {at_clinic.pk, at_mobile.pk}
    assert board_visits(session.get("queue/", point=mobile.pk).json()) == {at_mobile.pk}


def test_api_refuses_points_not_open_here(api, site_b, cns, day):
    other = staff("fictional_rec_b", site_b, "REC")
    with as_user(other, site_b):
        foreign = open_session(site_b, ServiceSession.Kind.FIXED)
    session = api(cns)
    for value in (foreign.pk, "x", None):
        refused = session.post("queue/point/", {"point": value})
        assert refused.status_code == 400 and "จุดบริการ" in refused.json()["detail"]


def test_api_profile_starts_visits_at_my_point(api, site_a, cns, day):
    clinic, mobile, *_ = day
    with as_user(cns, site_a):
        newcomer = register_client(THIRD, site_a)
    start = api(cns).get(f"clients/{newcomer.pk}/").json()["start_visit"]
    assert start["default_session"] == mobile.pk
    assert {s["label"] for s in start["sessions"]} == {"ประจำที่", "Mobile ตลาดสมมติ"}


def test_queue_page_switches_point(login_as, cns, day):
    clinic, mobile, at_clinic, at_mobile = day
    browser = login_as(cns)
    page = browser.get("/queue/")
    assert at_mobile.client.uic in page.content.decode()
    assert at_clinic.client.uic not in page.content.decode()
    assert browser.get(f"/queue/?point={clinic.pk}").status_code == 302
    page = browser.get("/queue/").content.decode()
    assert at_clinic.client.uic in page and at_mobile.client.uic not in page
    browser.get("/queue/?point=all")
    page = browser.get("/queue/").content.decode()
    assert at_clinic.client.uic in page and at_mobile.client.uic in page


def test_api_sessions_show_each_point_queue(api, cns, day):
    clinic, mobile, *_ = day
    rows = {r["id"]: (r["label"], r["unfinished"]) for r in api(cns).get("sessions/").json()["sessions"]}
    assert rows == {clinic.pk: ("ประจำที่", 1), mobile.pk: ("Mobile ตลาดสมมติ", 1)}
