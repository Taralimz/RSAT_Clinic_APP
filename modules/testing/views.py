"""Testing module pages: Pre-test and Post-test."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.current_site import site_required
from core.permissions import FULL, Perm, require_site_permission, site_levels
from followup.models import Appointment, Referral, Treatment
from followup.services import FollowUpError, record_treatment
from lab.models import LabOrder, ResultSet
from modules.testing.forms import PretestForm
from modules.testing.notification import outstanding, posttest_summary, record_notification
from modules.testing.flow import POSTTEST, PRETEST
from modules.testing.pretest import at_step, save_pretest, testing_record
from visits.models import RiskAssessment, Visit
from visits.services import VisitError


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
        "editable": at_step(testing_record(visit), PRETEST),
    }
    return render(request, "testing/pretest.html", context)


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
        "can_link": levels[Perm.LINKAGE_MANAGE],
        "can_finish": levels[Perm.QUEUE_MANAGE] and at_step(testing_record(visit), POSTTEST),
        "referrals": Referral.objects.filter(visit=visit),
        "appointments": Appointment.objects.filter(visit=visit).select_related("appointment_type"),
        "treatments": Treatment.objects.filter(visit=visit).select_related("created_by"),
    }
    return render(request, "testing/posttest.html", context)
