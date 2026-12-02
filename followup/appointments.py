"""M7 appointments (R4c, D83): appointments per service, the daily list and follow-up.

Access: appointment.manage. FULL level covers every client at the site; ASSIGNED
level (Linkage staff) covers only clients assigned to the actor at that site.
"""
from dataclasses import dataclass
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from clients.models import Client, ClientAssignment
from clients.services import viewable_clients
from core.context import get_actor_id, site_scope
from core.models import ChoiceOption, ServiceModule
from core.modules import available_modules
from core.permissions import ASSIGNED, FULL, Perm, site_levels
from followup.models import Appointment, AppointmentContact, AppointmentType
from followup.services import FollowUpError
from visits.models import ServiceEpisode

A = Appointment.Status
# Starting the appointment's service this many days before or after the due date
# counts as attending it.
ATTEND_WINDOW_DAYS = 7
CHANGEABLE = {A.SCHEDULED}
FOLLOWED_UP = {A.SCHEDULED, A.MISSED}


def _assigned_to_actor(site_ids):
    return Exists(
        ClientAssignment.objects.filter(
            client_id=OuterRef("client_id"),
            site_id=OuterRef("site_id"),
            user_id=get_actor_id(),
        ).filter(site_id__in=site_ids)
    )


def appointments_for_actor():
    """Appointments the actor may see and manage, across the sites in scope."""
    levels = site_levels(Perm.APPOINTMENT_MANAGE)
    if not levels:
        raise PermissionDenied("Missing permission: appointment.manage")
    full = {site_id for site_id, level in levels.items() if level == FULL}
    assigned = {site_id for site_id, level in levels.items() if level == ASSIGNED}
    visible = Q(site_id__in=full)
    if assigned:
        visible |= Q(site_id__in=assigned) & Q(_assigned_to_actor(assigned))
    return Appointment.objects.filter(visible)


def _locked(appointment_id):
    appointment = (
        appointments_for_actor().select_for_update(of=("self",)).filter(pk=appointment_id).first()
    )
    if appointment is None:
        raise PermissionDenied("Appointment is not available to this user")
    return appointment


def _require_client(client_id, site):
    """The client, if reachable at this site and within the actor's appointment access."""
    level = site_levels(Perm.APPOINTMENT_MANAGE).get(site.pk)
    if level is None:
        raise PermissionDenied("Missing permission: appointment.manage")
    with site_scope({site.pk}):
        client = Client.objects.filter(pk=client_id).first()
        if client is None or not viewable_clients().filter(pk=client_id).exists():
            raise PermissionDenied("Client is not available to this user")
        if level == ASSIGNED and not ClientAssignment.objects.filter(
            client=client, site=site, user_id=get_actor_id()
        ).exists():
            raise PermissionDenied("Client is not assigned to this user")
    return client


def create_appointment(client_id, site, *, type_id, due_date, module_code="", note=""):
    client = _require_client(client_id, site)
    appointment_type = AppointmentType.objects.filter(pk=type_id, is_active=True).first()
    if appointment_type is None:
        raise FollowUpError("เลือกประเภทนัด")
    if due_date is None or due_date < timezone.localdate():
        raise FollowUpError("วันนัดต้องไม่ก่อนวันนี้")
    module = episode = None
    if module_code:
        module = available_modules(site.pk).filter(code=module_code).first()
        if module is None:
            raise FollowUpError("สาขานี้ไม่ได้เปิดบริการนี้")
    with site_scope({site.pk}), transaction.atomic():
        if module is not None and module.kind == ServiceModule.Kind.CONTINUOUS:
            episode = ServiceEpisode.objects.filter(
                client=client, module=module, site=site, status=ServiceEpisode.Status.ACTIVE
            ).first()
        return Appointment.objects.create(
            site=site,
            client=client,
            appointment_type=appointment_type,
            module=module,
            episode=episode,
            due_date=due_date,
            note=note.strip()[:1000],
        )


def _close(appointment, status, reason=""):
    appointment.status = status
    appointment.closed_on = timezone.localdate()
    appointment.close_reason = reason.strip()
    appointment.save()


def _changeable(appointment):
    if appointment.status not in CHANGEABLE:
        raise FollowUpError("นัดนี้ปิดไปแล้ว")


def mark_attended(appointment_id):
    with transaction.atomic():
        appointment = _locked(appointment_id)
        _changeable(appointment)
        if appointment.due_date - timedelta(days=ATTEND_WINDOW_DAYS) > timezone.localdate():
            raise FollowUpError("ยังไม่ถึงช่วงวันนัด ใช้เลื่อนนัดแทน")
        _close(appointment, A.ATTENDED)
        return appointment


