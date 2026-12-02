"""Client 360 pages: the profile, Add Service, referrals and appointments (D76-D83)."""
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from client360.services import build_profile, viewable_client
from clients.services import can_reveal_pii
from core.current_site import site_required
from core.modules import available_modules
from core.permissions import FULL, Perm, site_levels
from followup import appointments, linkage
from visits.encounter import add_service
from visits.models import Visit
from visits.points import current_point
from visits.services import VisitError, open_sessions
from visits.views import visit_sources


@site_required
def client_profile(request, client_id):
    try:
        profile = build_profile(client_id, request.site)
    except PermissionDenied:
        raise Http404 from None
    context = {"profile": profile, "client": profile.client, "can_reveal": can_reveal_pii()}
    if site_levels(Perm.QUEUE_MANAGE).get(request.site.pk) == FULL:
        context.update(
            can_start_visit=True,
            sessions=open_sessions(request.site),
            default_session=current_point(request, request.site),
            sources=visit_sources(),
            first_services=available_modules(request.site.pk).order_by("sort_order", "pk"),
        )
    return render(request, "clients/detail.html", context)


@site_required
@require_POST
def client_add_service(request, client_id):
    """Add a service to the client's unfinished encounter at this site."""
    try:
        viewable_client(client_id)
    except PermissionDenied:
        raise Http404 from None
    encounter = (
        Visit.objects.filter(client_id=client_id, site=request.site)
        .exclude(status__in=Visit.FINISHED)
        .first()
    )
    if encounter is None:
        messages.error(request, "เริ่ม Visit ก่อนจึงจะเพิ่มบริการได้")
    else:
        try:
            add_service(encounter.pk, request.POST.get("module", ""))
        except VisitError as problem:
            messages.error(request, str(problem))
        except PermissionDenied:
            messages.error(request, "ไม่มีสิทธิ์เพิ่มบริการนี้ หรือสาขานี้ไม่ได้เปิดบริการนี้")
    return redirect("client_detail", client_id=client_id)


@site_required
@require_POST
def client_refer(request, client_id):
    """Refer from the profile: outside to a facility, or inside to another module (D82)."""
    destination = request.POST.get("destination", "")
    facility_id, module_code = None, ""
    if destination.startswith("facility:") and destination[9:].isdigit():
        facility_id = int(destination[9:])
    elif destination.startswith("module:"):
        module_code = destination[7:]
    elif destination:
        raise Http404
    try:
        referral = linkage.create_referral(
            client_id,
            request.site,
            reason=request.POST.get("reason", ""),
            facility_id=facility_id,
            target_module_code=module_code,
        )
    except PermissionDenied:
        raise Http404 from None
    except linkage.FollowUpError as problem:
        messages.error(request, str(problem))
        return redirect("client_detail", client_id=client_id)
    return redirect("referral_detail", referral_id=referral.pk)


@site_required
@require_POST
def client_appointment(request, client_id):
    """Make an appointment from the profile (D83)."""
    due = request.POST.get("due_date", "")
    type_id = request.POST.get("appointment_type", "")
    if not type_id.isdigit():
        raise Http404
    try:
        appointments.create_appointment(
            client_id,
            request.site,
            type_id=int(type_id),
            due_date=_parse_date(due),
            module_code=request.POST.get("module", ""),
            note=request.POST.get("note", "")[:1000],
        )
    except PermissionDenied:
        raise Http404 from None
    except linkage.FollowUpError as problem:
        messages.error(request, str(problem))
    else:
        messages.info(request, "บันทึกนัดแล้ว")
    return redirect("client_detail", client_id=client_id)


def _parse_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
