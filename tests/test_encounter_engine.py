"""Encounter Engine, service catalog and domain events. All data here is fictional."""
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from clients.services import ClientIdentity, register_client
from core import events, modules
from core.context import actor_context, site_scope
from core.models import DomainEvent, ServiceModule, SiteServiceModule
from core.modules import ModuleSpec, save_service_module, set_site_module
from core.permissions import Perm
from tests.lab_helpers import staff
from visits.encounter import add_service, cancel_service, complete_service, end_episode
from visits.models import ServiceEpisode, ServiceRecord, ServiceSession, Visit
from visits.services import VisitError, move_visit, open_session, start_visit

ONCE = "fictional_once"
CARE = "fictional_care"
OTHER = "fictional_other"
PERSON = ClientIdentity(first_name="สมมติ", last_name="ทดสอบ", birth_date=date(1999, 1, 2))


@contextmanager
def as_user(user, site):
    with actor_context(user.pk), site_scope({site.pk}):
        yield


@pytest.fixture
def counselor(site_a):
    return staff("fictional_cns", site_a, "CNS")


@pytest.fixture
def catalog(site_a):
    """Three fictional modules registered in code and enabled at site A."""
    started = []
    rows = {
        ONCE: ServiceModule.objects.create(code=ONCE, name="บริการครั้งเดียวสมมติ", kind="episodic"),
        CARE: ServiceModule.objects.create(code=CARE, name="บริการต่อเนื่องสมมติ", kind="continuous"),
        OTHER: ServiceModule.objects.create(code=OTHER, name="บริการสมมติอื่น", kind="episodic"),
    }
    for code in rows:
        modules.register(
            ModuleSpec(code, Perm.COUNSELING_RECORD, on_start=started.append if code == ONCE else None)
        )
    with site_scope({site_a.pk}):
        for row in rows.values():
            SiteServiceModule.objects.create(site=site_a, module=row)
    yield started
    for code in rows:
        modules.unregister(code)


def new_encounter(site, user):
    with as_user(user, site):
        client = register_client(PERSON, site)
        return start_visit(client.pk, open_session(site, ServiceSession.Kind.FIXED), "walk_in")


def next_encounter(visit, user):
    with as_user(user, visit.site):
        move_visit(visit.pk, Visit.Status.LEFT)
        session = ServiceSession.objects.filter(site=visit.site).first()
        return start_visit(visit.client_id, session, "walk_in")


# Service records


