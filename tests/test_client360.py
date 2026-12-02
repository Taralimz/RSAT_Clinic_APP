"""R3 Client 360 and service-centric entry. All people, sites and data are fictional."""
from contextlib import contextmanager
from datetime import date, timedelta
from unittest import mock

import pytest
from django.utils import timezone

from client360.services import build_profile
from clients.models import ClientAssignment
from clients.services import ClientIdentity, link_existing_client, register_client
from core import modules
from core.context import actor_context, site_scope
from core.models import ServiceModule, SiteServiceModule
from core.modules import ModuleSpec, Panel, viewable_modules
from core.permissions import Perm
from followup.models import Appointment, AppointmentType, Referral
from modules.testing.notification import record_notification
from tests.lab_helpers import choice_test, staff, to_step
from tests.test_followup import (  # noqa: F401  (pytest fixtures)
    admin,
    configured,
    counselor,
    ruled_test,
    visit_with_result,
)
from visits.encounter import add_service
from visits.models import ServiceRecord, ServiceSession, Visit
from visits.services import open_session, start_visit

PERSON = ClientIdentity(first_name="กมล", last_name="รักดี", nickname="ก้อน", birth_date=date(2000, 3, 5))
FAKE = "fictional_sensitive"


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def reception(site_a):
    return staff("fictional_rec", site_a, "REC")


@pytest.fixture
def client_a(site_a, reception):
    with as_user(reception, site_a):
        return register_client(PERSON, site_a)


@pytest.fixture
def session_a(site_a, reception):
    with as_user(reception, site_a):
        return open_session(site_a, ServiceSession.Kind.FIXED)


@pytest.fixture
def visit_a(client_a, session_a, reception, site_a):
    with as_user(reception, site_a):
        return start_visit(client_a.pk, session_a, "walk_in")


def profile_for(user, client, site):
    with as_user(user, site):
        return build_profile(client.pk, site)


@pytest.fixture
def fake_module(site_a):
    """A fictional module run by Linkage staff, to test assigned and sensitive access."""
    calls = []
    row = ServiceModule.objects.create(
        code=FAKE, name="บริการอ่อนไหวสมมติ", kind="episodic", sensitivity="clinical"
    )

    def panel(client, site_id):
        calls.append(client.pk)
        return Panel(lines=(("สมมติ", "ค่า"),))

    modules.register(ModuleSpec(FAKE, Perm.LINKAGE_MANAGE, panel=panel))
    with site_scope({site_a.pk}):
        SiteServiceModule.objects.create(site=site_a, module=row)
    yield row, calls
    modules.unregister(FAKE)


# Site scope (D76)


def test_profile_shows_only_the_current_site(site_a, site_b, client_a, visit_a, reception):
    other = staff("fictional_rec_b", site_b, "REC")
    with as_user(other, site_b):
        link_existing_client(PERSON, client_a.pk, site_b)
    assert len(profile_for(reception, client_a, site_a).timeline) == 1
    profile = profile_for(other, client_a, site_b)
    assert profile.timeline == []
    assert profile.unfinished is None


def test_profile_page_is_404_for_clients_of_other_sites(login_as, site_b, client_a):
    other = staff("fictional_rec_b", site_b, "REC")
    assert login_as(other).get(f"/clients/{client_a.pk}/").status_code == 404


def test_profile_page_keeps_pii_hidden(login_as, reception, client_a, visit_a):
    page = login_as(reception).get(f"/clients/{client_a.pk}/").content.decode()
    assert client_a.uic in page
    assert "ก้อน" in page
    assert "รักดี" not in page
    assert "การเปิดดูจะถูกบันทึกทุกครั้ง" in page


# Module sections only for allowed viewers (D77)


def test_testing_section_only_for_staff_with_module_permission(
    site_a, client_a, visit_a, reception, counselor
):
    with as_user(reception, site_a):
        to_step(visit_a, "pretest")
    rec_view = profile_for(reception, client_a, site_a)
    assert rec_view.sections == []
    assert rec_view.timeline[0].detail == ""
    cns_view = profile_for(counselor, client_a, site_a)
    assert [section.module.code for section in cns_view.sections] == ["testing"]
    assert "Pre-test" in cns_view.timeline[0].detail
    assert ("ขั้นปัจจุบัน", "Pre-test") in cns_view.sections[0].panel.lines


def test_module_hook_is_never_called_for_viewers_without_access(
    site_a, client_a, reception, counselor, fake_module
):
    _, calls = fake_module
    profile_for(reception, client_a, site_a)
    assert calls == []
    profile = profile_for(counselor, client_a, site_a)
    assert calls == [client_a.pk]
    assert FAKE in [section.module.code for section in profile.sections]


def test_assigned_staff_see_module_only_for_assigned_clients(site_a, client_a, fake_module):
    row, _ = fake_module
    linkage_worker = staff("fictional_lnk", site_a, "LNK")
    with as_user(linkage_worker, site_a):
        assert viewable_modules(site_a.pk, client_a.pk) == []
        ClientAssignment.objects.create(client=client_a, user=linkage_worker, site=site_a)
        assert viewable_modules(site_a.pk, client_a.pk) == [row]
        row.sensitivity = ServiceModule.Sensitivity.HIGH
        row.save()
        assert viewable_modules(site_a.pk, client_a.pk) == []


def test_module_turned_off_at_site_disappears_from_profile(site_a, client_a, counselor):
    with site_scope({site_a.pk}):
        SiteServiceModule.objects.filter(module__code="testing").delete()
    assert profile_for(counselor, client_a, site_a).sections == []


# Alerts


