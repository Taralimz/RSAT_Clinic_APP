"""Encounter Engine: service records and episodes (docs/architecture.md section 3).

One client → many encounters (visit) → many service records → module-specific rows.
Continuous modules link records through a service episode.
"""
from django.db import transaction
from django.utils import timezone

from core.events import publish
from core.models import ServiceModule
from core.modules import available_modules, get_spec, require_module
from core.permissions import Perm, require_site_permission
from visits.models import ServiceEpisode, ServiceRecord, ServiceStepEvent, Visit, VisitEvent
from visits.services import VisitError

R = ServiceRecord.Status


def _active_episode(client_id, module, site_id, started_on):
    """The client's active episode for this module at this site, started if needed.

    Uniqueness is per site on purpose: checking other sites would reveal that the
    client receives this service elsewhere. Transfers between sites come later.
    """
    episode = (
        ServiceEpisode.objects.select_for_update()
        .filter(client_id=client_id, module=module, site_id=site_id)
        .filter(status=ServiceEpisode.Status.ACTIVE)
        .first()
    )
    if episode is None:
        episode = ServiceEpisode.objects.create(
            site_id=site_id, client_id=client_id, module=module, started_on=started_on
        )
        publish(
            "episode.started",
            site_id=site_id,
            episode_id=episode.pk,
            client_id=client_id,
            module=module.code,
        )
    return episode


def _locked_encounter(encounter_id):
    encounter = Visit.objects.select_for_update().filter(pk=encounter_id).first()
    if encounter is None:
        raise VisitError("ไม่พบ Encounter นี้")
    if encounter.status in Visit.FINISHED:
        raise VisitError("Encounter นี้จบแล้ว")
    return encounter


def _enter_step(record, step):
    record.step = step
    record.save()
    ServiceStepEvent.objects.create(
        site_id=record.site_id, service_record=record, step=step, at=timezone.now()
    )


def _start_record(encounter, module, spec):
    if ServiceRecord.objects.filter(encounter=encounter, module=module).exclude(
        status=R.CANCELLED
    ).exists():
        raise VisitError("เพิ่มบริการนี้ใน Encounter นี้แล้ว")
    episode = None
    if module.kind == ServiceModule.Kind.CONTINUOUS:
        episode = _active_episode(
            encounter.client_id, module, encounter.site_id, timezone.localdate()
        )
    record = ServiceRecord.objects.create(
        site_id=encounter.site_id,
        encounter=encounter,
        client_id=encounter.client_id,
        module=module,
        episode=episode,
    )
    if spec.steps:
        _enter_step(record, spec.steps[0][0])
    if encounter.status == Visit.Status.WAITING:
        encounter.status = Visit.Status.IN_SERVICE
        encounter.save()
        VisitEvent.objects.create(
            site_id=encounter.site_id, visit=encounter, status=encounter.status, at=timezone.now()
        )
    if spec.on_start is not None:
        spec.on_start(record)
    publish(
        "service_record.started",
        site_id=record.site_id,
        service_record_id=record.pk,
        encounter_id=encounter.pk,
        client_id=record.client_id,
        module=module.code,
    )
    return record


def add_service(encounter_id, module_code):
    """Start one service in an encounter, by staff who record that module."""
    with transaction.atomic():
        encounter = _locked_encounter(encounter_id)
        module, spec = require_module(encounter.site_id, module_code)
        return _start_record(encounter, module, spec)


def start_service(encounter_id, module_code):
    """Queue staff send a waiting client to a service (decision D73).

    Only queue.manage is needed, as when the queue moved visits before R2b. The
    module must still be offered at the site. Recording inside the service keeps
    its own permission checks.
    """
    with transaction.atomic():
        encounter = _locked_encounter(encounter_id)
        require_site_permission(Perm.QUEUE_MANAGE, encounter.site_id)
        module, spec = _offered_module(encounter.site_id, module_code)
        return _start_record(encounter, module, spec)


def _offered_module(site_id, code):
    module = available_modules(site_id).filter(code=code).first()
    if module is None:
        raise VisitError("สาขานี้ไม่ได้เปิดบริการนี้")
    return module, get_spec(code)


def move_step(record_id, target):
    """Move a service record to its next step. No skipping and no going back."""
    with transaction.atomic():
        record = (
            ServiceRecord.objects.select_for_update()
            .select_related("module", "encounter")
            .filter(pk=record_id)
            .first()
        )
        if record is None:
            raise VisitError("ไม่พบรายการบริการนี้")
        require_site_permission(Perm.QUEUE_MANAGE, record.site_id)
        if record.status != R.IN_PROGRESS or record.encounter.status in Visit.FINISHED:
            raise VisitError("รายการบริการนี้ไม่ได้อยู่ระหว่างให้บริการ")
        _, spec = _offered_module(record.site_id, record.module.code)
        if target != spec.next_step(record.step):
            raise VisitError("เลื่อนขั้นได้ทีละขั้นตามลำดับเท่านั้น")
        if spec.check_step is not None:
            spec.check_step(record, target)
        _enter_step(record, target)
        return record


def _locked_record(record_id):
    record = (
        ServiceRecord.objects.select_for_update()
        .select_related("module")
        .filter(pk=record_id)
        .first()
    )
    if record is None:
        raise VisitError("ไม่พบรายการบริการนี้")
    require_module(record.site_id, record.module.code)
    if record.status != R.IN_PROGRESS:
        raise VisitError("รายการบริการนี้ไม่ได้อยู่ระหว่างให้บริการ")
    return record


def complete_service(record_id):
    with transaction.atomic():
        record = _locked_record(record_id)
        record.status = R.COMPLETED
        record.completed_at = timezone.now()
        record.save()
        publish(
            "service_record.completed",
            site_id=record.site_id,
            service_record_id=record.pk,
            client_id=record.client_id,
            module=record.module.code,
        )
        return record


def cancel_service(record_id, reason):
    reason = reason.strip()
    if not reason:
        raise VisitError("ระบุเหตุผลที่ยกเลิก")
    with transaction.atomic():
        record = _locked_record(record_id)
        record.status = R.CANCELLED
        record.cancel_reason = reason
        record.save()
        return record


def end_episode(episode_id, *, reason, ended_on=None):
    reason = reason.strip()
    if not reason:
        raise VisitError("ระบุเหตุผลที่สิ้นสุดการดูแล")
    with transaction.atomic():
        episode = (
            ServiceEpisode.objects.select_for_update()
            .select_related("module")
            .filter(pk=episode_id)
            .first()
        )
        if episode is None:
            raise VisitError("ไม่พบการดูแลต่อเนื่องนี้")
        require_module(episode.site_id, episode.module.code)
        if episode.status != ServiceEpisode.Status.ACTIVE:
            raise VisitError("การดูแลนี้สิ้นสุดไปแล้ว")
        today = timezone.localdate()
        ended_on = ended_on or today
        if not episode.started_on <= ended_on <= today:
            raise VisitError("วันสิ้นสุดต้องอยู่ระหว่างวันเริ่มกับวันนี้")
        episode.status = ServiceEpisode.Status.ENDED
        episode.ended_on = ended_on
        episode.end_reason = reason
        episode.save()
        publish(
            "episode.ended",
            site_id=episode.site_id,
            episode_id=episode.pk,
            client_id=episode.client_id,
            module=episode.module.code,
        )
        return episode
