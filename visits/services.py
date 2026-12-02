"""Service sessions, visits and the queue."""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from clients.models import Client
from clients.services import nickname_visible_ids
from core.context import get_actor_id, site_scope
from core.events import publish
from core.models import ChoiceOption
from core.modules import get_spec
from core.permissions import Perm, require_site_permission
from visits.models import RiskAssessment, ServiceRecord, ServiceSession, Visit, VisitEvent

# Visits in these states must be moved on, or marked as left, before a session closes.
BLOCKS_SESSION_CLOSE = (Visit.Status.REGISTRATION, Visit.Status.PRETEST, Visit.Status.SPECIMEN)


class VisitError(Exception):
    """A queue rule was broken. The message is Thai text safe to show to the user."""


@dataclass(frozen=True)
class QueueEntry:
    visit: Visit
    nickname: str
    entered_at: datetime
    next_status: Optional[str]


def open_session(site, kind, location_name="", latitude=None, longitude=None):
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    if kind == ServiceSession.Kind.MOBILE and not location_name.strip():
        raise VisitError("รอบ Mobile ต้องระบุสถานที่")
    if (latitude is None) != (longitude is None):
        raise VisitError("กรอกละติจูดและลองจิจูดให้ครบทั้งคู่")
    if latitude is not None and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise VisitError("พิกัดไม่ถูกต้อง")
    return ServiceSession.objects.create(
        site=site,
        kind=kind,
        location_name=location_name.strip(),
        latitude=latitude,
        longitude=longitude,
    )


def open_sessions(site):
    return ServiceSession.objects.filter(site=site, closed_at__isnull=True).order_by("-pk")


def close_session(session):
    require_site_permission(Perm.QUEUE_MANAGE, session.site_id)
    with transaction.atomic():
        session = ServiceSession.objects.select_for_update().get(pk=session.pk)
        if not session.is_open:
            raise VisitError("รอบนี้ปิดไปแล้ว")
        if session.visits.filter(status__in=BLOCKS_SESSION_CLOSE).exists():
            raise VisitError("ยังมีเคสที่ยังไม่ถึงขั้นรอผล ให้ส่งต่อหรือบันทึกว่าออกก่อนรับบริการก่อน")
        session.closed_at = timezone.now()
        session.closed_by_id = get_actor_id()
        session.save()
    return session


def _record_event(visit):
    """The time always comes from the server clock, never from user input."""
    VisitEvent.objects.create(
        site_id=visit.site_id, visit=visit, status=visit.status, at=timezone.now()
    )


def _valid_source(code):
    return ChoiceOption.objects.filter(
        group=ChoiceOption.Group.VISIT_SOURCE, code=code, is_active=True
    ).exists()


def start_visit(client_id, session, source, source_detail=""):
    """Check a client in. The client must be reachable from this session's site."""
    require_site_permission(Perm.QUEUE_MANAGE, session.site_id)
    if not session.is_open:
        raise VisitError("รอบบริการนี้ปิดแล้ว")
    if not _valid_source(source):
        raise VisitError("ที่มาของเคสไม่ถูกต้อง")
    with site_scope({session.site_id}):
        client = Client.objects.get(pk=client_id)
    try:
        with transaction.atomic():
            visit = Visit.objects.create(
                site_id=session.site_id,
                client=client,
                session=session,
                status=Visit.Status.REGISTRATION,
                source=source,
                source_detail=source_detail.strip(),
            )
            _record_event(visit)
    except IntegrityError:
        raise VisitError("ผู้รับบริการมี Visit ที่ยังไม่เสร็จอยู่แล้ว") from None
    return visit


