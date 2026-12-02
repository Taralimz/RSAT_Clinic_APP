"""Service sessions, visits and the queue."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from clients.services import nickname_visible_ids
from core.context import get_actor_id, site_scope
from core.events import publish
from core.models import ChoiceOption, User, UserSite
from core.modules import available_modules, get_spec
from core.permissions import Perm, require_site_permission
from visits.models import ServiceRecord, ServiceSession, SessionStaff, Visit, VisitEvent



class VisitError(Exception):
    """A queue rule was broken. The message is Thai text safe to show to the user."""


@dataclass(frozen=True)
class QueueEntry:
    visit: Visit
    nickname: str
    entered_at: datetime
    record: Optional[ServiceRecord] = None
    next_step: Optional[str] = None
    next_label: str = ""
    link_label: str = ""
    link_url: str = ""
    can_finish: bool = False


@dataclass
class QueueColumn:
    key: str
    title: str
    group: str = ""
    entries: list = field(default_factory=list)


def stale_sessions(site):
    """Sessions of an earlier day that nobody closed (D90)."""
    return ServiceSession.objects.filter(
        site=site, closed_at__isnull=True, service_date__lt=timezone.localdate()
    ).order_by("service_date", "pk")


def duty_candidates(site):
    """Active staff of this site who may be put on duty."""
    members = UserSite.objects.filter(site=site).values("user_id")
    return User.objects.filter(pk__in=members, is_active=True).order_by("username")


def open_session(site, kind, location_name="", latitude=None, longitude=None, staff_ids=()):
    """Open today's round. Earlier days must be closed first (D90)."""
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    stale = stale_sessions(site).first()
    if stale is not None:
        raise VisitError(f"ยังไม่ได้ปิดรอบ {stale} ปิดรอบของวันก่อนก่อนเปิดรอบวันนี้")
    if kind == ServiceSession.Kind.MOBILE and not location_name.strip():
        raise VisitError("รอบ Mobile ต้องระบุสถานที่")
    if open_sessions(site).filter(
        kind=kind, location_name__iexact=location_name.strip()
    ).exists():
        # Several points may run at once (D94), but each must be told apart.
        raise VisitError("มีจุดบริการชื่อนี้เปิดอยู่แล้ววันนี้ ตั้งชื่อสถานที่ให้ต่างกัน")
    if (latitude is None) != (longitude is None):
        raise VisitError("กรอกละติจูดและลองจิจูดให้ครบทั้งคู่")
    if latitude is not None and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise VisitError("พิกัดไม่ถูกต้อง")
    with transaction.atomic():
        session = ServiceSession.objects.create(
            site=site,
            kind=kind,
            location_name=location_name.strip(),
            latitude=latitude,
            longitude=longitude,
        )
        for user_id in sorted(set(staff_ids) or {get_actor_id()}):
            _put_on_duty(session, user_id)
    return session


def open_sessions(site):
    """Today's open rounds: the only ones that take new visits."""
    return ServiceSession.objects.filter(
        site=site, closed_at__isnull=True, service_date=timezone.localdate()
    ).order_by("-pk")


def _put_on_duty(session, user_id):
    if not duty_candidates(session.site).filter(pk=user_id).exists():
        raise VisitError("เลือกได้เฉพาะเจ้าหน้าที่ของสาขานี้ที่ใช้งานอยู่")
    if session.staff_on_duty.filter(user_id=user_id, ended_at__isnull=True).exists():
        raise VisitError("เจ้าหน้าที่คนนี้อยู่ในรอบแล้ว")
    return SessionStaff.objects.create(site_id=session.site_id, session=session, user_id=user_id)


def _open_locked(session_id):
    session = ServiceSession.objects.select_for_update().select_related("site").get(pk=session_id)
    require_site_permission(Perm.QUEUE_MANAGE, session.site_id)
    if not session.is_open:
        raise VisitError("รอบนี้ปิดไปแล้ว")
    return session


def add_duty(session_id, user_id):
    """Someone joins the round during the day."""
    with transaction.atomic():
        return _put_on_duty(_open_locked(session_id), user_id)


def end_duty(session_id, user_id):
    """Someone leaves the round. The time they were on duty is kept."""
    with transaction.atomic():
        session = _open_locked(session_id)
        duty = session.staff_on_duty.filter(user_id=user_id, ended_at__isnull=True).first()
        if duty is None:
            raise VisitError("เจ้าหน้าที่คนนี้ไม่ได้อยู่ในรอบ")
        duty.ended_at = timezone.now()
        duty.save()
        return duty


