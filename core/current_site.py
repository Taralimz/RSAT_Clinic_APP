"""The site a user is working at now. Users at several sites choose one."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from core.context import current_site_ids
from core.models import Site

SESSION_KEY = "current_site_id"


def accessible_sites():
    return Site.objects.filter(pk__in=current_site_ids()).order_by("code")


def get_current_site(request):
    sites = list(accessible_sites())
    if len(sites) == 1:
        return sites[0]
    selected = request.session.get(SESSION_KEY)
    return next((site for site in sites if site.pk == selected), None)


def site_required(view):
    """Sets request.site. A remembered site is rechecked against access on each request."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        site = get_current_site(request)
        if site is None:
            if not accessible_sites().exists():
                return render(request, "no_site.html", status=403)
            return redirect("site_select")
        request.site = site
        return view(request, *args, **kwargs)

    return wrapper
