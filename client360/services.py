"""Client 360: one profile built from the registry, the encounter engine, shared
services and each module's own panel (docs/architecture.md section 8).

Everything here is limited to the site the viewer is working at (D76). Module
panels and timelines come only from modules the viewer may see (D77): the module
is never called for anyone else, so nothing is fetched and then hidden.
"""
from dataclasses import dataclass, field
from datetime import datetime, time

from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from clients.services import (
    can_edit_insurance_right,
    identifier_kinds_at,
    nickname_visible_ids,
    viewable_clients,
)
from core.context import site_scope
from core.models import ChoiceOption
from core.modules import (
    Alert,
    TimelineItem,
    available_modules,
    get_spec,
    usable_modules,
    viewable_modules,
)
from core.permissions import FULL, Perm, site_levels
from followup import linkage
from followup.appointments import appointments_for_actor
from followup.models import Appointment, AppointmentType, ReferralFacility
from visits.models import ServiceEpisode, ServiceRecord, Visit

TIMELINE_LIMIT = 50


@dataclass
class ModuleSection:
    module: object
    panel: object


@dataclass
class Profile:
    client: object
    nickname: str
    alerts: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    active_episodes: list = field(default_factory=list)
    ended_episodes: list = field(default_factory=list)
    timeline: list = field(default_factory=list)
    appointments: list | None = None
    referrals: list | None = None
    unfinished: object = None
    addable_modules: list = field(default_factory=list)
    insurance_label: str = ""
    rights: list = field(default_factory=list)
    identifiers: list = field(default_factory=list)  # [(code, label, recorded)]
    can_edit_insurance: bool = False
    can_edit_identifiers: bool = False
    can_refer: bool = False
    refer_facilities: list = field(default_factory=list)
    refer_modules: list = field(default_factory=list)
    appointment_types: list = field(default_factory=list)
    appointment_modules: list = field(default_factory=list)


