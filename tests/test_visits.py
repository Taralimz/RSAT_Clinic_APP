"""All people and places here are fictional."""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from clients.models import Client
from clients.services import ClientIdentity, link_existing_client, register_client
from core.context import actor_context, site_scope
from lab.models import TestType
from visits.models import ServiceSession, Visit, VisitEvent
from tests.lab_helpers import choice_test, collect, confirm_all_orders, notify_all
from modules.testing.pretest import save_pretest
from visits.services import (
    VisitError,
    close_session,
    move_visit,
    open_session,
    queue,
    start_visit,
)

S = Visit.Status
PERSON = ClientIdentity(
    first_name="กมล", last_name="รักดี", nickname="ก้อน", birth_date=date(2000, 3, 5)
)


@pytest.fixture
def reception(member, site_a):
    """A Counselor, so one person can run the queue and record Pre-test."""
    return member("fictional_cns", site_a, "CNS")


@pytest.fixture(autouse=True)
def catalog(db):
    return choice_test()


@pytest.fixture
def at_a(reception, site_a):
    with actor_context(reception.pk), site_scope({site_a.pk}):
        yield


@pytest.fixture
def client_a(at_a, site_a):
    return register_client(PERSON, site_a)


@pytest.fixture
def session_a(at_a, site_a):
    return open_session(site_a, ServiceSession.Kind.FIXED)


@pytest.fixture
def visit_a(client_a, session_a):
    return start_visit(client_a.pk, session_a, "walk_in")


def walk(visit, *statuses):
    for status in statuses:
        if status == S.SPECIMEN:
            save_pretest(
                visit.pk,
                last_risk_date=None,
                kp="msm",
                test_type_ids=[TestType.objects.get().pk],
            )
        if status == S.WAITING_RESULT:
            collect(visit)
        if status == S.POSTTEST:
            confirm_all_orders(visit)
        if status == S.DONE:
            notify_all(visit)
        visit = move_visit(visit.pk, status)
    return visit


def test_mobile_session_needs_a_location(at_a, site_a):
    with pytest.raises(VisitError):
        open_session(site_a, ServiceSession.Kind.MOBILE)
    session = open_session(
        site_a, ServiceSession.Kind.MOBILE, "ตลาดสมมติ", Decimal("13.75"), Decimal("100.5")
    )
    assert session.location_name == "ตลาดสมมติ"


@pytest.mark.parametrize(
    "latitude, longitude",
    [(Decimal("13.7"), None), (Decimal("91"), Decimal("100")), (Decimal("13"), Decimal("181"))],
)
def test_invalid_coordinates_are_rejected(at_a, site_a, latitude, longitude):
    with pytest.raises(VisitError):
        open_session(site_a, ServiceSession.Kind.MOBILE, "ตลาดสมมติ", latitude, longitude)


@pytest.mark.parametrize("role", ["LNK", "ME", "RES", "FA", "SU"])
def test_non_clinic_roles_cannot_run_the_queue(role, member, site_a):
    user = member("fictional_user", site_a, role)
    with actor_context(user.pk), site_scope({site_a.pk}), pytest.raises(PermissionDenied):
        open_session(site_a, ServiceSession.Kind.FIXED)


def test_start_visit_records_first_event_with_actor(reception, visit_a):
    event = VisitEvent.objects.get(visit=visit_a)
    assert visit_a.status == S.REGISTRATION
    assert event.status == S.REGISTRATION
    assert event.created_by == reception


def test_event_time_comes_from_the_server_clock(client_a, session_a):
    fixed = timezone.now() - timedelta(hours=1)
    with mock.patch("django.utils.timezone.now", return_value=fixed):
        visit = start_visit(client_a.pk, session_a, "walk_in")
    assert VisitEvent.objects.get(visit=visit).at == fixed


def test_unknown_source_is_rejected(client_a, session_a):
    with pytest.raises(VisitError):
        start_visit(client_a.pk, session_a, "forged_source")


