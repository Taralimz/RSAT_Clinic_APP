"""REST API v1 (F1, D91). All people, sites and data here are fictional."""
import json
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from django.test import Client as BrowserClient
from django.utils import timezone

from clients.services import ClientIdentity, register_client, set_identifier
from core.context import actor_context, site_scope
from core.models import AuditLog
from tests.lab_helpers import staff
from visits.models import ServiceSession, SessionStaff, Visit
from visits.services import open_session, start_visit

PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", nickname="ก้อน", birth_date=date(2000, 3, 5))
FORM = {
    "first_name": "สมชาย", "last_name": "ทดลองระบบ", "nickname": "ชาย",
    "birth_day": 1, "birth_month": 2, "birth_year_be": 2535,
    "sex_at_birth": "male", "gender_identity": "man", "nationality": "thai",
}


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def cns(site_a):
    return staff("fictional_cns", site_a, "CNS")


@pytest.fixture
def rec(site_a):
    return staff("fictional_rec", site_a, "REC")


@pytest.fixture
def client_a(site_a, cns):
    with as_user(cns, site_a):
        return register_client(PERSON, site_a)


@pytest.fixture
def api(login_as):
    """A signed-in, 2FA-verified browser session talking JSON."""

    class Api:
        def __init__(self, user):
            self.http = login_as(user)

        def get(self, path, **params):
            return self.http.get(f"/api/v1/{path}", params)

        def post(self, path, body=None):
            return self.http.post(f"/api/v1/{path}", json.dumps(body or {}), content_type="application/json")

    return Api


# Who may call the API


def test_signed_out_gets_401_json(db):
    response = BrowserClient().get("/api/v1/me/")
    assert response.status_code == 401
    assert response["Content-Type"].startswith("application/json")


def test_password_alone_is_not_enough(client, cns):
    client.force_login(cns)
    response = client.get("/api/v1/me/")
    assert response.status_code == 401
    assert response.json()["code"] == "two_factor_required"


def test_temporary_password_must_be_changed_first(client, cns):
    cns.must_change_password = True
    cns.save()
    client.force_login(cns)
    assert client.get("/api/v1/me/").json()["code"] == "password_change_required"


def test_post_without_csrf_token_is_refused(login_as, site_a, cns):
    browser = BrowserClient(enforce_csrf_checks=True)
    browser.cookies = login_as(cns).cookies
    body = json.dumps({"kind": "fixed"})
    refused = browser.post("/api/v1/sessions/", body, content_type="application/json")
    assert refused.status_code == 403
    token = browser.get("/api/v1/csrf/").json()["csrf_token"]
    accepted = browser.post("/api/v1/sessions/", body, content_type="application/json",
                            HTTP_X_CSRFTOKEN=token)
    assert accepted.status_code == 201


def test_schema_and_docs_need_verified_staff(api, cns):
    assert BrowserClient().get("/api/v1/schema/").status_code == 401
    assert api(cns).get("schema/").status_code == 200


# User and site


def test_me_shows_site_and_menu_for_the_role(api, site_a, cns):
    data = api(cns).get("me/").json()
    assert data["username"] == "fictional_cns"
    assert data["site"]["id"] == site_a.pk
    assert data["menu"]["queue"] and not data["menu"]["reports"]
    assert {"code": "testing", "name": data["menu"]["modules"][0]["name"]} in data["menu"]["modules"]


def test_select_site_only_among_own_sites(api, site_a, site_b, cns):
    staff("fictional_cns", site_b, "CNS")
    session = api(cns)
    assert session.get("clients/").status_code == 409
    assert session.post("me/site/", {"site": 999999}).status_code == 404
    assert session.post("me/site/", {"site": site_b.pk}).json()["site"]["id"] == site_b.pk
    assert session.get("clients/").status_code == 200


def test_options_by_group(api, cns):
    session = api(cns)
    assert any(o["code"] == "msm" for o in session.get("options/", group="kp").json())
    assert session.get("options/", group="forged").status_code == 404


# Clients


def test_client_list_is_limited_to_the_site_and_hides_nickname_from_lab(api, site_a, site_b, cns, client_a):
    other = staff("fictional_rec_b", site_b, "REC")
    with as_user(other, site_b):
        register_client(ClientIdentity(first_name="มานี", last_name="สมมติ", birth_date=date(1999, 1, 1)), site_b)
    rows = api(cns).get("clients/").json()["results"]
    assert [r["uic"] for r in rows] == [client_a.uic] and rows[0]["nickname"] == "ก้อน"
    lab = staff("fictional_lab", site_a, "LAB")
    assert api(lab).get("clients/").json()["results"][0]["nickname"] == ""


def test_client_search_by_hn(api, site_a, cns, client_a):
    with as_user(cns, site_a):
        set_identifier(client_a.pk, site_a, "hn", "HN-API-1")
    assert [r["id"] for r in api(cns).get("clients/", q="HN-API-1").json()["results"]] == [client_a.pk]


def test_registration_checks_duplicates_first(api, site_a, cns):
    session = api(cns)
    created = session.post("clients/", FORM)
    assert created.status_code == 201
    again = session.post("clients/", FORM)
    assert again.status_code == 409 and again.json()["matches"][0]["id"] == created.json()["id"]
    distinct = [m["id"] for m in again.json()["matches"]]
    second = session.post("clients/", {**FORM, "confirm_distinct": True, "distinct": distinct})
    assert second.status_code == 201
    invalid = session.post("clients/", {**FORM, "sex_at_birth": "forged"})
    assert invalid.status_code == 400 and "sex_at_birth" in invalid.json()["errors"]