def test_unnotified_result_raises_alert_until_recorded(site_a, counselor, configured):
    visit, result_set = visit_with_result(site_a, counselor, configured, "nonreactive")
    profile = profile_for(counselor, visit.client, site_a)
    assert [alert.url for alert in profile.alerts] == [f"/visits/{visit.pk}/posttest/"]
    with as_user(counselor, site_a):
        record_notification(result_set.pk, True)
    profile = profile_for(counselor, visit.client, site_a)
    assert profile.alerts == []
    assert any(item.title.startswith("แจ้งผลแล้ว") for item in profile.timeline)


def test_missed_appointment_alert_for_appointment_staff(site_a, client_a, reception, counselor):
    with as_user(reception, site_a):
        Appointment.objects.create(
            site=site_a,
            client=client_a,
            appointment_type=AppointmentType.objects.get(code="retest_3m"),
            due_date=timezone.localdate() - timedelta(days=1),
        )
    profile = profile_for(reception, client_a, site_a)
    assert len(profile.appointments) == 1
    assert profile.alerts[0].text.startswith("ขาดนัด")


def test_referrals_only_for_linkage_staff_and_overdue_alert(site_a, counselor, configured):
    visit, result_set = visit_with_result(site_a, counselor, configured, "reactive")
    with as_user(counselor, site_a):
        record_notification(result_set.pk, True)
        referral = Referral.objects.get()
    reception = staff("fictional_rec", site_a, "REC")
    assert profile_for(reception, visit.client, site_a).referrals is None
    real_localdate = timezone.localdate
    later = real_localdate() + timedelta(days=30)

    def localdate(value=None, *args):
        # Only "today" moves 30 days ahead; converting stored times stays real.
        return later if value is None else real_localdate(value, *args)

    with mock.patch("django.utils.timezone.localdate", side_effect=localdate):
        profile = profile_for(counselor, visit.client, site_a)
    assert profile.referrals == [referral]
    assert any(alert.url == f"/referrals/{referral.pk}/" for alert in profile.alerts)


# Add Service and New Encounter (D78)


def test_add_service_from_profile(login_as, site_a, client_a, visit_a, counselor):
    page = login_as(counselor).get(f"/clients/{client_a.pk}/").content.decode()
    assert "เพิ่มบริการ ตรวจ" in page
    login_as(counselor).post(f"/clients/{client_a.pk}/services/", {"module": "testing"})
    with site_scope({site_a.pk}):
        record = ServiceRecord.objects.get(encounter=visit_a)
        visit_a.refresh_from_db()
    assert record.step == "pretest"
    assert visit_a.status == Visit.Status.IN_SERVICE
    page = login_as(counselor).get(f"/clients/{client_a.pk}/").content.decode()
    assert "เพิ่มบริการ ตรวจ" not in page


def test_add_service_needs_module_permission(login_as, site_a, client_a, visit_a, reception):
    page = login_as(reception).get(f"/clients/{client_a.pk}/").content.decode()
    assert "เพิ่มบริการ" not in page
    response = login_as(reception).post(
        f"/clients/{client_a.pk}/services/", {"module": "testing"}, follow=True
    )
    assert "ไม่มีสิทธิ์" in response.content.decode()
    with site_scope({site_a.pk}):
        assert not ServiceRecord.objects.exists()


def test_add_service_needs_an_open_encounter(login_as, site_a, client_a, counselor):
    response = login_as(counselor).post(
        f"/clients/{client_a.pk}/services/", {"module": "testing"}, follow=True
    )
    assert "เริ่ม Visit ก่อน" in response.content.decode()


def test_add_service_rejects_other_sites_clients(login_as, site_b, client_a, visit_a):
    other = staff("fictional_cns_b", site_b, "CNS")
    response = login_as(other).post(f"/clients/{client_a.pk}/services/", {"module": "testing"})
    assert response.status_code == 404


def test_new_encounter_can_start_first_service(login_as, site_a, client_a, session_a, reception):
    login_as(reception).post(
        f"/clients/{client_a.pk}/visit/",
        {"session": session_a.pk, "source": "walk_in", "module": "testing"},
    )
    with site_scope({site_a.pk}):
        visit = Visit.objects.get(client=client_a)
        assert visit.status == Visit.Status.IN_SERVICE
        assert visit.service_records.get().step == "pretest"


# Service-centric entry (D79)


def test_module_work_list_and_menu(login_as, site_a, client_a, visit_a, reception, counselor):
    choice_test()
    with as_user(reception, site_a):
        to_step(visit_a, "pretest")
    page = login_as(counselor).get("/services/testing/").content.decode()
    assert client_a.uic in page
    assert "Pre-test" in page
    assert 'href="/services/testing/"' in page
    rec_client = login_as(reception)
    assert 'href="/services/testing/"' not in rec_client.get("/queue/").content.decode()
    assert rec_client.get("/services/testing/").status_code == 404


def test_module_work_list_hidden_when_site_turns_module_off(login_as, site_a, counselor):
    with site_scope({site_a.pk}):
        SiteServiceModule.objects.filter(module__code="testing").delete()
    assert login_as(counselor).get("/services/testing/").status_code == 404
    assert login_as(counselor).get("/services/forged/").status_code == 404


def test_assigned_staff_work_list_shows_only_assigned_clients(
    login_as, site_a, client_a, visit_a, counselor, fake_module
):
    with as_user(counselor, site_a):
        add_service(visit_a.pk, FAKE)
    worker = login_as(staff("fictional_lnk", site_a, "LNK"))
    assert client_a.uic not in worker.get(f"/services/{FAKE}/").content.decode()
    with site_scope({site_a.pk}):
        ClientAssignment.objects.create(
            client=client_a, user=staff("fictional_lnk", site_a, "LNK"), site=site_a
        )
    assert client_a.uic in worker.get(f"/services/{FAKE}/").content.decode()