def test_closed_session_cannot_take_visits(client_a, session_a):
    close_session(session_a)
    session_a.refresh_from_db()
    with pytest.raises(VisitError):
        start_visit(client_a.pk, session_a, "walk_in")


def test_client_cannot_have_two_unfinished_visits(client_a, session_a, visit_a):
    with pytest.raises(VisitError):
        start_visit(client_a.pk, session_a, "walk_in")


def test_new_visit_allowed_after_previous_finished(client_a, session_a, visit_a):
    move_visit(visit_a.pk, S.LEFT)
    assert start_visit(client_a.pk, session_a, "walk_in").status == S.REGISTRATION


def test_cannot_start_visit_for_client_of_another_site(member, site_b, client_a):
    user = member("fictional_rec_b", site_b, "REC")
    with actor_context(user.pk), site_scope({site_b.pk}):
        session = open_session(site_b, ServiceSession.Kind.FIXED)
        with pytest.raises(Client.DoesNotExist):
            start_visit(client_a.pk, session, "walk_in")


def test_linked_client_can_start_visit_at_other_site(member, site_b, client_a):
    user = member("fictional_rec_b", site_b, "REC")
    with actor_context(user.pk), site_scope({site_b.pk}):
        link_existing_client(PERSON, client_a.pk, site_b)
        session = open_session(site_b, ServiceSession.Kind.FIXED)
        visit = start_visit(client_a.pk, session, "walk_in")
    assert visit.site_id == site_b.pk


def test_visit_moves_forward_one_step_at_a_time(visit_a):
    visit = walk(visit_a, S.PRETEST, S.SPECIMEN, S.WAITING_RESULT, S.POSTTEST, S.DONE)
    assert visit.status == S.DONE
    statuses = list(VisitEvent.objects.filter(visit=visit).values_list("status", flat=True))
    assert statuses == list(Visit.FLOW)


@pytest.mark.parametrize("target", [S.SPECIMEN, S.DONE, S.REGISTRATION])
def test_visit_cannot_skip_or_go_back(visit_a, target):
    with pytest.raises(VisitError):
        move_visit(visit_a.pk, target)


def test_visit_cannot_go_back_after_moving(visit_a):
    walk(visit_a, S.PRETEST)
    with pytest.raises(VisitError):
        move_visit(visit_a.pk, S.REGISTRATION)


def test_visit_can_be_marked_left_from_any_open_step(visit_a):
    visit = walk(visit_a, S.PRETEST, S.LEFT)
    assert visit.status == S.LEFT


def test_finished_visit_cannot_move(visit_a):
    move_visit(visit_a.pk, S.LEFT)
    with pytest.raises(VisitError):
        move_visit(visit_a.pk, S.PRETEST)


def test_other_site_cannot_move_visit(member, site_b, visit_a):
    user = member("fictional_rec_b", site_b, "REC")
    with actor_context(user.pk), site_scope({site_b.pk}), pytest.raises(Visit.DoesNotExist):
        move_visit(visit_a.pk, S.PRETEST)


def test_session_cannot_close_with_visits_before_waiting_result(session_a, visit_a):
    with pytest.raises(VisitError):
        close_session(session_a)


def test_session_closes_with_pending_results_which_stay_on_the_board(
    site_a, session_a, visit_a
):
    walk(visit_a, S.PRETEST, S.SPECIMEN, S.WAITING_RESULT)
    close_session(session_a)
    session_a.refresh_from_db()
    assert not session_a.is_open
    waiting = queue(site_a)[S.WAITING_RESULT]
    assert [entry.visit.pk for entry in waiting] == [visit_a.pk]


def test_session_closes_once(session_a):
    close_session(session_a)
    with pytest.raises(VisitError):
        close_session(session_a)


def test_queue_shows_wait_since_entering_current_step(site_a, visit_a):
    move_visit(visit_a.pk, S.PRETEST)
    entry = queue(site_a)[S.PRETEST][0]
    latest = VisitEvent.objects.filter(visit=visit_a).last()
    assert entry.entered_at == latest.at
    assert entry.next_status == S.SPECIMEN
    assert entry.nickname == "ก้อน"


