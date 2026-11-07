from base64 import b32encode

import qrcode
import qrcode.image.svg
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_http_methods
from django_otp import login as otp_login
from django_otp import match_token
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from core.auth import (
    PASSWORD_CHANGED,
    TWO_FACTOR_ENROLLED,
    TWO_FACTOR_FAILED,
    TWO_FACTOR_VERIFIED,
    record_user_event,
)

RECOVERY_CODE_COUNT = 10


class RsatLoginView(LoginView):
    template_name = "auth/login.html"
    redirect_authenticated_user = True


def _mark_verified(request, device):
    otp_login(request, device)
    # A new session key stops a session captured before 2FA from being reused.
    request.session.cycle_key()


def _has_confirmed_device(user):
    return TOTPDevice.objects.filter(user=user, confirmed=True).exists()


def _qr_svg(url):
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage)
    return mark_safe(image.to_string(encoding="unicode"))


def _create_recovery_codes(user):
    device = StaticDevice.objects.create(user=user, name="recovery", confirmed=True)
    codes = [StaticToken.random_token() for _ in range(RECOVERY_CODE_COUNT)]
    for code in codes:
        device.token_set.create(token=code)
    return codes


@login_required
@require_http_methods(["GET", "POST"])
def two_factor_setup(request):
    user = request.user
    if user.is_verified():
        return redirect("home")
    if _has_confirmed_device(user):
        return redirect("two_factor_verify")

    device, _ = TOTPDevice.objects.get_or_create(user=user, name="default", confirmed=False)
    error = False
    if request.method == "POST":
        if device.verify_token(request.POST.get("token", "").strip()):
            device.confirmed = True
            device.save()
            _mark_verified(request, device)
            record_user_event(TWO_FACTOR_ENROLLED, user.pk)
            codes = _create_recovery_codes(user)
            return render(request, "auth/recovery_codes.html", {"codes": codes})
        record_user_event(TWO_FACTOR_FAILED, user.pk)
        error = True
    # Authenticator apps expect base32. device.key is hex and would give wrong codes.
    secret = b32encode(device.bin_key).decode()
    context = {"qr": _qr_svg(device.config_url), "secret": secret, "error": error}
    return render(request, "auth/two_factor_setup.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def two_factor_verify(request):
    user = request.user
    if user.is_verified():
        return redirect("home")
    if not _has_confirmed_device(user):
        return redirect("two_factor_setup")

    error = False
    if request.method == "POST":
        device = match_token(user, request.POST.get("token", "").strip())
        if device:
            _mark_verified(request, device)
            record_user_event(TWO_FACTOR_VERIFIED, user.pk)
            return redirect("home")
        record_user_event(TWO_FACTOR_FAILED, user.pk)
        error = True
    return render(request, "auth/two_factor_verify.html", {"error": error})


class RsatPasswordChangeView(PasswordChangeView):
    template_name = "auth/password_change.html"
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        form.user.must_change_password = False
        response = super().form_valid(form)
        record_user_event(PASSWORD_CHANGED, form.user.pk)
        return response


@login_required
def home(request):
    return render(request, "home.html")
