import ipaddress

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django_otp.plugins.otp_totp.models import TOTPDevice

from core.auth import second_factor_passed
from core.context import actor_context, site_scope
from core.models import accessible_site_ids

TWO_FACTOR_EXEMPT_PATHS = {"/login/", "/logout/", "/2fa/setup/", "/2fa/verify/", "/healthz"}
PASSWORD_CHANGE_ALLOWED_PATHS = {"/password/change/", "/logout/", "/healthz"}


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
    """Sets the actor and site scope.

    Anyone who has not passed 2FA gets no actor and an empty scope, so a correct
    password alone cannot read service data, whatever a view does.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        verified = second_factor_passed(user)
        actor_id = user.pk if verified else None
        site_ids = accessible_site_ids(actor_id) if verified else frozenset()
        with actor_context(actor_id, client_ip(request)), site_scope(site_ids):
            return self.get_response(request)


class TwoFactorRequiredMiddleware:
    """Enforces the sign-in order: replace a temporary password, then pass 2FA.

    The password comes first so that whoever issued a temporary password cannot
    enroll their own 2FA device on the account unnoticed.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        api = request.path.startswith("/api/")
        if user.is_authenticated and user.must_change_password:
            if api:
                return _api_refusal("ต้องเปลี่ยนรหัสผ่านชั่วคราวก่อน", "password_change_required")
            if request.path not in PASSWORD_CHANGE_ALLOWED_PATHS:
                return redirect("password_change")
            return self.get_response(request)
        exempt = request.path in TWO_FACTOR_EXEMPT_PATHS or request.path.startswith(
            f"/{settings.STATIC_URL.lstrip('/')}"
        )
        if user.is_authenticated and not second_factor_passed(user) and not exempt:
            if api:
                return _api_refusal("ต้องยืนยันตัวตน 2 ขั้นก่อน", "two_factor_required")
            enrolled = TOTPDevice.objects.filter(user=user, confirmed=True).exists()
            return redirect("two_factor_verify" if enrolled else "two_factor_setup")
        return self.get_response(request)


def _api_refusal(message, code):
    """The API answers with JSON the frontend can act on, never with a redirect."""
    return JsonResponse({"detail": message, "code": code}, status=401)
