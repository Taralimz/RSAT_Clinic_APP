"""REST API v1, first set (F1, D91): user and site, clients and profile, queue, sessions.

Each view is thin: it reads the request, calls the service layer (which checks
permission, site and rules, and writes the audit log), and shapes the answer.
No view reads identifying data: PII stays behind the audited reveal page.
"""
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.urls import reverse
from django.middleware.csrf import get_token
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from api.core import current_site
from client360.services import build_profile, viewable_client
from clients.forms import ClientRegistrationForm
from clients.services import (
    UnconfirmedMatches,
    clients_with_identifier,
    find_matches,
    link_existing_client,
    nickname_visible_ids,
    register_client,
    viewable_clients,
)
from core.context_processors import nav_flags
from core.current_site import SESSION_KEY, accessible_sites, get_current_site
from core.models import ChoiceOption
from core.modules import available_modules, get_spec
from core.permissions import FULL, Perm, site_levels
from visits.encounter import add_service, move_step, start_service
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
    resolve_point,
    service_points,
    session_summary,
    stale_sessions,
    start_visit,
)

# Request and response bodies are plain JSON objects; their fields are listed in
# each view and in docs/api.md.
doc = extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)


def _id(value):
    """A positive integer id from client input, or 404."""
    text = str(value or "")
    if not text.isdigit():
        raise Http404
    return int(text)


def _site_json(site):
    return {"id": site.pk, "code": site.code, "name": site.name} if site else None


# Session and user


@doc
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    """Sets the CSRF cookie so the frontend can send it back on POST."""
    return Response({"csrf_token": get_token(request)})


@doc
@api_view(["GET"])
def me(request):
    site = get_current_site(request._request)
    flags = nav_flags(site)
    flags["modules"] = [{"code": code, "name": name} for code, name in flags["modules"]]
    return Response({
        "username": request.user.get_username(),
        "full_name": request.user.get_full_name(),
        "site": _site_json(site),
        "sites": [_site_json(s) for s in accessible_sites()],
        "menu": flags,
        "dev_skip_2fa": bool(settings.DEBUG and getattr(settings, "DEV_SKIP_2FA", False)),
    })


@doc
@api_view(["POST"])
def select_site(request):
    site = accessible_sites().filter(pk=_id(request.data.get("site"))).first()
    if site is None:
        raise Http404
    request.session[SESSION_KEY] = site.pk
    return Response({"site": _site_json(site)})


@doc
@api_view(["GET"])
def options(request):
    """Active choices for one form group, such as kp or visit_source."""
    group = request.query_params.get("group", "")
    if group not in ChoiceOption.Group.values:
        raise Http404
    rows = ChoiceOption.objects.filter(group=group, is_active=True)
    return Response([{"code": o.code, "label": o.label} for o in rows])


# Clients


class ClientPages(PageNumberPagination):
    page_size = 50


@doc
@api_view(["GET", "POST"])
def clients(request):
    site = current_site(request)
    if request.method == "POST":
        return _register(request, site)
    query = request.query_params.get("q", "").strip()
    found = viewable_clients()
    if query:
        found = found.filter(Q(uic__istartswith=query) | Q(pk__in=clients_with_identifier(site, query)))
    pager = ClientPages()
    page = pager.paginate_queryset(found.order_by("-pk"), request)
    named = nickname_visible_ids([c.pk for c in page])
    return pager.get_paginated_response([
        {"id": c.pk, "uic": c.uic, "nickname": c.nickname if c.pk in named else ""} for c in page
    ])


def _register(request, site):
    """Same flow as the page: check duplicates, then staff choose same person or all different."""
    form = ClientRegistrationForm(request.data)
    if not form.is_valid():
        return Response({"detail": "ข้อมูลไม่ครบหรือไม่ถูกต้อง", "errors": form.errors}, status=400)
    identity = form.to_identity()
    same = request.data.get("same_client")
    if same:
        client = link_existing_client(identity, _id(same), site)
        return Response({"id": client.pk, "uic": client.uic}, status=201)
    distinct = [_id(v) for v in request.data.get("distinct", [])]
    if not request.data.get("confirm_distinct"):
        matches = find_matches(identity)
        if matches:
            return _matches_response(matches)
    try:
        client = register_client(identity, site, distinct_from=distinct)
    except UnconfirmedMatches:
        return _matches_response(find_matches(identity))
    return Response({"id": client.pk, "uic": client.uic}, status=201)