def test_profile_has_no_identifying_data_and_respects_sites(api, site_b, cns, client_a):
    body = api(cns).get(f"clients/{client_a.pk}/")
    assert body.status_code == 200
    text = body.content.decode()
    assert "รักดี" not in text and "กมล" not in text
    data = body.json()
    assert data["client"]["uic"] == client_a.uic
    assert [s["module"]["code"] for s in data["sections"]] == ["testing"]
    other = staff("fictional_cns_b", site_b, "CNS")
    assert api(other).get(f"clients/{client_a.pk}/").status_code == 404


def test_reception_sees_no_testing_section(api, rec, client_a):
    assert api(rec).get(f"clients/{client_a.pk}/").json()["sections"] == []


# Visit and queue flow


def test_visit_and_queue_flow(api, site_a, cns, client_a):
    session = api(cns)
    opened = session.post("sessions/", {"kind": "fixed", "staff": [cns.pk]})
    assert opened.status_code == 201
    profile = session.get(f"clients/{client_a.pk}/").json()
    assert profile["start_visit"]["sessions"][0]["id"] == opened.json()["id"]
    started = session.post(f"clients/{client_a.pk}/visits/", {
        "session": opened.json()["id"], "source": "walk_in", "module": "testing",
    })
    assert started.status_code == 201
    board = session.get("queue/").json()
    pretest = next(c for c in board["columns"] if c["key"] == "testing:pretest")
    entry = pretest["entries"][0]
    assert entry["uic"] == client_a.uic and entry["next_step"] == "specimen"
    assert entry["link"]["url"].endswith("/pretest/")
    assert entry["step"] == "pretest" and entry["step_label"] == "Pre-test"
    assert [st["code"] for st in entry["steps"]] == ["pretest", "specimen", "waiting_result", "posttest"]
    today = session.get(f"clients/{client_a.pk}/").json()["services_today"]
    assert today[0]["module"]["code"] == "testing" and today[0]["step"] == "pretest"
    assert today[0]["link"]["url"].endswith("/pretest/")
    refused = session.post(f"service-records/{entry['record']}/step/", {"to": "specimen"})
    assert refused.status_code == 400 and "Pre-test" in refused.json()["detail"]
    left = session.post(f"visits/{entry['visit']}/move/", {"to": "left"})
    assert left.json()["status"] == "left"
    assert session.post(f"visits/{entry['visit']}/move/", {"to": "pretest"}).status_code == 404


def test_queue_actions_on_other_sites_are_not_found(api, site_a, site_b, cns, client_a):
    with as_user(cns, site_a):
        visit = start_visit(client_a.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
    other = api(staff("fictional_cns_b", site_b, "CNS"))
    assert other.post(f"visits/{visit.pk}/services/", {"module": "testing"}).status_code == 404
    assert other.post(f"visits/{visit.pk}/move/", {"to": "left"}).status_code == 404


def test_add_service_needs_module_permission(api, site_a, rec, cns, client_a):
    with as_user(rec, site_a):
        start_visit(client_a.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
    assert api(rec).post(f"clients/{client_a.pk}/services/", {"module": "testing"}).status_code == 403
    assert api(cns).post(f"clients/{client_a.pk}/services/", {"module": "testing"}).status_code == 201


# Sessions


def test_sessions_roster_summary_and_close(api, site_a, cns, rec, client_a):
    session = api(cns)
    opened = session.post("sessions/", {"kind": "fixed"}).json()
    assert session.post(f"sessions/{opened['id']}/duty/", {"user": rec.pk, "action": "add"}).status_code == 200
    listing = session.get("sessions/").json()
    assert {s["username"] for s in listing["sessions"][0]["staff"]} == {"fictional_cns", "fictional_rec"}
    session.post(f"clients/{client_a.pk}/visits/", {"session": opened["id"], "source": "walk_in"})
    summary = session.get(f"sessions/{opened['id']}/summary/").json()
    assert summary["blocking"][0]["uic"] == client_a.uic
    refused = session.post(f"sessions/{opened['id']}/close/")
    assert refused.status_code == 400
    with site_scope({site_a.pk}):
        visit = Visit.objects.get()
    session.post(f"visits/{visit.pk}/move/", {"to": "left"})
    assert session.post(f"sessions/{opened['id']}/close/").status_code == 200
    with site_scope({site_a.pk}):
        assert not SessionStaff.objects.filter(ended_at__isnull=True).exists()


def test_stale_session_blocks_opening(api, site_a, cns):
    with as_user(cns, site_a):
        ServiceSession.objects.create(site=site_a, kind="fixed",
                                      service_date=timezone.localdate() - timedelta(days=1))
    session = api(cns)
    assert session.get("sessions/").json()["stale_sessions"]
    refused = session.post("sessions/", {"kind": "fixed"})
    assert refused.status_code == 400 and "ยังไม่ได้ปิดรอบ" in refused.json()["detail"]


def test_session_endpoints_hide_other_sites(api, site_a, site_b, cns):
    with as_user(cns, site_a):
        opened = open_session(site_a, ServiceSession.Kind.FIXED)
    other = api(staff("fictional_cns_b", site_b, "CNS"))
    assert other.get(f"sessions/{opened.pk}/summary/").status_code == 404
    assert other.post(f"sessions/{opened.pk}/close/").status_code == 404


def test_api_writes_go_through_audit(api, site_a, cns):
    api(cns).post("sessions/", {"kind": "fixed"})
    assert AuditLog.objects.filter(model_label="visits.ServiceSession", action="create", user=cns).exists()
