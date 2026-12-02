"""M6 referral and linkage: destination, status tracking and days to treatment.

Access follows docs/permissions.md: CNS and MD manage every referral at their site.
LNK manages only referrals of clients assigned to them (ClientAssignment) at that site.
"""
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from clients.models import ClientAssignment
from clients.services import assign_client
from core.context import get_actor_id
from core.models import ChoiceOption, UserSite
from core.permissions import (
    ASSIGNED,
    FULL,
    ROLE_PERMISSIONS,
    Perm,
    has_permission_at_any_site,
    require_site_permission,
    site_levels,
)
from followup.models import LinkageSetting, Referral, ReferralEvent, ReferralFacility
from followup.services import FollowUpError

S = Referral.Status
# Normal order of a referral. Moving forward may skip steps, such as a client who
# went to the hospital without a letter and was reported as started.
PROGRESS = [S.PENDING, S.SENT, S.ARRIVED, S.TREATMENT_STARTED]
CLOSED = {S.TREATMENT_STARTED, S.REFUSED}
OPEN = {S.PENDING, S.SENT, S.ARRIVED}
# Still waiting for treatment, so still counted against the alert threshold.
WAITING = OPEN | {S.LOST}
NEEDS_NOTE = {S.LOST, S.REFUSED}
NEEDS_FACILITY = {S.SENT, S.ARRIVED, S.TREATMENT_STARTED}
DEFAULT_ALERT_DAYS = 7


def allowed_next(status):
    """Statuses a referral may move to. Closed statuses never change."""
    if status in CLOSED:
        return []
    if status == S.LOST:
        # A lost client who is found again continues from where the evidence shows.
        return [S.SENT, S.ARRIVED, S.TREATMENT_STARTED, S.REFUSED]
    later = PROGRESS[PROGRESS.index(status) + 1 :]
    return [*later, S.LOST, S.REFUSED]


# Access


def _assigned_to_actor(site_ids):
    return Exists(
        ClientAssignment.objects.filter(
            client_id=OuterRef("client_id"),
            site_id=OuterRef("site_id"),
            user_id=get_actor_id(),
        ).filter(site_id__in=site_ids)
    )


def referrals_for_actor():
    """Referrals the actor may see and manage, across the sites in scope."""
    levels = site_levels(Perm.LINKAGE_MANAGE)
    if not levels:
        raise PermissionDenied("Missing permission: linkage.manage")
    full = {site_id for site_id, level in levels.items() if level == FULL}
    assigned = {site_id for site_id, level in levels.items() if level == ASSIGNED}
    visible = Q(site_id__in=full)
    if assigned:
        visible |= Q(site_id__in=assigned) & Q(_assigned_to_actor(assigned))
    return Referral.objects.filter(visible)


def manages_all(site_id):
    """True for CNS and MD at this site, who may assign cases."""
    return site_levels(Perm.LINKAGE_MANAGE).get(site_id) == FULL


def _locked_referral(referral_id):
    referral = referrals_for_actor().select_for_update(of=("self",)).filter(pk=referral_id).first()
    if referral is None:
        raise PermissionDenied("Referral is not available to this user")
    return referral


# Dates and alerts


def alert_days():
    setting = LinkageSetting.objects.filter(pk=1).first()
    return setting.alert_days if setting else DEFAULT_ALERT_DAYS


def result_known_on(referral):
    """The day the client was first told the result (D65). None if never told."""
    notified_at = referral.diagnosis.notified_at if referral.diagnosis_id else None
    return timezone.localdate(notified_at) if notified_at else None


@dataclass(frozen=True)
class LinkageTiming:
    known_on: date | None
    days_to_treatment: int | None
    days_waiting: int | None
    overdue: bool


def timing(referral, threshold, today=None):
    """Days from result known to treatment, or days waiting so far for open referrals."""
    today = today or timezone.localdate()
    known_on = result_known_on(referral)
    if known_on is None:
        return LinkageTiming(None, None, None, False)
    if referral.treatment_started_on is not None:
        return LinkageTiming(known_on, (referral.treatment_started_on - known_on).days, None, False)
    waiting = (today - known_on).days
    overdue = referral.status in WAITING and waiting > threshold
    return LinkageTiming(known_on, None, waiting, overdue)


# Changes


def _event_date(value, referral):
    today = timezone.localdate()
    value = value or today
    if value > today:
        raise FollowUpError("วันที่ต้องไม่เกินวันนี้")
    known_on = result_known_on(referral)
    if known_on is not None and value < known_on:
        raise FollowUpError("วันที่ต้องไม่ก่อนวันแจ้งผล")
    return value