def move_visit(visit_id, target, pending_results_note=""):
    """Move to the next step, or mark as left. No skipping and no going back.

    Finishing needs every confirmed result marked as told or not told. If some
    results have not come back yet, a reason is required and kept on the visit.
    """
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(pk=visit_id)
        require_site_permission(Perm.QUEUE_MANAGE, visit.site_id)
        if visit.status in Visit.FINISHED:
            raise VisitError("Visit นี้จบแล้ว")
        if target != Visit.Status.LEFT and target != visit.next_status():
            raise VisitError("เลื่อนสถานะได้ทีละขั้นตามลำดับเท่านั้น")
        if target == Visit.Status.SPECIMEN:
            if not _ready_for_specimen(visit):
                raise VisitError("ต้องบันทึก Pre-test และเลือกรายการตรวจอย่างน้อย 1 รายการก่อน")
        if target == Visit.Status.WAITING_RESULT:
            from lab.workflow import all_orders_have_specimens

            if not all_orders_have_specimens(visit):
                raise VisitError("ต้องบันทึกตัวอย่างให้ครบทุกรายการตรวจก่อน")
        if target == Visit.Status.POSTTEST:
            from lab.workflow import has_confirmed_result

            if not has_confirmed_result(visit):
                raise VisitError("ต้องมีผลที่ยืนยันแล้วอย่างน้อย 1 รายการก่อน Post-test")
        if target == Visit.Status.DONE:
            pending = _check_services_can_close(visit, pending_results_note)
            visit.pending_results_note = pending_results_note.strip() if pending else ""
        if target in Visit.FINISHED:
            _close_service_records(visit, target)
        visit.status = target
        visit.save()
        _record_event(visit)
    return visit


def _ready_for_specimen(visit):
    """Specimen collection needs Pre-test and at least one test ordered."""
    from lab.models import LabOrder

    return (
        RiskAssessment.objects.filter(visit=visit).exists()
        and LabOrder.objects.filter(visit=visit).exists()
    )


def _live_records(visit):
    return (
        ServiceRecord.objects.filter(encounter=visit)
        .exclude(status=ServiceRecord.Status.CANCELLED)
        .select_related("module")
    )


def _check_services_can_close(visit, pending_note):
    """Ask each module through its before_close hook. True if something is pending."""
    pending = False
    for record in _live_records(visit):
        spec = get_spec(record.module.code)
        if spec is not None and spec.before_close is not None:
            pending = bool(spec.before_close(record, pending_note)) or pending
    return pending


def _close_service_records(visit, target):
    """Finishing an encounter completes its open services; leaving cancels them.

    Queue staff may not hold each module's permission, so this is done here under
    queue.manage instead of through complete_service.
    """
    for record in _live_records(visit).filter(status=ServiceRecord.Status.IN_PROGRESS):
        if target == Visit.Status.DONE:
            record.status = ServiceRecord.Status.COMPLETED
            record.completed_at = timezone.now()
        else:
            record.status = ServiceRecord.Status.CANCELLED
            record.cancel_reason = "ออกก่อนรับบริการ"
        record.save()
        if target == Visit.Status.DONE:
            publish(
                "service_record.completed",
                site_id=record.site_id,
                service_record_id=record.pk,
                client_id=record.client_id,
                module=record.module.code,
            )


def queue(site):
    """Unfinished visits at a site, including waiting results from closed sessions."""
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    visits = list(
        Visit.objects.filter(site=site)
        .exclude(status__in=Visit.FINISHED)
        .annotate(entered_at=Max("events__at"))
        .select_related("client", "session")
        .order_by("entered_at")
    )
    named = nickname_visible_ids([visit.client_id for visit in visits])
    entries = {status: [] for status in Visit.FLOW if status != Visit.Status.DONE}
    for visit in visits:
        entries[visit.status].append(
            QueueEntry(
                visit=visit,
                nickname=visit.client.nickname if visit.client_id in named else "",
                entered_at=visit.entered_at,
                next_status=visit.next_status(),
            )
        )
    return entries


def unfinished_visit(client_id):
    return Visit.objects.filter(client_id=client_id).exclude(status__in=Visit.FINISHED).first()
