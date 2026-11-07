import ipaddress

from django.conf import settings

from core.context import actor_context, site_scope
from core.models import accessible_site_ids


def _valid_ip(value):
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request):
    """Use X-Forwarded-For only as far as trusted proxies vouch for it."""
    remote_addr = _valid_ip(request.META.get("REMOTE_ADDR", ""))
    proxy_count = settings.AUDIT_TRUSTED_PROXY_COUNT
    if proxy_count < 1:
        return remote_addr
    hops = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
    if len(hops) < proxy_count:
        return remote_addr
    return _valid_ip(hops[-proxy_count]) or remote_addr


class RequestContextMiddleware:
    """Sets the actor and site scope. Anonymous requests get an empty scope."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        actor_id = user.pk if user.is_authenticated else None
        site_ids = accessible_site_ids(actor_id) if actor_id else frozenset()
        with actor_context(actor_id, client_ip(request)), site_scope(site_ids):
            return self.get_response(request)