def _start_of(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def viewable_client(client_id):
    """The client if the actor may open their profile, otherwise PermissionDenied."""
    client = viewable_clients().filter(pk=client_id).first()
    if client is None:
        raise PermissionDenied("Client is not available to this user")
    return client


def build_profile(client_id, site):
    client = viewable_client(client_id)
    profile = Profile(
        client=client,
        nickname=client.nickname if client.pk in nickname_visible_ids([client.pk]) else "",
    )
    with site_scope({site.pk}):
        modules = viewable_modules(site.pk, client.pk)
        module_ids = {module.pk for module in modules}
        _module_sections(profile, client, site, modules)
        _episodes(profile, client, site, module_ids)
        _encounters(profile, client, site, module_ids)
        _appointments(profile, client, site)
        _referrals(profile, client, site)
        profile.unfinished = (
            Visit.objects.filter(client=client, site=site)
            .exclude(status__in=Visit.FINISHED)
            .first()
        )
        if profile.unfinished is not None:
            started = set(
                ServiceRecord.objects.filter(encounter=profile.unfinished)
                .exclude(status=ServiceRecord.Status.CANCELLED)
                .values_list("module_id", flat=True)
            )
            profile.addable_modules = [
                module for module in usable_modules(site.pk) if module.pk not in started
            ]
    _client_data(profile, client, site)
    profile.timeline.sort(key=lambda item: item.at, reverse=True)
    profile.timeline = profile.timeline[:TIMELINE_LIMIT]
    return profile


def _client_data(profile, client, site):
    """Insurance right (one per person) and which identifiers this site has issued."""
    rights = ChoiceOption.objects.filter(group=ChoiceOption.Group.INSURANCE_RIGHT)
    profile.insurance_label = dict(rights.values_list("code", "label")).get(
        client.insurance_right, ""
    )
    profile.can_edit_insurance = can_edit_insurance_right(site.pk)
    if profile.can_edit_insurance:
        profile.rights = list(rights.filter(is_active=True))
    recorded = identifier_kinds_at(client.pk, site)
    profile.identifiers = [
        (option.code, option.label, option.code in recorded)
        for option in ChoiceOption.objects.filter(
            group=ChoiceOption.Group.CLIENT_IDENTIFIER, is_active=True
        )
    ]
    profile.can_edit_identifiers = site_levels(Perm.CLIENT_EDIT).get(site.pk) is not None


def _module_sections(profile, client, site, modules):
    for module in modules:
        spec = get_spec(module.code)
        if spec.panel is not None:
            panel = spec.panel(client, site.pk)
            if panel is not None:
                profile.sections.append(ModuleSection(module, panel))
                profile.alerts.extend(panel.alerts)
        if spec.timeline is not None:
            profile.timeline.extend(spec.timeline(client, site.pk))


def _episodes(profile, client, site, module_ids):
    episodes = ServiceEpisode.objects.filter(
        client=client, site=site, module_id__in=module_ids
    ).select_related("module")
    for episode in episodes:
        if episode.status == ServiceEpisode.Status.ACTIVE:
            profile.active_episodes.append(episode)
        else:
            profile.ended_episodes.append(episode)


def _encounters(profile, client, site, module_ids):
    """Encounters at this site. Services are listed only for modules the viewer sees."""
    visits = Visit.objects.filter(client=client, site=site).order_by("-created_at")[:TIMELINE_LIMIT]
    records = {}
    for record in ServiceRecord.objects.filter(
        encounter__in=visits, module_id__in=module_ids
    ).select_related("module"):
        records.setdefault(record.encounter_id, []).append(record)
    for visit in visits:
        services = []
        for record in records.get(visit.pk, []):
            spec = get_spec(record.module.code)
            state = record.get_status_display()
            if record.status == ServiceRecord.Status.IN_PROGRESS and record.step and spec:
                state = spec.step_label(record.step)
            services.append(f"{record.module.name} ({state})")
        profile.timeline.append(
            TimelineItem(
                at=visit.created_at,
                title=f"Visit: {visit.get_status_display()}",
                detail=", ".join(services),
            )
        )


def _appointments(profile, client, site):
    if site_levels(Perm.APPOINTMENT_MANAGE).get(site.pk) is None:
        return
    appointments = list(
        appointments_for_actor()
        .filter(client=client, site=site)
        .select_related("appointment_type", "module")
        .order_by("-due_date", "-pk")
    )
    profile.appointments = appointments
    profile.appointment_types = list(AppointmentType.objects.filter(is_active=True))
    profile.appointment_modules = list(available_modules(site.pk).order_by("sort_order", "pk"))
    today = timezone.localdate()
    for appointment in appointments:
        profile.timeline.append(
            TimelineItem(
                at=_start_of(appointment.due_date),
                title=f"นัด: {appointment.appointment_type.name}",
                detail=appointment.get_status_display(),
            )
        )
        if (appointment.status == Appointment.Status.MISSED and not appointment.rescheduled_to_id) or (
            appointment.status == Appointment.Status.SCHEDULED and appointment.due_date < today
        ):
            profile.alerts.append(
                Alert(
                    f"ขาดนัด {appointment.appointment_type.name} วันที่ {appointment.due_date:%d/%m/%Y}",
                    reverse("appointment_detail", args=[appointment.pk]),
                )
            )


def _referrals(profile, client, site):
    if site_levels(Perm.LINKAGE_MANAGE).get(site.pk) is None:
        return
    referrals = list(
        linkage.referrals_for_actor()
        .filter(client=client, site=site)
        .select_related("diagnosis", "facility", "target_module")
        .order_by("-created_at")
    )
    profile.referrals = referrals
    if site_levels(Perm.LINKAGE_MANAGE).get(site.pk) == FULL:
        profile.can_refer = True
        profile.refer_facilities = list(
            ReferralFacility.objects.filter(site=site, is_active=True).order_by("name")
        )
        profile.refer_modules = list(available_modules(site.pk).order_by("sort_order", "pk"))
    threshold = linkage.alert_days()
    for referral in referrals:
        url = reverse("referral_detail", args=[referral.pk])
        profile.timeline.append(
            TimelineItem(
                at=referral.created_at,
                title=f"ส่งต่อ: {referral.reason}",
                detail=referral.get_status_display(),
                url=url,
            )
        )
        timing = linkage.timing(referral, threshold)
        if timing.overdue:
            profile.alerts.append(
                Alert(f"ส่งต่อยังไม่เริ่มยา {timing.days_waiting} วัน เกินเกณฑ์ {threshold} วัน", url)
            )
