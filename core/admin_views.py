from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from core.auth import reset_two_factor
from core.current_site import SESSION_KEY, accessible_sites, site_required
from core.forms import SiteForm, StaffForm
from core.models import Role, Site, UserSite
from core.permissions import Perm, has_permission_at_any_site, require_site_permission
from core.staff import (
    StaffError,
    add_staff,
    create_site,
    deactivate_staff,
    grant_role,
    managed_sites,
    revoke_role,
    set_site_status,
)


@login_required
@require_http_methods(["GET", "POST"])
def site_select(request):
    sites = accessible_sites()
    if request.method == "POST":
        site = sites.filter(pk=request.POST.get("site", "0")).first()
        if site is None:
            raise PermissionDenied("Site is not accessible")
        request.session[SESSION_KEY] = site.pk
        return redirect("home")
    return render(request, "site_select.html", {"sites": sites})


@site_required
def staff_list(request):
    require_site_permission(Perm.USER_MANAGE, request.site.pk)
    memberships = (
        UserSite.objects.filter(site=request.site)
        .select_related("user", "role")
        .order_by("user__username", "role__pk")
    )
    staff = {}
    for membership in memberships:
        staff.setdefault(membership.user, []).append(membership.role)
    return render(request, "staff/list.html", {"staff": staff.items()})


@never_cache
@site_required
@require_http_methods(["GET", "POST"])
def staff_new(request):
    require_site_permission(Perm.USER_MANAGE, request.site.pk)
    form = StaffForm(request.POST or None)
    error = ""
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            user, password = add_staff(
                data["username"],
                request.site,
                [role.code for role in data["roles"]],
                data["first_name"],
                data["last_name"],
                data["license_number"],
            )
        except StaffError as problem:
            error = str(problem)
        else:
            context = {"staff_user": user, "password": password}
            return render(request, "staff/created.html", context)
    return render(request, "staff/new.html", {"form": form, "error": error})


def _staff_at_site(user_id, site):
    membership = UserSite.objects.filter(user_id=user_id, site=site).select_related("user")
    if not membership.exists():
        raise Http404
    return membership.first().user


@site_required
@require_http_methods(["GET", "POST"])
def staff_detail(request, user_id):
    require_site_permission(Perm.USER_MANAGE, request.site.pk)
    target = _staff_at_site(user_id, request.site)
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        role_code = request.POST.get("role", "")
        if role_code and not Role.objects.filter(code=role_code).exists():
            raise Http404
        try:
            if action == "grant":
                grant_role(target, request.site, role_code)
            elif action == "revoke":
                revoke_role(target, request.site, role_code)
            elif action == "reset_2fa":
                reset_two_factor(target)
            elif action == "deactivate":
                deactivate_staff(target)
        except StaffError as problem:
            error = str(problem)
        else:
            if not UserSite.objects.filter(user=target, site=request.site).exists():
                return redirect("staff_list")
            return redirect("staff_detail", user_id=target.pk)
    held = UserSite.objects.filter(user=target, site=request.site).select_related("role")
    context = {
        "target": target,
        "held": held,
        "roles": Role.objects.order_by("pk"),
        "error": error,
    }
    return render(request, "staff/detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def site_list(request):
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")
    form = SiteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                create_site(**form.cleaned_data)
        except IntegrityError:
            form.add_error("code", "รหัสสาขานี้มีอยู่แล้ว")
        else:
            return redirect("site_list")
    context = {"sites": managed_sites(), "form": form, "statuses": Site.Status.choices}
    return render(request, "sites/list.html", context)


@login_required
@require_POST
def site_status(request, site_id):
    site = Site.objects.filter(pk=site_id).first()
    status = request.POST.get("status")
    if site is None or status not in Site.Status.values:
        raise Http404
    try:
        set_site_status(site, status)
    except StaffError as problem:
        context = {
            "sites": managed_sites(),
            "form": SiteForm(),
            "statuses": Site.Status.choices,
            "error": str(problem),
        }
        return render(request, "sites/list.html", context, status=400)
    return redirect("site_list")