def change_status(referral_id, status, *, event_date=None, note=""):
    """Move a referral along. Every change is kept in referral_event."""
    with transaction.atomic():
        referral = _locked_referral(referral_id)
        if status not in allowed_next(referral.status):
            raise FollowUpError("เปลี่ยนเป็นสถานะนี้ไม่ได้จากสถานะปัจจุบัน")
        note = note.strip()
        if status in NEEDS_NOTE and not note:
            raise FollowUpError("ระบุเหตุผล")
        if status in NEEDS_FACILITY and referral.facility_id is None:
            raise FollowUpError("เลือกสถานพยาบาลปลายทางก่อน")
        if status == S.TREATMENT_STARTED and event_date is None:
            raise FollowUpError("ระบุวันเริ่มยา")
        event_date = _event_date(event_date, referral)
        ReferralEvent.objects.create(
            site_id=referral.site_id,
            referral=referral,
            from_status=referral.status,
            to_status=status,
            event_date=event_date,
            note=note,
        )
        referral.status = status
        if status == S.TREATMENT_STARTED:
            referral.treatment_started_on = event_date
        referral.save()
        return referral


def update_details(referral_id, *, facility_id, insurance_right, destination_response):
    with transaction.atomic():
        referral = _locked_referral(referral_id)
        if referral.status in CLOSED:
            raise FollowUpError("รายการนี้ปิดแล้ว")
        facility = None
        if facility_id is not None:
            facility = ReferralFacility.objects.filter(
                pk=facility_id, site_id=referral.site_id, is_active=True
            ).first()
            if facility is None:
                raise FollowUpError("สถานพยาบาลปลายทางไม่ถูกต้อง")
        if referral.status != S.PENDING and facility is None:
            raise FollowUpError("ส่งต่อแล้วต้องมีสถานพยาบาลปลายทาง")
        if insurance_right and not ChoiceOption.objects.filter(
            group=ChoiceOption.Group.INSURANCE_RIGHT, code=insurance_right, is_active=True
        ).exists():
            raise FollowUpError("สิทธิการรักษาไม่ถูกต้อง")
        referral.facility = facility
        referral.insurance_right = insurance_right
        referral.destination_response = destination_response.strip()
        referral.save()
        return referral


def assignable_staff(site_id):
    """Staff at the site whose role manages linkage only for assigned cases (LNK)."""
    roles = [
        code
        for code, granted in ROLE_PERMISSIONS.items()
        if granted.get(Perm.LINKAGE_MANAGE) == ASSIGNED
    ]
    return UserSite.objects.filter(
        site_id=site_id, role__code__in=roles, user__is_active=True
    ).select_related("user")


def assign(referral_id, user):
    """Give a Linkage worker this client at the referral's site. CNS and MD only."""
    with transaction.atomic():
        referral = _locked_referral(referral_id)
        require_site_permission(Perm.LINKAGE_MANAGE, referral.site_id)
        if not assignable_staff(referral.site_id).filter(user=user).exists():
            raise FollowUpError("มอบหมายได้เฉพาะเจ้าหน้าที่ติดตามของสาขานี้")
        return assign_client(referral.client_id, user, referral.site)


def unassign(referral_id, assignment_id):
    with transaction.atomic():
        referral = _locked_referral(referral_id)
        require_site_permission(Perm.LINKAGE_MANAGE, referral.site_id)
        assignment = ClientAssignment.objects.filter(
            pk=assignment_id, client_id=referral.client_id, site_id=referral.site_id
        ).first()
        if assignment is None:
            raise FollowUpError("ไม่พบการมอบหมายนี้")
        assignment.delete()


def assignments(referral):
    return ClientAssignment.objects.filter(
        client_id=referral.client_id, site_id=referral.site_id
    ).select_related("user")


# Configuration


def save_facility(site, *, name, is_active=True, facility=None):
    """Site admin keeps the list of destination facilities for their own site."""
    require_site_permission(Perm.SITE_SETTINGS, site.pk)
    name = name.strip()
    if not name:
        raise FollowUpError("กรอกชื่อสถานพยาบาล")
    if facility is None:
        facility = ReferralFacility(site=site)
    elif facility.site_id != site.pk:
        raise PermissionDenied("Facility belongs to another site")
    facility.name = name
    facility.is_active = is_active
    facility.save()
    return facility


def save_alert_days(days):
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")
    if not 1 <= days <= 365:
        raise FollowUpError("จำนวนวันต้องอยู่ระหว่าง 1–365")
    setting, _ = LinkageSetting.objects.get_or_create(pk=1)
    setting.alert_days = days
    setting.save()
    return setting