def test_one_encounter_many_services(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        for code in (ONCE, CARE, OTHER):
            add_service(visit.pk, code)
        assert ServiceRecord.objects.filter(encounter=visit).count() == 3
        assert ServiceRecord.objects.values("client").distinct().count() == 1
        assert ServiceRecord.objects.get(module__code=CARE).episode is not None
        assert ServiceRecord.objects.get(module__code=ONCE).episode is None


def test_module_hook_runs_on_start(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        record = add_service(visit.pk, ONCE)
    assert catalog == [record]


def test_same_service_twice_in_one_encounter_is_rejected(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        first = add_service(visit.pk, ONCE)
        with pytest.raises(VisitError):
            add_service(visit.pk, ONCE)
        cancel_service(first.pk, "เลือกผิด")
        assert add_service(visit.pk, ONCE).status == ServiceRecord.Status.IN_PROGRESS


def test_cancel_needs_reason_and_complete_once(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        record = add_service(visit.pk, ONCE)
        with pytest.raises(VisitError):
            cancel_service(record.pk, " ")
        assert complete_service(record.pk).completed_at is not None
        with pytest.raises(VisitError):
            complete_service(record.pk)


def test_finished_encounter_takes_no_service(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        move_visit(visit.pk, Visit.Status.LEFT)
        with pytest.raises(VisitError):
            add_service(visit.pk, ONCE)


# Availability and permission


def test_module_not_enabled_at_site_is_unavailable(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        SiteServiceModule.objects.get(module__code=ONCE).delete()
        with pytest.raises(PermissionDenied):
            add_service(visit.pk, ONCE)


def test_inactive_catalog_module_is_unavailable(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    module = ServiceModule.objects.get(code=ONCE)
    module.is_active = False
    module.save()
    with as_user(counselor, site_a), pytest.raises(PermissionDenied):
        add_service(visit.pk, ONCE)


def test_catalog_row_without_code_is_unavailable(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    modules.unregister(ONCE)
    with as_user(counselor, site_a), pytest.raises(PermissionDenied):
        add_service(visit.pk, ONCE)


@pytest.mark.parametrize("role", ["REC", "LAB", "MT", "MD", "SA"])
def test_role_without_module_permission_cannot_add(role, site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    user = staff(f"fictional_{role.lower()}", site_a, role, license_number="FICTION-X")
    with as_user(user, site_a), pytest.raises(PermissionDenied):
        add_service(visit.pk, ONCE)


def test_other_site_cannot_reach_encounter(site_a, site_b, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    other = staff("fictional_cns_b", site_b, "CNS")
    with as_user(other, site_b), pytest.raises(VisitError):
        add_service(visit.pk, ONCE)


# Episodes


def test_continuous_care_reuses_episode_across_encounters(site_a, counselor, catalog):
    first = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        episode = add_service(first.pk, CARE).episode
    second = next_encounter(first, counselor)
    with as_user(counselor, site_a):
        assert add_service(second.pk, CARE).episode == episode
        assert ServiceEpisode.objects.count() == 1


def test_return_after_end_starts_new_episode(site_a, counselor, catalog):
    first = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        episode = add_service(first.pk, CARE).episode
        end_episode(episode.pk, reason="ย้ายไปรับบริการที่อื่น")
    second = next_encounter(first, counselor)
    with as_user(counselor, site_a):
        again = add_service(second.pk, CARE).episode
        assert again != episode
        statuses = sorted(ServiceEpisode.objects.values_list("status", flat=True))
    assert statuses == ["active", "ended"]


def test_end_episode_validates_reason_and_date(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    today = timezone.localdate()
    with as_user(counselor, site_a):
        episode = add_service(visit.pk, CARE).episode
        with pytest.raises(VisitError):
            end_episode(episode.pk, reason="")
        for bad in (today + timedelta(days=1), today - timedelta(days=1)):
            with pytest.raises(VisitError):
                end_episode(episode.pk, reason="สมมติ", ended_on=bad)
        end_episode(episode.pk, reason="สมมติ")
        with pytest.raises(VisitError):
            end_episode(episode.pk, reason="สมมติ")


# Events


def test_events_record_ids_only(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        record = add_service(visit.pk, CARE)
        names = list(DomainEvent.objects.values_list("name", flat=True))
        payload = DomainEvent.objects.get(name="service_record.started").payload
    assert names == ["episode.started", "service_record.started"]
    assert payload == {
        "service_record_id": record.pk,
        "encounter_id": visit.pk,
        "client_id": visit.client_id,
        "module": CARE,
    }


def test_failing_handler_rolls_back_the_service(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)

    def broken(event):
        raise RuntimeError("fictional failure")

    events.subscribe("service_record.started", broken)
    try:
        with as_user(counselor, site_a), pytest.raises(RuntimeError):
            add_service(visit.pk, ONCE)
        with site_scope({site_a.pk}):
            assert not ServiceRecord.objects.exists()
            assert not DomainEvent.objects.exists()
    finally:
        events.unsubscribe("service_record.started", broken)


def test_event_payload_must_be_flat_scalars(site_a):
    with site_scope({site_a.pk}), pytest.raises(ValueError):
        events.publish("fictional.event", site_id=site_a.pk, detail={"name": "x"})


def test_domain_events_are_append_only_in_database(site_a):
    with site_scope({site_a.pk}):
        events.publish("fictional.event", site_id=site_a.pk, item_id=1)
    for sql in ("UPDATE domain_event SET name = 'x'", "DELETE FROM domain_event"):
        with pytest.raises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)


# Configuration


def test_site_admin_enables_module_for_own_site_only(site_a, site_b):
    module = ServiceModule.objects.create(code="fictional_cfg", name="สมมติ", kind="episodic")
    sa = staff("fictional_sa", site_a, "SA")
    with actor_context(sa.pk), site_scope({site_a.pk, site_b.pk}):
        set_site_module(site_a, module, True)
        assert SiteServiceModule.objects.filter(site=site_a, module=module).count() == 1
        with pytest.raises(PermissionDenied):
            set_site_module(site_b, module, True)
        set_site_module(site_a, module, False)
        assert not SiteServiceModule.objects.filter(module=module).exists()


def test_counselor_cannot_change_site_modules(site_a, counselor):
    module = ServiceModule.objects.create(code="fictional_cfg", name="สมมติ", kind="episodic")
    with as_user(counselor, site_a), pytest.raises(PermissionDenied):
        set_site_module(site_a, module, True)


def test_catalog_kind_is_fixed_and_super_admin_only(site_a, counselor):
    admin = staff("fictional_su", site_a, "SU")
    with as_user(counselor, site_a), pytest.raises(PermissionDenied):
        save_service_module(code="x", name="x", kind="episodic", sensitivity="standard")
    with as_user(admin, site_a):
        module = save_service_module(
            code="fictional_new", name="สมมติ", kind="episodic", sensitivity="high"
        )
        with pytest.raises(ValueError):
            save_service_module(
                code=module.code, name="สมมติ", kind="continuous", sensitivity="high", module=module
            )


def test_module_settings_page(login_as, site_a):
    sa = staff("fictional_sa", site_a, "SA")
    module = ServiceModule.objects.create(code="fictional_page", name="บริการหน้าเว็บ", kind="episodic")
    client = login_as(sa)
    assert "บริการหน้าเว็บ" in client.get("/settings/modules/").content.decode()
    client.post("/settings/modules/", {"action": "enable", "module": module.pk})
    with site_scope({site_a.pk}):
        assert SiteServiceModule.objects.filter(site=site_a, module=module).exists()


def test_module_settings_page_hidden_from_counselor(login_as, counselor):
    assert login_as(counselor).get("/settings/modules/").status_code == 403


# Testing module (R2a)


def test_pretest_opens_testing_record_and_links_orders(site_a, counselor):
    from lab.models import LabOrder
    from modules.testing.pretest import save_pretest
    from tests.lab_helpers import choice_test
    from visits.models import RiskAssessment

    test = choice_test("fictional_r2")
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        move_visit(visit.pk, Visit.Status.PRETEST)
        save_pretest(visit.pk, last_risk_date=None, kp="msm", test_type_ids=[test.pk])
        save_pretest(visit.pk, last_risk_date=None, kp="msm", test_type_ids=[test.pk])
        record = ServiceRecord.objects.get(encounter=visit)
        assert record.module.code == "testing"
        assert LabOrder.objects.get(visit=visit).service_record == record
        assert RiskAssessment.objects.get(visit=visit).service_record == record


def test_pretest_blocked_when_site_turned_testing_off(site_a, counselor):
    from modules.testing.pretest import save_pretest
    from tests.lab_helpers import choice_test

    test = choice_test("fictional_r2")
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        move_visit(visit.pk, Visit.Status.PRETEST)
        SiteServiceModule.objects.get(module__code="testing").delete()
        with pytest.raises(PermissionDenied):
            save_pretest(visit.pk, last_risk_date=None, kp="msm", test_type_ids=[test.pk])


def test_leaving_cancels_open_services(site_a, counselor, catalog):
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        record = add_service(visit.pk, ONCE)
        move_visit(visit.pk, Visit.Status.LEFT)
        record.refresh_from_db()
    assert record.status == ServiceRecord.Status.CANCELLED


def test_close_hook_can_block_finishing(site_a, counselor, catalog):
    calls = []

    def block(record, note):
        calls.append(record.pk)
        raise VisitError("บล็อกสมมติ")

    modules.unregister(OTHER)
    modules.register(ModuleSpec(OTHER, Perm.COUNSELING_RECORD, before_close=block))
    visit = new_encounter(site_a, counselor)
    with as_user(counselor, site_a):
        record = add_service(visit.pk, OTHER)
        from visits.services import _check_services_can_close

        with pytest.raises(VisitError):
            _check_services_can_close(visit, "")
    assert calls == [record.pk]