@dataclass
class SessionSummary:
    session: ServiceSession
    counts: list
    blocking: list
    waiting_results: int
    staff: list


def session_summary(session):
    """What closing the round will look like: the day's numbers and what still blocks it."""
    require_site_permission(Perm.QUEUE_MANAGE, session.site_id)
    visits = session.visits.select_related("client")
    labels = dict(Visit.Status.choices)
    unfinished = [visit for visit in visits if visit.status not in Visit.FINISHED]
    blocking = [visit for visit in unfinished if not _may_outlive_session(visit)]
    return SessionSummary(
        session=session,
        counts=[(labels[status], visits.filter(status=status).count()) for status in Visit.Status.values],
        blocking=blocking,
        waiting_results=len(unfinished) - len(blocking),
        staff=list(session.staff_on_duty.select_related("user")),
    )


def close_session(session):
    require_site_permission(Perm.QUEUE_MANAGE, session.site_id)
    with transaction.atomic():
        session = ServiceSession.objects.select_for_update().get(pk=session.pk)
        if not session.is_open:
            raise VisitError("รอบนี้ปิดไปแล้ว")
        if any(not _may_outlive_session(visit) for visit in session.visits.exclude(
            status__in=Visit.FINISHED
        )):
            raise VisitError("ยังมีเคสที่ยังไม่ถึงขั้นรอผล ให้ส่งต่อหรือบันทึกว่าออกก่อนรับบริการก่อน")
        session.closed_at = timezone.now()
        session.closed_by_id = get_actor_id()
        session.save()
        for duty in session.staff_on_duty.filter(ended_at__isnull=True):
            duty.ended_at = session.closed_at
            duty.save()
    return session


def _may_outlive_session(visit):
    """True when every open service of the visit is only waiting, such as for results."""
    records = list(_live_records(visit).filter(status=ServiceRecord.Status.IN_PROGRESS))
    if not records:
        return False
    for record in records:
        spec = get_spec(record.module.code)
        if spec is None or record.step not in spec.steps_after_session:
            return False
    return True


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
    if session.service_date != timezone.localdate():
        raise VisitError("รอบนี้เป็นของวันก่อน ปิดรอบนั้นแล้วเปิดรอบของวันนี้")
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
                status=Visit.Status.WAITING,
                source=source,
                source_detail=source_detail.strip(),
            )
            _record_event(visit)
    except IntegrityError:
        raise VisitError("ผู้รับบริการมี Visit ที่ยังไม่เสร็จอยู่แล้ว") from None
    return visit


def move_visit(visit_id, target, pending_results_note=""):
    """Finish the encounter, or mark the client as left. Steps move with move_step.

    Finishing needs at least one service, every open service at its last step, and
    each module's before_close hook to agree. Pending results need a reason.
    """
    if target not in Visit.FINISHED:
        raise VisitError("จบ Visit หรือบันทึกว่าออกก่อนรับบริการได้เท่านั้น")
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(pk=visit_id)
        require_site_permission(Perm.QUEUE_MANAGE, visit.site_id)
        if visit.status in Visit.FINISHED:
            raise VisitError("Visit นี้จบแล้ว")
        if target == Visit.Status.DONE:
            if visit.status != Visit.Status.IN_SERVICE:
                raise VisitError("ต้องเริ่มบริการอย่างน้อย 1 รายการก่อนจบ Visit")
            _check_last_steps(visit)
            pending = _check_services_can_close(visit, pending_results_note)
            visit.pending_results_note = pending_results_note.strip() if pending else ""
        _close_service_records(visit, target)
        visit.status = target
        visit.save()
        _record_event(visit)
    return visit


def _check_last_steps(visit):
    for record in _live_records(visit).filter(status=ServiceRecord.Status.IN_PROGRESS):
        spec = get_spec(record.module.code)
        if spec is not None and spec.steps and record.step != spec.steps[-1][0]:
            raise VisitError(f"บริการ{record.module.name}ยังไม่ถึงขั้นสุดท้าย")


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


ALL_POINTS = "all"


@dataclass(frozen=True)
class ServicePoint:
    """One round open today at the site, as a place staff work at (D94)."""

    session: ServiceSession
    unfinished: int
    on_duty: int
    mine: bool


def service_points(site, user_id):
    """Today's open rounds with their queue size and staff on duty."""
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    points = []
    for session in open_sessions(site).order_by("kind", "pk"):
        duties = session.staff_on_duty.filter(ended_at__isnull=True)
        points.append(ServicePoint(
            session=session,
            unfinished=_point_visits(site, session).count(),
            on_duty=duties.count(),
            mine=duties.filter(user_id=user_id).exists(),
        ))
    return points