def _matches_response(matches):
    return Response({
        "detail": "พบเคสที่อาจซ้ำ ตรวจกับผู้รับบริการก่อนเลือก",
        "code": "possible_duplicates",
        "matches": [
            {"id": m.client_id, "uic": m.uic, "nickname": m.nickname, "home_site": m.home_site_name}
            for m in matches
        ],
    }, status=409)


def _badge(code, label):
    return {"code": code, "label": label}


def _steps(record):
    """Where a service record is in its module's steps, for progress displays."""
    spec = get_spec(record.module.code)
    steps = [{"code": code, "label": label} for code, label in (spec.steps if spec else ())]
    label = spec.step_label(record.step) if spec and record.step else ""
    return {"step": record.step, "step_label": label, "steps": steps}


def _services_today(encounter):
    """Each service of the open visit with its step and the page for that step."""
    rows = []
    for record in ServiceRecord.objects.filter(encounter=encounter).exclude(
        status=ServiceRecord.Status.CANCELLED
    ).select_related("module"):
        spec = get_spec(record.module.code)
        link = None
        if spec and record.status == ServiceRecord.Status.IN_PROGRESS and record.step in spec.step_links:
            link_label, url_name = spec.step_links[record.step]
            link = {"label": link_label, "url": reverse(url_name, args=[encounter.pk])}
        rows.append({
            "record": record.pk, "module": {"code": record.module.code, "name": record.module.name},
            **_badge(record.status, record.get_status_display()), **_steps(record), "link": link,
        })
    return rows


@extend_schema(operation_id="client_profile")
@doc
@api_view(["GET"])
def client_profile(request, client_id):
    site = current_site(request)
    try:
        p = build_profile(client_id, site)
    except PermissionDenied:
        raise Http404 from None
    can_start = site_levels(Perm.QUEUE_MANAGE).get(site.pk) == FULL
    data = {
        "client": {"id": p.client.pk, "uic": p.client.uic, "nickname": p.nickname},
        "insurance": {"label": p.insurance_label, "code": p.client.insurance_right,
                      "can_edit": p.can_edit_insurance,
                      "choices": [{"code": r.code, "label": r.label} for r in p.rights]},
        "identifiers": [{"code": c, "label": label, "recorded": rec} for c, label, rec in p.identifiers],
        "can_edit_identifiers": p.can_edit_identifiers,
        "alerts": [{"text": a.text, "url": a.url} for a in p.alerts],
        "unfinished": p.unfinished and {
            "id": p.unfinished.pk, **_badge(p.unfinished.status, p.unfinished.get_status_display())
        },
        "addable_modules": [{"code": m.code, "name": m.name} for m in p.addable_modules],
        "services_today": _services_today(p.unfinished) if p.unfinished else [],
        "sections": [{
            "module": {"code": s.module.code, "name": s.module.name},
            "lines": [{"label": label, "value": value} for label, value in s.panel.lines],
            "links": [{"label": label, "url": url} for label, url in s.panel.links],
        } for s in p.sections],
        "episodes": [{
            "id": e.pk, "module": e.module.name, **_badge(e.status, e.get_status_display()),
            "started_on": e.started_on, "ended_on": e.ended_on, "end_reason": e.end_reason,
        } for e in p.active_episodes + p.ended_episodes],
        "timeline": [{"at": t.at, "title": t.title, "detail": t.detail, "url": t.url} for t in p.timeline],
        "appointments": None if p.appointments is None else [{
            "id": a.pk, "due_date": a.due_date, "type": a.appointment_type.name,
            "module": a.module.name if a.module_id else "", **_badge(a.status, a.get_status_display()),
        } for a in p.appointments],
        "referrals": None if p.referrals is None else [{
            "id": r.pk, "reason": r.reason,
            "destination": (f"{r.target_module.name} (ภายใน)" if r.target_module_id
                            else (r.facility.name if r.facility_id else "ภายนอก")),
            **_badge(r.status, r.get_status_display()),
        } for r in p.referrals],
        "can_refer": p.can_refer,
        "start_visit": None,
    }
    if can_start and p.unfinished is None:
        point = current_point(request._request, site)
        data["start_visit"] = {
            "sessions": [{"id": s.pk, "label": s.point_name} for s in open_sessions(site)],
            "default_session": point.pk if point else None,
            "sources": [{"code": o.code, "label": o.label} for o in ChoiceOption.objects.filter(
                group=ChoiceOption.Group.VISIT_SOURCE, is_active=True)],
            "modules": [{"code": m.code, "name": m.name}
                        for m in available_modules(site.pk).order_by("sort_order", "pk")],
        }
    return Response(data)


