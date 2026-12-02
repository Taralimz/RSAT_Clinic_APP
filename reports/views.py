"""Report pages (R5): indicators, CSV export, case list and the daily dashboard."""
from datetime import date

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from core import audit
from core.current_site import site_required
from core.models import ChoiceOption, Site
from core.permissions import Perm
from reports import dashboard, indicators
from reports.models import ResultClass

EXPORT = "export_report"
VIEW_CASES = "view_case_list"


def _record_per_site(action, model_label, sites, detail):
    """One entry per site covered, so each site admin sees access to their site's data."""
    for site_id in sorted(sites):
        audit.record(action, model_label=model_label, object_pk="-", site_id=site_id, detail=detail)


def _date(value, default):
    try:
        return date.fromisoformat(value) if value else default
    except ValueError:
        return default


def _query(request, permission=Perm.REPORT_VIEW):
    """Dates and sites from the query string, checked against the user's report sites."""
    today = timezone.localdate()
    start = _date(request.GET.get("start", ""), today.replace(day=1))
    end = _date(request.GET.get("end", ""), today)
    if end < start:
        start, end = end, start
    raw = request.GET.getlist("site")
    if not all(value.isdigit() for value in raw):
        raise Http404
    sites = indicators.allowed_sites({int(value) for value in raw}, permission)
    return start, end, sites


@site_required
def report(request):
    start, end, sites = _query(request)
    context = {
        "summary": indicators.summary(sites, start, end),
        "start": start,
        "end": end,
        "selected": sites,
        "sites": Site.objects.filter(pk__in=indicators.report_sites()).order_by("code"),
        "can_list_cases": bool(_case_sites()),
        "hiv_group": indicators.HIV_GROUP,
    }
    return render(request, "reports/report.html", context)


def _case_sites():
    try:
        return indicators.report_sites(Perm.REPORT_CASE_LIST)
    except PermissionDenied:
        return set()


@never_cache
@site_required
def report_csv(request):
    start, end, sites = _query(request)
    result = indicators.summary(sites, start, end)
    _record_per_site(
        EXPORT,
        "reports.Summary",
        sites,
        f"{start:%Y-%m-%d}..{end:%Y-%m-%d} sites={','.join(result.site_codes)}",
    )
    response = HttpResponse(indicators.to_csv(result), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="report-{start:%Y%m%d}-{end:%Y%m%d}.csv"'
    return response


@never_cache
@site_required
def case_list(request):
    """Cases behind one number, by reference code only (D36). Every view is logged."""
    start, end, sites = _query(request, Perm.REPORT_CASE_LIST)
    group = request.GET.get("group", "")
    category = request.GET.get("category", "")
    if not ChoiceOption.objects.filter(
        group=ChoiceOption.Group.REPORT_TEST_GROUP, code=group
    ).exists() or category not in {"", *ResultClass.Category.values}:
        raise Http404
    cases = indicators.case_list(sites, start, end, group, category)
    _record_per_site(
        VIEW_CASES,
        "reports.Case",
        sites,
        f"{group}/{category or 'all'} {start:%Y-%m-%d}..{end:%Y-%m-%d} rows={len(cases)}",
    )
    context = {"cases": cases, "group": group, "category": category, "start": start, "end": end}
    return render(request, "reports/cases.html", context)


@site_required
def today(request):
    return render(request, "reports/today.html", {"today": dashboard.today(request.site)})