def carried_over_count(site):
    """Unfinished visits whose round is already closed, such as those waiting for results."""
    return _unfinished(site).filter(session__closed_at__isnull=False).count()


def resolve_point(site, user_id, chosen=None):
    """The round whose queue this user sees, or None for every point.

    The user's own choice wins while that round is still open today; otherwise the
    round they are on duty at; otherwise all points. This only narrows what is shown:
    access is still the site permission checked in queue().
    """
    rounds = open_sessions(site)
    if chosen == ALL_POINTS:
        return None
    if chosen not in (None, ""):
        picked = rounds.filter(pk=chosen).first() if str(chosen).isdigit() else None
        if picked is not None:
            return picked
    return rounds.filter(
        staff_on_duty__user_id=user_id, staff_on_duty__ended_at__isnull=True,
        staff_on_duty__deleted_at__isnull=True,
    ).order_by("-pk").first()


def _unfinished(site):
    return Visit.objects.filter(site=site).exclude(status__in=Visit.FINISHED)


def _point_visits(site, session):
    """Visits shown at one point. Cases left over from closed rounds (waiting for
    results) go to the fixed clinic, where results are given out (D94)."""
    visits = _unfinished(site)
    if session.kind == ServiceSession.Kind.FIXED:
        return visits.filter(Q(session=session) | Q(session__closed_at__isnull=False))
    return visits.filter(session=session)


def queue(site, point=None):
    """Board columns for unfinished visits, including those waiting for results.

    First the clients waiting to be sent to a service, then one column per step of
    each module the site offers, then visits whose services are all finished.
    With a point (a round of this site), only that point's visits (D94).
    """
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    if point is not None and point.site_id != site.pk:
        raise VisitError("จุดบริการนี้ไม่ใช่ของสาขานี้")
    visits = list(
        (_point_visits(site, point) if point is not None else _unfinished(site))
        .annotate(entered_at=Max("events__at"))
        .select_related("client", "session")
        .order_by("entered_at")
    )
    named = nickname_visible_ids([visit.client_id for visit in visits])
    waiting = QueueColumn("waiting", "รอเลือกบริการ")
    ready = QueueColumn("ready", "บริการเสร็จแล้ว รอจบ Visit")
    columns = {}
    for module in available_modules(site.pk).order_by("sort_order", "pk"):
        spec = get_spec(module.code)
        for code, label in spec.steps or (("", "กำลังให้บริการ"),):
            key = f"{module.code}:{code}"
            columns[key] = QueueColumn(key, label, group=module.name)

    records = {}
    for record in (
        ServiceRecord.objects.filter(encounter__in=visits, status=ServiceRecord.Status.IN_PROGRESS)
        .select_related("module")
        .annotate(entered_at=Max("step_events__at"))
        .order_by("entered_at", "pk")
    ):
        records.setdefault(record.encounter_id, []).append(record)

    for visit in visits:
        nickname = visit.client.nickname if visit.client_id in named else ""
        open_records = records.get(visit.pk, [])
        if visit.status == Visit.Status.WAITING:
            waiting.entries.append(QueueEntry(visit, nickname, visit.entered_at))
            continue
        if not open_records:
            ready.entries.append(QueueEntry(visit, nickname, visit.entered_at, can_finish=True))
            continue
        for record in open_records:
            column = columns.get(f"{record.module.code}:{record.step}")
            if column is None:
                # The site turned the module off while this visit was open.
                ready.entries.append(QueueEntry(visit, nickname, visit.entered_at, record=record))
                continue
            column.entries.append(_record_entry(visit, nickname, record))
    columns_list = [waiting, *columns.values(), ready]
    for column in columns_list:
        column.entries.sort(key=lambda entry: entry.entered_at or timezone.now())
    return columns_list


def _record_entry(visit, nickname, record):
    spec = get_spec(record.module.code)
    next_step = spec.next_step(record.step)
    link_label, link_url = "", ""
    if record.step in spec.step_links:
        link_label, url_name = spec.step_links[record.step]
        link_url = reverse(url_name, args=[visit.pk])
    return QueueEntry(
        visit,
        nickname,
        record.entered_at or visit.entered_at,
        record=record,
        next_step=next_step,
        next_label=spec.step_label(next_step) if next_step else "",
        link_label=link_label,
        link_url=link_url,
        can_finish=next_step is None,
    )


def unfinished_visit(client_id):
    return Visit.objects.filter(client_id=client_id).exclude(status__in=Visit.FINISHED).first()
