from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.current_site import site_required
from core.permissions import FULL, Perm, site_levels
from followup.models import Appointment, Referral, Treatment
from followup.services import (
    FollowUpError,
    outstanding,
    posttest_summary,
    record_notification,
    record_treatment,
)
from lab.models import ResultSet
from visits.models import Visit


def _visit_at_site(visit_id, site):
    visit = Visit.objects.filter(pk=visit_id, site=site).select_related("client").first()
    if visit is None:
        raise Http404
    return visit


def _handle_post(request, visit):
    action = request.POST.get("action")
    if action in {"notified", "not_notified"}:
        result_set = ResultSet.objects.filter(
            pk=request.POST.get("result_set", "0"), order__visit=visit
        ).first()
        if result_set is None:
            raise Http404
        record_notification(
            result_set.pk, action == "notified", request.POST.get("reason", "")[:500]
        )
    elif action == "treatment":
        diagnosis = request.POST.get("diagnosis", "")
        if diagnosis and not diagnosis.isdigit():
            raise Http404
        record_treatment(
            visit.pk,
            drug=request.POST.get("drug", "")[:200],
            dose=request.POST.get("dose", "")[:200],
            note=request.POST.get("note", "")[:1000],
            diagnosis_id=int(diagnosis) if diagnosis else None,
        )
    else:
        raise Http404


@site_required
@require_http_methods(["GET", "POST"])
def posttest(request, visit_id):
    visit = _visit_at_site(visit_id, request.site)
    summary = posttest_summary(visit)
    if request.method == "POST":
        try:
            _handle_post(request, visit)
        except FollowUpError as problem:
            messages.error(request, str(problem))
        return redirect("posttest", visit_id=visit.pk)
    unrecorded, unconfirmed = outstanding(visit)
    levels = {perm: site_levels(perm).get(visit.site_id) == FULL for perm in Perm}
    context = {
        "visit": visit,
        "summary": summary,
        "unrecorded": unrecorded,
        "unconfirmed": unconfirmed,
        "can_notify": levels[Perm.RESULT_NOTIFY],
        "can_treat": levels[Perm.TREATMENT_RECORD],
        "can_finish": levels[Perm.QUEUE_MANAGE] and visit.status == Visit.Status.POSTTEST,
        "referrals": Referral.objects.filter(visit=visit),
        "appointments": Appointment.objects.filter(visit=visit).select_related("appointment_type"),
        "treatments": Treatment.objects.filter(visit=visit).select_related("created_by"),
    }
    return render(request, "followup/posttest.html", context)