def mark_missed(appointment_id, reason=""):
    with transaction.atomic():
        appointment = _locked(appointment_id)
        _changeable(appointment)
        if appointment.due_date >= timezone.localdate():
            raise FollowUpError("บันทึกขาดนัดได้หลังวันนัดผ่านไปแล้ว")
        _close(appointment, A.MISSED, reason)
        return appointment


def cancel(appointment_id, reason):
    if not reason.strip():
        raise FollowUpError("ระบุเหตุผลที่ยกเลิก")
    with transaction.atomic():
        appointment = _locked(appointment_id)
        _changeable(appointment)
        _close(appointment, A.CANCELLED, reason)
        return appointment


def reschedule(appointment_id, new_date, reason=""):
    """Close this appointment as rescheduled and make a new one on the new date."""
    with transaction.atomic():
        appointment = _locked(appointment_id)
        if appointment.status not in FOLLOWED_UP:
            raise FollowUpError("นัดนี้ปิดไปแล้ว")
        if new_date is None or new_date < timezone.localdate():
            raise FollowUpError("วันนัดใหม่ต้องไม่ก่อนวันนี้")
        if new_date == appointment.due_date:
            raise FollowUpError("วันนัดใหม่ต้องต่างจากวันเดิม")
        new = Appointment.objects.create(
            site_id=appointment.site_id,
            client_id=appointment.client_id,
            visit_id=appointment.visit_id,
            appointment_type_id=appointment.appointment_type_id,
            module_id=appointment.module_id,
            episode_id=appointment.episode_id,
            due_date=new_date,
            note=appointment.note,
        )
        if appointment.status == A.SCHEDULED:
            _close(appointment, A.RESCHEDULED, reason)
        appointment.rescheduled_to = new
        appointment.save()
        return new


def record_contact(appointment_id, *, channel, reached, note="", contacted_on=None):
    """A reminder or a follow-up after a missed appointment."""
    with transaction.atomic():
        appointment = _locked(appointment_id)
        if appointment.status not in FOLLOWED_UP or appointment.rescheduled_to_id:
            raise FollowUpError("บันทึกการติดตามได้เฉพาะนัดที่ยังรอหรือขาดนัด")
        if not ChoiceOption.objects.filter(
            group=ChoiceOption.Group.CONTACT_CHANNEL, code=channel, is_active=True
        ).exists():
            raise FollowUpError("เลือกช่องทางติดต่อ")
        today = timezone.localdate()
        contacted_on = contacted_on or today
        if contacted_on > today:
            raise FollowUpError("วันที่ติดต่อต้องไม่เกินวันนี้")
        return AppointmentContact.objects.create(
            site_id=appointment.site_id,
            appointment=appointment,
            contacted_on=contacted_on,
            channel=channel,
            reached=reached,
            note=note.strip()[:1000],
        )


@dataclass
class DailyList:
    day: object
    due: list
    overdue: list
    missed: list


def daily_list(site, day=None):
    """Today's work: due today, past due still scheduled, and missed awaiting follow-up."""
    day = day or timezone.localdate()
    if site_levels(Perm.APPOINTMENT_MANAGE).get(site.pk) is None:
        raise PermissionDenied("Missing permission: appointment.manage")
    with site_scope({site.pk}):
        base = (
            appointments_for_actor()
            .filter(site=site)
            .select_related("client", "appointment_type", "module")
            .order_by("due_date", "pk")
        )
        return DailyList(
            day=day,
            due=list(base.filter(status=A.SCHEDULED, due_date=day)),
            overdue=list(base.filter(status=A.SCHEDULED, due_date__lt=day)),
            missed=list(base.filter(status=A.MISSED, rescheduled_to__isnull=True)),
        )


def attend_on_service_started(event):
    """Handler for service_record.started: the client came for that service.

    Scheduled appointments for that module at that site within the attend window
    are closed as attended. A system step after a permitted action, so it does not
    check appointment permission; the audit log keeps the actor.
    """
    payload = event.payload
    today = timezone.localdate()
    window = timedelta(days=ATTEND_WINDOW_DAYS)
    with site_scope({event.site_id}):
        appointments = Appointment.objects.select_for_update().filter(
            client_id=payload["client_id"],
            module__code=payload["module"],
            status=A.SCHEDULED,
            due_date__gte=today - window,
            due_date__lte=today + window,
        )
        for appointment in appointments:
            _close(appointment, A.ATTENDED, "มารับบริการ (อัตโนมัติ)")
