from datetime import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core import audit
from core.current_site import site_required
from core.models import ChoiceOption
from core.permissions import FULL, Perm, require_site_permission, site_levels
from lab.models import Assay, LabOrder, ResultSet, Specimen
from lab.workflow import (
    LabError,
    ReportedValue,
    collecting_records,
    confirm_results,
    confirmed_results,
    preview,
    record_specimen,
    reject_results,
    report_results,
)
from visits.models import ServiceRecord, Visit

PRINT_SLIP = "print_result_slip"


def _has(perm, site):
    return site_levels(perm).get(site.pk) == FULL


def _require_lab_access(site):
    if not (_has(Perm.LAB_REPORT, site) or _has(Perm.LAB_CONFIRM, site)):
        raise PermissionDenied("Missing permission: lab")


@site_required
def worklist(request):
    """Lab staff see UIC and specimen numbers only, never names."""
    site = request.site
    _require_lab_access(site)
    context = {
        "to_collect": Visit.objects.filter(
            site=site,
            pk__in=ServiceRecord.objects.filter(collecting_records()).values("encounter_id"),
        )
        .select_related("client")
        .order_by("pk"),
        "to_report": LabOrder.objects.filter(
            site=site, status=LabOrder.Status.ORDERED, specimen__isnull=False
        ).select_related("visit__client", "test_type", "specimen"),
        "to_review": ResultSet.objects.filter(site=site, status=ResultSet.Status.REPORTED)
        .select_related("order__visit__client", "order__test_type", "order__specimen", "reported_by"),
        "confirmed": LabOrder.objects.filter(site=site, status=LabOrder.Status.CONFIRMED)
        .select_related("visit__client", "test_type", "specimen")
        .order_by("-pk")[:30],
    }
    return render(request, "lab/worklist.html", context)


def _visit_at_site(visit_id, site):
    visit = Visit.objects.filter(pk=visit_id, site=site).select_related("client").first()
    if visit is None:
        raise Http404
    return visit


def _parse_time(value):
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise LabError("เวลาเก็บไม่ถูกต้อง") from None
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


@site_required
@require_http_methods(["GET", "POST"])
def specimen_new(request, visit_id):
    visit = _visit_at_site(visit_id, request.site)
    require_site_permission(Perm.LAB_REPORT, visit.site_id)
    if request.method == "POST":
        try:
            specimen = record_specimen(
                visit.pk,
                request.POST.get("method", ""),
                _parse_time(request.POST.get("collected_at", "")),
            )
        except LabError as problem:
            messages.error(request, str(problem))
        else:
            return redirect("specimen_label", specimen_id=specimen.pk)
    context = {
        "visit": visit,
        "orders": LabOrder.objects.filter(visit=visit).select_related("test_type", "specimen"),
        "methods": ChoiceOption.objects.filter(
            group=ChoiceOption.Group.SPECIMEN_METHOD, is_active=True
        ),
        "now": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
    }
    return render(request, "lab/specimen_new.html", context)


@site_required
def specimen_label(request, specimen_id):
    specimen = Specimen.objects.filter(pk=specimen_id, site=request.site).select_related(
        "visit__client"
    ).first()
    if specimen is None:
        raise Http404
    _require_lab_access(request.site)
    return render(request, "lab/specimen_label.html", {"specimen": specimen})


def _reported_values(request, assays):
    values = []
    for assay in assays:
        raw = request.POST.get(f"value_{assay.pk}", "").strip()
        if not raw:
            continue
        kit = request.POST.get(f"kit_{assay.pk}", "")
        if kit and not kit.isdigit():
            raise Http404
        values.append(ReportedValue(assay.pk, int(kit) if kit else None, raw))
    return values


@site_required
@require_http_methods(["GET", "POST"])
def order_report(request, order_id):
    order = LabOrder.objects.filter(pk=order_id, site=request.site).select_related(
        "visit__client", "test_type", "specimen"
    ).first()
    if order is None:
        raise Http404
    require_site_permission(Perm.LAB_REPORT, order.site_id)
    assays = list(Assay.objects.filter(test_type=order.test_type, is_active=True))
    if request.method == "POST":
        try:
            report_results(
                order.pk,
                _reported_values(request, assays),
                request.POST.get("correction_reason", ""),
            )
        except LabError as problem:
            messages.error(request, str(problem))
        else:
            messages.info(request, "รายงานผลแล้ว รอผู้ยืนยันอีกคน")
            return redirect("lab_worklist")
    today = timezone.localdate()
    rows = [
        (
            assay,
            assay.options.filter(is_active=True),
            assay.kits.filter(is_active=True, expiry_date__gte=today),
        )
        for assay in assays
    ]
    context = {
        "order": order,
        "rows": rows,
        "correcting": order.status == LabOrder.Status.CONFIRMED,
    }
    return render(request, "lab/report.html", context)


@site_required
@require_http_methods(["GET", "POST"])
def result_review(request, result_set_id):
    result_set = ResultSet.objects.filter(pk=result_set_id, site=request.site).select_related(
        "order__visit__client", "order__test_type", "order__specimen", "reported_by"
    ).first()
    if result_set is None:
        raise Http404
    require_site_permission(Perm.LAB_CONFIRM, result_set.site_id)
    if request.method == "POST":
        try:
            if request.POST.get("action") == "confirm":
                confirm_results(result_set.pk)
                messages.info(request, "ยืนยันผลแล้ว")
            else:
                reject_results(result_set.pk, request.POST.get("note", ""))
                messages.info(request, "ส่งกลับให้ผู้รายงานแล้ว")
        except LabError as problem:
            messages.error(request, str(problem))
            return redirect("result_review", result_set_id=result_set.pk)
        return redirect("lab_worklist")
    interpreted, problem = preview(result_set)
    context = {
        "result_set": result_set,
        "values": result_set.values.select_related("assay", "kit"),
        "interpreted": interpreted,
        "problem": problem,
        "is_reporter": result_set.reported_by_id == request.user.pk,
    }
    return render(request, "lab/review.html", context)


@site_required
def visit_results(request, visit_id):
    """Confirmed results only. Unconfirmed results never reach counselors."""
    visit = _visit_at_site(visit_id, request.site)
    results = confirmed_results(visit)
    return render(request, "lab/visit_results.html", {"visit": visit, "results": results})


@never_cache
@site_required
def result_slip(request, visit_id):
    """Printable slip without name or ID number, watermarked with printer and time."""
    visit = _visit_at_site(visit_id, request.site)
    results = confirmed_results(visit)
    audit.log_access(visit, action=PRINT_SLIP)
    context = {"visit": visit, "results": results, "printed_at": timezone.localtime()}
    return render(request, "lab/slip.html", context)
