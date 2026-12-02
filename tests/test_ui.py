"""UI helpers and page conventions. All data here is fictional."""
from datetime import date, datetime, timedelta
from unittest import mock

from django.template import Context, Template
from django.test import RequestFactory
from django.utils import timezone

from core.templatetags.ui import badge, long_wait, thdate, waited
from tests.lab_helpers import staff


def test_thai_dates_use_buddhist_era():
    assert thdate(date(2026, 12, 2)) == "02/12/2569"
    assert thdate(date(2026, 12, 2), "long") == "2 ธ.ค. 2569"
    moment = timezone.make_aware(datetime(2026, 1, 5, 7, 4, 9))
    assert thdate(moment, "datetime") == "05/01/2569 07:04"
    assert thdate(moment, "datetime_s") == "05/01/2569 07:04:09"
    assert thdate(None) == ""


def test_wait_times_are_short_thai():
    now = timezone.now()
    with mock.patch("django.utils.timezone.now", return_value=now):
        assert waited(now) == "ไม่ถึง 1 นาที"
        assert waited(now - timedelta(minutes=25)) == "25 นาที"
        assert waited(now - timedelta(minutes=125)) == "2 ชม. 5 นาที"
        assert waited(now - timedelta(hours=3)) == "3 ชม."
        assert waited(now - timedelta(days=2)) == "2 วัน"
        assert long_wait(now - timedelta(minutes=31), 30)
        assert not long_wait(now - timedelta(minutes=5), 30)


def test_status_badges_follow_tone_and_escape_labels():
    assert badge("done", "เสร็จ") == '<span class="badge badge-ok">เสร็จ</span>'
    assert 'badge-danger' in badge("missed", "ขาดนัด")
    assert 'badge-muted' in badge("forged", "<b>x</b>")
    assert "&lt;b&gt;" in badge("forged", "<b>x</b>")


def test_navlink_marks_current_page():
    request = RequestFactory().get("/queue/")
    request.resolver_match = mock.Mock(url_name="queue_board", args=(), kwargs={})
    html = Template("{% load ui %}{% navlink 'queue_board' 'กระดานคิว' %}{% navlink 'home' 'หน้าหลัก' %}").render(
        Context({"request": request})
    )
    assert '<a href="/queue/" aria-current="page">กระดานคิว</a>' in html
    assert '<a href="/">หน้าหลัก</a>' in html


def test_pages_stay_thai_for_an_english_browser(client):
    page = client.get("/login/", HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9").content.decode()
    assert 'lang="th"' in page and "เข้าสู่ระบบ" in page
    response = client.post("/login/", {"username": "", "password": ""}, HTTP_ACCEPT_LANGUAGE="en")
    assert "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง" in response.content.decode()


def test_layout_has_static_assets_menu_and_demo_banner(login_as, site_a, settings):
    settings.DEBUG = True
    user = staff("fictional_cns", site_a, "CNS")
    page = login_as(user).get("/queue/").content.decode()
    assert "/static/css/app.css" in page and "/static/js/app.js" in page
    assert 'aria-current="page">กระดานคิว</a>' in page
    assert "ระบบทดลอง ใช้ข้อมูลสมมติเท่านั้น" in page
    assert site_a.name in page


def test_irreversible_buttons_ask_first(login_as, site_a):
    from clients.services import ClientIdentity, register_client
    from core.context import actor_context, site_scope
    from visits.models import ServiceSession
    from visits.services import open_session, start_visit

    user = staff("fictional_cns", site_a, "CNS")
    with actor_context(user.pk), site_scope({site_a.pk}):
        client = register_client(ClientIdentity(first_name="กมล", last_name="รักดี", birth_date=date(2000, 3, 5)), site_a)
        start_visit(client.pk, open_session(site_a, ServiceSession.Kind.FIXED), "walk_in")
    page = login_as(user).get("/queue/").content.decode()
    assert 'value="left" class="btn-danger btn-sm"\n            data-confirm=' in page
    sessions = login_as(user).get("/sessions/").content.decode()
    assert "data-confirm=" in sessions
