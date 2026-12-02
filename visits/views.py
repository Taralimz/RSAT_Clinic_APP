from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from core.current_site import site_required
from core.models import ChoiceOption
from core.permissions import Perm, require_site_permission
from lab.models import LabOrder
from visits.forms import PretestForm
from visits.models import RiskAssessment, ServiceSession, Visit
from visits.pretest import save_pretest
from visits.services import (
    VisitError,
    close_session,
    move_visit,
    open_session,
    open_sessions,
    queue,
    start_visit,
)


def _coordinate(value):
    if not value.strip():
        return None
    try:
        return Decimal(value.strip())
    except InvalidOperation:
        raise VisitError("พิกัดต้องเป็นตัวเลข") from None


@site_required
@require_http_methods(["GET", "POST"])
def session_list(request):
    site = request.site
    require_site_permission(Perm.QUEUE_MANAGE, site.pk)
    if request.method == "POST":
        try:
            open_session(
                site,
                request.POST.get("kind", ""),
                request.POST.get("location_name", ""),
                _coordinate(request.POST.get("latitude", "")),
                _coordinate(request.POST.get("longitude", "")),
            )
        except VisitError as problem:
            messages.error(request, str(problem))
        return redirect("session_list")
    context = {"sessions": open_sessions(site), "kinds": ServiceSession.Kind.choices}
    return render(request, "visits/sessions.html", context)


@site_required
@require_POST
def session_close(request, session_id):
    session = ServiceSession.objects.filter(pk=session_id, site=request.site).first()
    if session is None:
        raise Http404
    try:
        close_session(session)
    except VisitError as problem:
        messages.error(request, str(problem))
    return redirect("session_list")


@site_required
def queue_board(request):
    context = {"columns": queue(request.site), "statuses": dict(Visit.Status.choices)}
    return render(request, "visits/queue.html", context)


@site_required
@require_POST
def visit_start(request, client_id):
    session = open_sessions(request.site).filter(pk=request.POST.get("session", "0")).first()
    if session is None:
        messages.error(request, "เลือกรอบบริการที่เปิดอยู่")
        return redirect("client_detail", client_id=client_id)
    try:
        start_visit(
            client_id,
            session,
            request.POST.get("source", ""),
            request.POST.get("source_detail", "")[:100],
        )
    except VisitError as problem:
        messages.error(request, str(problem))
        return redirect("client_detail", client_id=client_id)
    return redirect("queue_board")


@site_required
@require_POST
def visit_move(request, visit_id):
    target = request.POST.get("to", "")
    if target not in Visit.Status.values:
        raise Http404
    try:
        move_visit(visit_id, target, request.POST.get("pending_results_note", "")[:500])
    except Visit.DoesNotExist:
        raise Http404 from None
    except VisitError as problem:
        messages.error(request, str(problem))
    return redirect("queue_board")


@site_required
@require_http_methods(["GET", "POST"])
def pretest(request, visit_id):
    visit = Visit.objects.filter(pk=visit_id, site=request.site).select_related("client").first()
    if visit is None:
        raise Http404
    require_site_permission(Perm.COUNSELING_RECORD, visit.site_id)
    assessment = RiskAssessment.objects.filter(visit=visit).first()
    initial = {
        "kp": visit.kp,
        "last_risk_date": assessment.last_risk_date if assessment else None,
        "tests": [order.test_type_id for order in LabOrder.objects.filter(visit=visit)],
    }
    form = PretestForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            assessment = save_pretest(
                visit.pk,
                last_risk_date=form.cleaned_data["last_risk_date"],
                kp=form.cleaned_data["kp"],
                test_type_ids=[test.pk for test in form.cleaned_data["tests"]],
            )
        except VisitError as problem:
            messages.error(request, str(problem))
        else:
            messages.info(request, "บันทึก Pre-test แล้ว")
            return redirect("pretest", visit_id=visit.pk)
    context = {
        "visit": visit,
        "form": form,
        "assessment": assessment,
        "in_window": bool(
            assessment
            and assessment.window_end_date
            and assessment.window_end_date > timezone.localdate()
        ),
        "editable": visit.status == Visit.Status.PRETEST,
    }
    return render(request, "visits/pretest.html", context)


def visit_sources():
    return ChoiceOption.objects.filter(group=ChoiceOption.Group.VISIT_SOURCE, is_active=True)
