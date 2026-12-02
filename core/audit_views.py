"""Basic audit log viewer (M9, D88).

Site admins see entries of their own sites, plus sign-in events of staff who work
there (those rows carry no site). System-level rows without a site, such as the
catalog, rules and failed sign-ins by unknown names, are for system managers.
Opening the viewer is itself recorded.
"""
from datetime import date, datetime, time, timedelta

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from core import audit
from core.auth import ACCOUNT_LOCKED, LOGIN, LOGIN_FAILED, LOGOUT, PASSWORD_CHANGED
from core.current_site import site_required
from core.models import AuditLog, UserSite
from core.permissions import FULL, Perm, has_permission_at_any_site, site_levels

SIGN_IN_ACTIONS = {LOGIN, LOGIN_FAILED, LOGOUT, ACCOUNT_LOCKED, PASSWORD_CHANGED}
VIEW_AUDIT = "view_audit_log"
PAGE_SIZE = 100


def visible_entries():
    sites = {site_id for site_id, level in site_levels(Perm.AUDIT_VIEW).items() if level == FULL}
    if not sites:
        raise PermissionDenied("Missing permission: audit.view")
    members = UserSite.objects.filter(site_id__in=sites).values("user_id")
    visible = Q(site_id__in=sites) | Q(
        site__isnull=True, action__in=SIGN_IN_ACTIONS, user_id__in=members
    )
    if has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        visible |= Q(site__isnull=True)
    return AuditLog.objects.filter(visible)


def _day(value, default):
    try:
        return date.fromisoformat(value) if value else default
    except ValueError:
        return default


def _bounds(start, end):
    zone = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(start, time.min), zone),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), zone),
    )


def search(entries, *, start, end, username="", action="", model_label="", object_pk=""):
    since, until = _bounds(start, end)
    entries = entries.filter(created_at__gte=since, created_at__lt=until)
    if username:
        entries = entries.filter(user__username=username)
    if action:
        entries = entries.filter(action=action)
    if model_label:
        entries = entries.filter(model_label=model_label)
    if object_pk:
        entries = entries.filter(object_pk=object_pk)
    return entries.select_related("user", "site").order_by("-created_at", "-pk")


def top_pii_viewers(entries, start, end, limit=10):
    """Who opened identifying data most in the period, to spot unusual access."""
    since, until = _bounds(start, end)
    return list(
        entries.filter(action=audit.VIEW_PII, created_at__gte=since, created_at__lt=until)
        .values("user__username")
        .annotate(count=Count("pk"))
        .order_by("-count", "user__username")[:limit]
    )


@never_cache
@site_required
def audit_log(request):
    entries = visible_entries()
    today = timezone.localdate()
    start = _day(request.GET.get("start", ""), today - timedelta(days=6))
    end = _day(request.GET.get("end", ""), today)
    if end < start:
        start, end = end, start
    filters = {
        name: request.GET.get(name, "").strip()[:100]
        for name in ("username", "action", "model_label", "object_pk")
    }
    found = search(entries, start=start, end=end, **filters)
    page = Paginator(found, PAGE_SIZE).get_page(request.GET.get("page"))
    audit.record(
        VIEW_AUDIT,
        model_label="core.AuditLog",
        object_pk="-",
        detail=f"{start:%Y-%m-%d}..{end:%Y-%m-%d} "
        + " ".join(f"{k}={v}" for k, v in filters.items() if v),
    )
    context = {
        "page": page,
        "start": start,
        "end": end,
        "filters": filters,
        "pii_viewers": top_pii_viewers(entries, start, end),
        "actions": sorted(entries.values_list("action", flat=True).distinct()),
    }
    return render(request, "settings/audit_log.html", context)