@doc
@api_view(["POST"])
def client_start_visit(request, client_id):
    site = current_site(request)
    session = open_sessions(site).filter(pk=_id(request.data.get("session"))).first()
    if session is None:
        raise VisitError("เลือกรอบบริการที่เปิดอยู่ของวันนี้")
    visit = start_visit(
        client_id, session, request.data.get("source", ""), str(request.data.get("source_detail", ""))[:100]
    )
    module = request.data.get("module", "")
    if module:
        start_service(visit.pk, module)
    return Response({"visit": visit.pk}, status=201)


@doc
@api_view(["POST"])
def client_add_service(request, client_id):
    site = current_site(request)
    try:
        viewable_client(client_id)
    except PermissionDenied:
        raise Http404 from None
    encounter = (
        Visit.objects.filter(client_id=client_id, site=site).exclude(status__in=Visit.FINISHED).first()
    )
    if encounter is None:
        raise VisitError("เริ่ม Visit ก่อนจึงจะเพิ่มบริการได้")
    record = add_service(encounter.pk, request.data.get("module", ""))
    return Response({"service_record": record.pk, "step": record.step}, status=201)


# Queue


@doc
@api_view(["GET"])
def queue_board(request):
    """The board of one service point, or of all (?point=all). Without ?point the
    point the user chose or is on duty at (D94)."""
    site = current_site(request)
    asked = request.query_params.get("point")
    point = resolve_point(site, request.user.pk, asked) if asked else current_point(request._request, site)
    columns = queue(site, point)
    return Response({
        "point": point.pk if point else None,
        "points": [{
            "id": p.session.pk, "label": p.session.point_name, "kind": p.session.kind,
            "unfinished": p.unfinished, "on_duty": p.on_duty, "mine": p.mine,
            "opened_at": p.session.created_at,
        } for p in service_points(site, request.user.pk)],
        "carried_over": carried_over_count(site),
        "stale_sessions": [{"id": s.pk, "label": str(s)} for s in stale_sessions(site)],
        "modules": [{"code": m.code, "name": m.name}
                    for m in available_modules(site.pk).order_by("sort_order", "pk")],
        "columns": [{
            "key": c.key, "title": c.title, "group": c.group,
            "entries": [{
                "visit": e.visit.pk, "client": e.visit.client_id, "uic": e.visit.client.uic,
                "nickname": e.nickname, "entered_at": e.entered_at,
                "record": e.record.pk if e.record else None,
                **(_steps(e.record) if e.record else {"step": "", "step_label": "", "steps": []}),
                "next_step": e.next_step, "next_label": e.next_label,
                "link": {"label": e.link_label, "url": e.link_url} if e.link_url else None,
                "can_finish": e.can_finish,
            } for e in c.entries],
        } for c in columns],
    })


@doc
@api_view(["POST"])
def visit_start_service(request, visit_id):
    site = current_site(request)
    if not Visit.objects.filter(pk=visit_id, site=site).exists():
        raise Http404
    record = start_service(visit_id, request.data.get("module", ""))
    return Response({"service_record": record.pk, "step": record.step}, status=201)