def test_queue_hides_finished_visits(site_a, visit_a):
    move_visit(visit_a.pk, S.LEFT)
    assert all(not entries for entries in queue(site_a).values())


def test_lab_queue_shows_uic_without_nickname(member, site_a, visit_a):
    lab = member("fictional_lab", site_a, "LAB")
    with actor_context(lab.pk), site_scope({site_a.pk}):
        entry = queue(site_a)[S.REGISTRATION][0]
    assert entry.nickname == ""
    assert entry.visit.client.uic == "กร050343"


def test_other_site_queue_is_separate(member, site_b, visit_a):
    user = member("fictional_rec_b", site_b, "REC")
    with actor_context(user.pk), site_scope({site_b.pk}):
        assert all(not entries for entries in queue(site_b).values())


def test_moves_are_audited(reception, visit_a):
    from core.models import AuditLog

    move_visit(visit_a.pk, S.PRETEST)
    entry = AuditLog.objects.filter(model_label="visits.Visit", action="update").last()
    assert entry.user == reception
    assert entry.changes["status"] == {"before": S.REGISTRATION, "after": S.PRETEST}


# Pages


def test_queue_page_and_move_button(login_as, reception, visit_a):
    client = login_as(reception)
    page = client.get("/queue/")
    assert "กร050343".encode() in page.content
    assert b'http-equiv="refresh"' in page.content
    client.post(f"/visits/{visit_a.pk}/move/", {"to": S.PRETEST})
    visit_a.refresh_from_db()
    assert visit_a.status == S.PRETEST


def test_move_by_get_is_rejected(login_as, reception, visit_a):
    assert login_as(reception).get(f"/visits/{visit_a.pk}/move/").status_code == 405


def test_invalid_move_shows_message_and_changes_nothing(login_as, reception, visit_a):
    client = login_as(reception)
    response = client.post(f"/visits/{visit_a.pk}/move/", {"to": S.DONE}, follow=True)
    assert "ทีละขั้น" in response.content.decode()
    visit_a.refresh_from_db()
    assert visit_a.status == S.REGISTRATION


def test_unknown_status_is_not_found(login_as, reception, visit_a):
    response = login_as(reception).post(f"/visits/{visit_a.pk}/move/", {"to": "forged"})
    assert response.status_code == 404


def test_start_visit_from_client_page(login_as, reception, client_a, session_a):
    client = login_as(reception)
    detail = client.get(f"/clients/{client_a.pk}/").content.decode()
    assert "เริ่ม Visit" in detail
    client.post(
        f"/clients/{client_a.pk}/visit/",
        {"session": session_a.pk, "source": "online", "source_detail": "แพลตฟอร์มสมมติ"},
    )
    visit = Visit.objects.get(client=client_a)
    assert visit.source == "online"
    assert visit.source_detail == "แพลตฟอร์มสมมติ"


def test_cannot_start_visit_in_other_sites_session(
    member, login_as, reception, site_b, client_a
):
    other = member("fictional_rec_b", site_b, "REC")
    with actor_context(other.pk), site_scope({site_b.pk}):
        other_session = open_session(site_b, ServiceSession.Kind.FIXED)
    client = login_as(reception)
    client.post(
        f"/clients/{client_a.pk}/visit/", {"session": other_session.pk, "source": "walk_in"}
    )
    assert not Visit._base_manager.exists()


def test_session_page_opens_and_closes_rounds(login_as, reception, site_a):
    client = login_as(reception)
    client.post("/sessions/", {"kind": "fixed"})
    with site_scope({site_a.pk}):
        session = ServiceSession.objects.get()
    client.post(f"/sessions/{session.pk}/close/")
    session.refresh_from_db()
    assert not session.is_open


def test_session_page_forbidden_without_queue_role(member, login_as, site_a):
    client = login_as(member("fictional_me", site_a, "ME"))
    assert client.get("/sessions/").status_code == 403
    assert client.get("/queue/").status_code == 403
