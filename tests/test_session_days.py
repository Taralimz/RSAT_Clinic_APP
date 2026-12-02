"""D90: opening and closing the clinic each day, with staff on duty. Fictional data only."""
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core.context import actor_context, site_scope
from tests.lab_helpers import staff, to_step
from visits.models import ServiceSession, SessionStaff, Visit
from visits.services import (
    VisitError,
    add_duty,
    close_session,
    end_duty,
    open_session,
    open_sessions,
    session_summary,
    stale_sessions,
    start_visit,
)

PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5))
OTHER = ClientIdentity(first_name="สมชาย", last_name="ทดสอบ", birth_date=date(1990, 1, 1))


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
def yesterday_session(site_a, rec):
    """A round from yesterday that nobody closed."""
    with as_user(rec, site_a):
        return ServiceSession.objects.create(
            site=site_a, kind="fixed", service_date=timezone.localdate() - timedelta(days=1)
        )


# Opening with staff on duty


def test_opener_is_on_duty_by_default(site_a, rec):
    with as_user(rec, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED)
        assert [d.user for d in session.staff_on_duty.all()] == [rec]


def test_open_with_chosen_staff(site_a, rec, cns):
    with as_user(rec, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED, staff_ids=[rec.pk, cns.pk])
        assert {d.user_id for d in session.staff_on_duty.all()} == {rec.pk, cns.pk}


def test_only_active_staff_of_this_site_go_on_duty(site_a, site_b, rec):
    outsider = staff("fictional_rec_b", site_b, "REC")
    gone = staff("fictional_gone", site_a, "CNS")
    gone.is_active = False
    gone.save()
    with as_user(rec, site_a):
        for user in (outsider, gone):
            with pytest.raises(VisitError):
                open_session(site_a, ServiceSession.Kind.FIXED, staff_ids=[user.pk])
        assert not ServiceSession.objects.exists()


# Earlier days must be closed first


def test_stale_round_blocks_opening_and_new_visits(site_a, rec, yesterday_session):
    with as_user(rec, site_a):
        assert list(stale_sessions(site_a)) == [yesterday_session]
        assert yesterday_session not in open_sessions(site_a)
        with pytest.raises(VisitError, match="ยังไม่ได้ปิดรอบ"):
            open_session(site_a, ServiceSession.Kind.FIXED)
        client = register_client(PERSON, site_a)
        with pytest.raises(VisitError, match="ของวันก่อน"):
            start_visit(client.pk, yesterday_session, "walk_in")
        close_session(yesterday_session)
        assert open_session(site_a, ServiceSession.Kind.FIXED).service_date == timezone.localdate()


def test_stale_round_of_another_site_does_not_block(site_a, site_b, rec, yesterday_session):
    other = staff("fictional_rec_b", site_b, "REC")
    with as_user(other, site_b):
        assert open_session(site_b, ServiceSession.Kind.FIXED)


def test_several_rounds_a_day_are_fine(site_a, rec):
    with as_user(rec, site_a):
        open_session(site_a, ServiceSession.Kind.FIXED)
        open_session(site_a, ServiceSession.Kind.MOBILE, "ตลาดสมมติ")
        assert open_sessions(site_a).count() == 2


# Duty roster during the day


def test_join_and_leave_during_the_day(site_a, rec, cns):
    with as_user(rec, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED)
        add_duty(session.pk, cns.pk)
        with pytest.raises(VisitError):
            add_duty(session.pk, cns.pk)
        duty = end_duty(session.pk, cns.pk)
        assert duty.ended_at is not None
        with pytest.raises(VisitError):
            end_duty(session.pk, cns.pk)
        add_duty(session.pk, cns.pk)
        assert SessionStaff.objects.filter(session=session, user=cns).count() == 2


def test_closing_ends_every_duty(site_a, rec, cns):
    with as_user(rec, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED, staff_ids=[rec.pk, cns.pk])
        close_session(session)
        session.refresh_from_db()
        assert set(session.staff_on_duty.values_list("ended_at", flat=True)) == {session.closed_at}
        with pytest.raises(VisitError):
            add_duty(session.pk, cns.pk)


@pytest.mark.parametrize("role", ["LNK", "ME"])
def test_roster_needs_queue_permission(site_a, rec, cns, role):
    with as_user(rec, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED)
    user = staff(f"fictional_{role.lower()}", site_a, role)
    with as_user(user, site_a), pytest.raises(PermissionDenied):
        add_duty(session.pk, cns.pk)


# Closing summary


def test_summary_lists_cases_that_block_closing(site_a, cns):
    with as_user(cns, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED)
        waiting = start_visit(register_client(PERSON, site_a).pk, session, "walk_in")
        summary = session_summary(session)
        assert summary.blocking == [waiting]
        assert dict(summary.counts)["รอรับบริการ"] == 1
        with pytest.raises(VisitError):
            close_session(session)
        to_step(waiting, "pretest")
        assert session_summary(session).blocking == [Visit.objects.get(pk=waiting.pk)]


# Pages


def test_sessions_page_shows_stale_warning_and_hides_open_form(login_as, rec, yesterday_session):
    page = login_as(rec).get("/sessions/").content.decode()
    assert "ยังไม่ได้ปิดรอบของวันก่อน" in page
    assert f"/sessions/{yesterday_session.pk}/close/" in page
    assert 'value="open"' not in page
    assert "ยังไม่ได้ปิดรอบของวันก่อน" in login_as(rec).get("/queue/").content.decode()


def test_open_page_with_staff_and_roster_actions(login_as, site_a, rec, cns):
    client = login_as(rec)
    client.post("/sessions/", {"action": "open", "kind": "fixed", "staff": [rec.pk]})
    with site_scope({site_a.pk}):
        session = ServiceSession.objects.get()
    client.post("/sessions/", {"action": "add_duty", "session": session.pk, "user": cns.pk})
    page = client.get("/sessions/").content.decode()
    assert "fictional_cns" in page and "ออกจากรอบ" in page
    client.post("/sessions/", {"action": "end_duty", "session": session.pk, "user": cns.pk})
    with site_scope({site_a.pk}):
        assert SessionStaff.objects.get(user=cns).ended_at is not None
    assert client.post("/sessions/", {"action": "forged"}).status_code == 404
    assert client.post("/sessions/", {"action": "open", "kind": "fixed", "staff": ["x"]}).status_code == 404


def test_close_page_shows_summary_then_closes(login_as, site_a, rec):
    client = login_as(rec)
    client.post("/sessions/", {"action": "open", "kind": "fixed"})
    with site_scope({site_a.pk}):
        session = ServiceSession.objects.get()
    page = client.get(f"/sessions/{session.pk}/close/").content.decode()
    assert "เจ้าหน้าที่ประจำรอบ" in page and "fictional_rec" in page
    response = client.post(f"/sessions/{session.pk}/close/", follow=True)
    assert "ปิดรอบ" in response.content.decode()
    session.refresh_from_db()
    assert not session.is_open


def test_other_sites_round_is_not_found(login_as, site_a, site_b, rec):
    with as_user(rec, site_a):
        session = open_session(site_a, ServiceSession.Kind.FIXED)
    other = login_as(staff("fictional_rec_b", site_b, "REC"))
    assert other.get(f"/sessions/{session.pk}/close/").status_code == 404
    assert other.post("/sessions/", {"action": "add_duty", "session": session.pk, "user": rec.pk}).status_code == 404
