"""Which service point the signed-in user is working at (D94).

The choice is kept in the server-side session per site, so it never reaches the
browser's storage. It narrows what the queue shows; it grants nothing.
"""
from visits.services import ALL_POINTS, open_sessions, resolve_point

SESSION_KEY = "service_point"


def chosen_point(request, site):
    return request.session.get(SESSION_KEY, {}).get(str(site.pk))


def remember_point(request, site, value):
    """Store a round id of this site open today, or ALL_POINTS. False if the value is not one of those."""
    value = str(value or "")
    if value != ALL_POINTS:
        if not value.isdigit() or not open_sessions(site).filter(pk=value).exists():
            return False
    choices = dict(request.session.get(SESSION_KEY, {}))
    choices[str(site.pk)] = value
    request.session[SESSION_KEY] = choices
    return True


def current_point(request, site):
    return resolve_point(site, request.user.pk, chosen_point(request, site))
