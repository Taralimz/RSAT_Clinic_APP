from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from clients.services import nickname_visible_ids
from core.current_site import site_required
from core.models import ChoiceOption, User
from core.permissions import FULL, Perm, site_levels
from followup import linkage
from followup.models import Appointment, Referral, ReferralFacility, Treatment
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
        "can_link": levels[Perm.LINKAGE_MANAGE],
        "can_finish": levels[Perm.QUEUE_MANAGE] and visit.status == Visit.Status.POSTTEST,
        "referrals": Referral.objects.filter(visit=visit),
        "appointments": Appointment.objects.filter(visit=visit).select_related("appointment_type"),
        "treatments": Treatment.objects.filter(visit=visit).select_related("created_by"),
    }
    return render(request, "followup/posttest.html", context)


# M6 referral and linkage

LIST_FILTERS = {
    "open": ("ยังไม่จบ", lambda rows: [r for r in rows if r[0].status in linkage.WAITING]),
    "overdue": ("เกินเกณฑ์", lambda rows: [r for r in rows if r[1].overdue]),
    "all": ("ทั้งหมด", lambda rows: rows),
}


def _require_linkage_at(site):
    if site.pk not in site_levels(Perm.LINKAGE_MANAGE):
        raise PermissionDenied("Missing permission: linkage.manage")


@site_required
def referral_list(request):
    _require_linkage_at(request.site)
    shown = request.GET.get("show", "open")
    if shown not in LIST_FILTERS:
        shown = "open"
    referrals = list(
        linkage.referrals_for_actor()
        .filter(site=request.site)
        .select_related("client", "diagnosis", "facility")
        .order_by("-pk")[:500]
    )
    threshold = linkage.alert_days()
    rows = [(r, linkage.timing(r, threshold)) for r in referrals]
    rows = LIST_FILTERS[shown][1](rows)
    nicknames = nickname_visible_ids([r.client_id for r, _ in rows])
    context = {
        "rows": [(r, t, r.client.nickname if r.client_id in nicknames else "") for r, t in rows],
        "filters": [(key, label) for key, (label, _) in LIST_FILTERS.items()],
        "shown": shown,
        "threshold": threshold,
    }
    return render(request, "followup/referral_list.html", context)


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as problem:
        raise linkage.FollowUpError("วันที่ไม่ถูกต้อง") from problem


def _optional_id(value):
    if not value:
        return None
    if not value.isdigit():
        raise Http404
    return int(value)


def _handle_referral_post(request, referral):
    action = request.POST.get("action")
    if action == "status":
        status = request.POST.get("status", "")
        if status not in Referral.Status.values:
            raise Http404
        linkage.change_status(
            referral.pk,
            status,
            event_date=_parse_date(request.POST.get("event_date", "")),
            note=request.POST.get("note", "")[:1000],
        )
    elif action == "details":
        linkage.update_details(
            referral.pk,
            facility_id=_optional_id(request.POST.get("facility", "")),
            insurance_right=request.POST.get("insurance_right", "")[:50],
            destination_response=request.POST.get("destination_response", "")[:2000],
        )
    elif action == "assign":
        user = User.objects.filter(pk=_optional_id(request.POST.get("user", "")) or 0).first()
        if user is None:
            raise Http404
        linkage.assign(referral.pk, user)
    elif action == "unassign":
        linkage.unassign(referral.pk, _optional_id(request.POST.get("assignment", "")) or 0)
    else:
        raise Http404


@site_required
@require_http_methods(["GET", "POST"])
def referral_detail(request, referral_id):
    _require_linkage_at(request.site)
    referral = (
        linkage.referrals_for_actor()
        .filter(pk=referral_id, site=request.site)
        .select_related("client", "diagnosis__test_type", "facility", "visit")
        .first()
    )
    if referral is None:
        raise Http404
    if request.method == "POST":
        try:
            _handle_referral_post(request, referral)
        except linkage.FollowUpError as problem:
            messages.error(request, str(problem))
        return redirect("referral_detail", referral_id=referral.pk)
    can_assign = linkage.manages_all(referral.site_id)
    nickname = referral.client.nickname if nickname_visible_ids([referral.client_id]) else ""
    context = {
        "referral": referral,
        "nickname": nickname,
        "timing": linkage.timing(referral, linkage.alert_days()),
        "threshold": linkage.alert_days(),
        "events": referral.events.select_related("created_by"),
        "next_statuses": [
            (s, Referral.Status(s).label) for s in linkage.allowed_next(referral.status)
        ],
        "closed": referral.status in linkage.CLOSED,
        "facilities": ReferralFacility.objects.filter(site=request.site, is_active=True),
        "rights": ChoiceOption.objects.filter(
            group=ChoiceOption.Group.INSURANCE_RIGHT, is_active=True
        ),
        "right_label": dict(
            ChoiceOption.objects.filter(group=ChoiceOption.Group.INSURANCE_RIGHT).values_list(
                "code", "label"
            )
        ).get(referral.insurance_right, ""),
        "can_assign": can_assign,
        "assignments": linkage.assignments(referral),
        "assignable": linkage.assignable_staff(referral.site_id) if can_assign else [],
    }
    return render(request, "followup/referral_detail.html", context)


@site_required
@require_http_methods(["GET", "POST"])
def facility_list(request):
    if site_levels(Perm.SITE_SETTINGS).get(request.site.pk) != FULL:
        raise PermissionDenied("Missing permission: site.settings")
    if request.method == "POST":
        facility = None
        if request.POST.get("facility"):
            facility = ReferralFacility.objects.filter(
                pk=_optional_id(request.POST["facility"]), site=request.site
            ).first()
            if facility is None:
                raise Http404
        try:
            linkage.save_facility(
                request.site,
                name=request.POST.get("name", "")[:200],
                is_active=request.POST.get("is_active") == "on",
                facility=facility,
            )
        except linkage.FollowUpError as problem:
            messages.error(request, str(problem))
        return redirect("facility_list")
    context = {"site": request.site, "facilities": ReferralFacility.objects.filter(site=request.site)}
    return render(request, "followup/facilities.html", context)