@doc
@api_view(["POST"])
def visit_move(request, visit_id):
    site = current_site(request)
    if not Visit.objects.filter(pk=visit_id, site=site).exists():
        raise Http404
    target = request.data.get("to", "")
    if target not in Visit.FINISHED:
        raise Http404
    visit = move_visit(visit_id, target, str(request.data.get("pending_results_note", ""))[:500])
    return Response({"visit": visit.pk, "status": visit.status})


@doc
@api_view(["POST"])
def record_step(request, record_id):
    site = current_site(request)
    if not ServiceRecord.objects.filter(pk=record_id, site=site).exists():
        raise Http404
    record = move_step(record_id, request.data.get("to", ""))
    return Response({"service_record": record.pk, "step": record.step})


@doc
@api_view(["POST"])
def queue_point(request):
    """Remember which point the user works at: a round id open today, or "all"."""
    site = current_site(request)
    value = request.data.get("point")
    if not remember_point(request._request, site, value):
        raise VisitError("เลือกจุดบริการที่เปิดอยู่ของวันนี้")
    point = current_point(request._request, site)
    return Response({"point": point.pk if point else None})


# Sessions


def _duty_json(duty):
    return {"user": duty.user_id, "username": duty.user.username,
            "started_at": duty.started_at, "ended_at": duty.ended_at}


@doc
@api_view(["GET", "POST"])
def sessions(request):
    site = current_site(request)
    if request.method == "POST":
        lat, lng = request.data.get("latitude"), request.data.get("longitude")
        session = open_session(
            site,
            request.data.get("kind", ""),
            str(request.data.get("location_name", "")),
            _decimal(lat),
            _decimal(lng),
            staff_ids=[_id(v) for v in request.data.get("staff", [])],
        )
        return Response({"id": session.pk, "label": str(session)}, status=201)
    rows = []
    queued = {p.session.pk: p.unfinished for p in service_points(site, request.user.pk)}
    for session in open_sessions(site):
        on_duty = session.staff_on_duty.filter(ended_at__isnull=True).select_related("user")
        rows.append({"id": session.pk, "label": session.point_name, "kind": session.kind,
                     "unfinished": queued.get(session.pk, 0),
                     "location_name": session.location_name, "opened_at": session.created_at,
                     "staff": [_duty_json(d) for d in on_duty]})
    return Response({
        "sessions": rows,
        "stale_sessions": [{"id": s.pk, "label": str(s)} for s in stale_sessions(site)],
        "kinds": [{"code": v, "label": label} for v, label in ServiceSession.Kind.choices],
        "staff_candidates": [{"id": u.pk, "username": u.username} for u in duty_candidates(site)],
    })


def _decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise VisitError("พิกัดต้องเป็นตัวเลข") from None


def _session_at_site(request, session_id):
    session = ServiceSession.objects.filter(pk=session_id, site=current_site(request)).first()
    if session is None:
        raise Http404
    return session


@doc
@api_view(["GET"])
def session_close_summary(request, session_id):
    summary = session_summary(_session_at_site(request, session_id))
    return Response({
        "session": {"id": summary.session.pk, "label": str(summary.session),
                    "open": summary.session.is_open},
        "counts": [{"label": label, "count": n} for label, n in summary.counts],
        "blocking": [{"visit": v.pk, "client": v.client_id, "uic": v.client.uic,
                      **_badge(v.status, v.get_status_display())} for v in summary.blocking],
        "waiting_results": summary.waiting_results,
        "staff": [_duty_json(d) for d in summary.staff],
    })


@doc
@api_view(["POST"])
def session_close(request, session_id):
    session = close_session(_session_at_site(request, session_id))
    return Response({"id": session.pk, "closed_at": session.closed_at})


@doc
@api_view(["POST"])
def session_duty(request, session_id):
    session = _session_at_site(request, session_id)
    user_id = _id(request.data.get("user"))
    action = request.data.get("action")
    if action == "add":
        duty = add_duty(session.pk, user_id)
    elif action == "end":
        duty = end_duty(session.pk, user_id)
    else:
        raise Http404
    return Response({"user": duty.user_id, "started_at": duty.started_at, "ended_at": duty.ended_at})

