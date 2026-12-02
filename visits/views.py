from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from clients.services import nickname_visible_ids
from core.current_site import site_required
from core.models import ChoiceOption
from core.permissions import Perm, require_site_permission
from core.modules import available_modules
from visits.encounter import module_worklist, move_step, start_service
from visits.models import ServiceRecord, ServiceSession, Visit
from visits.points import current_point, remember_point
from visits.services import (
    VisitError,
    carried_over_count,
    add_duty,
    close_session,
    duty_candidates,
    end_duty,
    move_visit,
    open_session,
    open_sessions,
    queue,
    service_points,
    session_summary,
    stale_sessions,
    start_visit,
)


def _coordinate(value):
    if not value.strip():
        return None
    try:
        return Decimal(value.strip())
    except InvalidOperation:
        raise VisitError("พิกัดต้องเป็นตัวเลข") from None


def _posted_ids(values):
    if not all(value.isdigit() for value in values):
        raise Http404
    return [int(value) for value in values]


@site_required
@require_http_methods(["GET", "POST"])
def session_list(request):
    """Open today's round with who is on duty; change the duty roster during the day."""
    site = request.site
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    if request.method == "POST":
        action = request.POST.get("action", "open")
        try:
            if action == "open":
                open_session(
                    site,
                    request.POST.get("kind", ""),
                    request.POST.get("location_name", ""),
                    _coordinate(request.POST.get("latitude", "")),
                    _coordinate(request.POST.get("longitude", "")),
                    staff_ids=_posted_ids(request.POST.getlist("staff")),
                )
            elif action in {"add_duty", "end_duty"}:
                session = open_sessions(site).filter(
                    pk=_posted_ids([request.POST.get("session", "")])[0]
                ).first()
                user_id = _posted_ids([request.POST.get("user", "")])[0]
                if session is None:
                    raise Http404
                (add_duty if action == "add_duty" else end_duty)(session.pk, user_id)
            else:
                raise Http404
        except VisitError as problem:
            messages.error(request, str(problem))
        return redirect("session_list")
    candidates = list(duty_candidates(site))
    sessions = []
    for session in open_sessions(site):
        on_duty = list(session.staff_on_duty.filter(ended_at__isnull=True).select_related("user"))
        on_ids = {duty.user_id for duty in on_duty}
        sessions.append((session, on_duty, [u for u in candidates if u.pk not in on_ids]))
    context = {
        "sessions": sessions,
        "stale": stale_sessions(site),
        "kinds": ServiceSession.Kind.choices,
        "candidates": candidates,
    }
    return render(request, "visits/sessions.html", context)


@site_required
@require_http_methods(["GET", "POST"])
def session_close(request, session_id):
    """A summary of the round first; closing needs every case dealt with (D46, D74, D90)."""
    session = ServiceSession.objects.filter(pk=session_id, site=request.site).first()
    if session is None:
        raise Http404
    if request.method == "POST":
        try:
            close_session(session)
        except VisitError as problem:
            messages.error(request, str(problem))
            return redirect("session_close", session_id=session.pk)
        messages.info(request, f"ปิดรอบ {session} แล้ว")
        return redirect("session_list")
    return render(request, "visits/session_close.html", {"summary": session_summary(session)})


@site_required
def queue_board(request):
    site = request.site
    if "point" in request.GET:
        # Choosing a point is remembered for this user (D94), then the board reloads.
        if not remember_point(request, site, request.GET["point"]):
            messages.error(request, "เลือกจุดบริการที่เปิดอยู่ของวันนี้")
        return redirect("queue_board")
    point = current_point(request, site)
    context = {
        "point": point,
        "points": service_points(site, request.user.pk),
        "carried_over": carried_over_count(site),
        "stale": stale_sessions(site),
        "columns": queue(site, point),
        "modules": available_modules(request.site.pk).order_by("sort_order", "pk"),
    }
    return render(request, "visits/queue.html", context)


@site_required
@require_POST
def visit_start(request, client_id):
    session = open_sessions(request.site).filter(pk=request.POST.get("session", "0")).first()
    if session is None:
        messages.error(request, "เลือกรอบบริการที่เปิดอยู่")
        return redirect("client_detail", client_id=client_id)
    try:
        visit = start_visit(
            client_id,
            session,
            request.POST.get("source", ""),
            request.POST.get("source_detail", "")[:100],
        )
    except VisitError as problem:
        messages.error(request, str(problem))
        return redirect("client_detail", client_id=client_id)
    module = request.POST.get("module", "")
    if module:
        # The first service, as the queue board would start it (D78).
        try:
            start_service(visit.pk, module)
        except VisitError as problem:
            messages.error(request, str(problem))
    return redirect("queue_board")


@site_required
@require_POST
def visit_move(request, visit_id):
    target = request.POST.get("to", "")
    if target not in Visit.FINISHED:
        raise Http404
    try:
        move_visit(visit_id, target, request.POST.get("pending_results_note", "")[:500])
    except Visit.DoesNotExist:
        raise Http404 from None
    except VisitError as problem:
        messages.error(request, str(problem))
    return redirect("queue_board")


def visit_sources():
    return ChoiceOption.objects.filter(group=ChoiceOption.Group.VISIT_SOURCE, is_active=True)


def _visit_at_site(visit_id, site):
    if not Visit.objects.filter(pk=visit_id, site=site).exists():
        raise Http404


@site_required
@require_POST
def service_start(request, visit_id):
    _visit_at_site(visit_id, request.site)
    try:
        start_service(visit_id, request.POST.get("module", ""))
    except VisitError as problem:
        messages.error(request, str(problem))
    return redirect("queue_board")


@site_required
@require_POST
def service_step(request, record_id):
    if not ServiceRecord.objects.filter(pk=record_id, site=request.site).exists():
        raise Http404
    try:
        move_step(record_id, request.POST.get("to", ""))
    except VisitError as problem:
        messages.error(request, str(problem))
    return redirect("queue_board")


@site_required
def module_work(request, code):
    """Service-centric entry: the work list of one module at this site (D79)."""
    try:
        module, items, episodes = module_worklist(request.site.pk, code)
    except PermissionDenied:
        raise Http404 from None
    client_ids = [item.record.client_id for item in items] + [e.client_id for e in episodes]
    context = {
        "module": module,
        "items": items,
        "episodes": episodes,
        "named": nickname_visible_ids(client_ids),
    }
    return render(request, "visits/module_work.html", context)
