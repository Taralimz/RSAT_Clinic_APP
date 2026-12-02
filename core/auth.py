"""Login lockout, login audit events and 2FA reset."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.dispatch import receiver
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from core import audit
from core.context import get_actor_id
from core.models import User, UserSite
from core.permissions import FULL, Perm, site_levels

def second_factor_passed(user):
    """True when the user has passed 2FA in this session.

    With DEV_SKIP_2FA (development only, D93) a signed-in user counts as passed.
    Every check of 2FA goes through here so none can be missed.
    """
    if not user.is_authenticated:
        return False
    if getattr(settings, "DEV_SKIP_2FA", False) and settings.DEBUG:
        return True
    return user.is_verified()


MAX_FAILED_LOGINS = 5
LOCK_DURATION = timedelta(minutes=15)

LOGIN = "login"
LOGIN_FAILED = "login_failed"
LOGOUT = "logout"
ACCOUNT_LOCKED = "account_locked"
PASSWORD_CHANGED = "password_changed"
TWO_FACTOR_ENROLLED = "2fa_enrolled"
TWO_FACTOR_VERIFIED = "2fa_verified"
TWO_FACTOR_FAILED = "2fa_failed"
TWO_FACTOR_RESET = "2fa_reset"


class LockoutBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and not user.is_locked


def record_user_event(action, user_id, detail=""):
    audit.record(
        action,
        model_label="core.User",
        object_pk=user_id or "",
        user_id=user_id,
        detail=detail,
    )


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    User.objects.filter(pk=user.pk).update(failed_login_count=0, locked_until=None)
    record_user_event(LOGIN, user.pk)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        record_user_event(LOGOUT, user.pk)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, **kwargs):
    username = credentials.get("username", "")
    user = User.objects.filter(username=username).first()
    if user is None:
        record_user_event(LOGIN_FAILED, None, detail="unknown username")
        return
    record_user_event(LOGIN_FAILED, user.pk)
    if user.is_locked:
        return
    User.objects.filter(pk=user.pk).update(failed_login_count=F("failed_login_count") + 1)
    user.refresh_from_db(fields=["failed_login_count"])
    if user.failed_login_count >= MAX_FAILED_LOGINS:
        User.objects.filter(pk=user.pk).update(
            failed_login_count=0, locked_until=timezone.now() + LOCK_DURATION
        )
        record_user_event(ACCOUNT_LOCKED, user.pk)


def reset_two_factor(target):
    """Remove a user's 2FA devices. Staff cannot reset their own."""
    if target.pk == get_actor_id():
        raise PermissionDenied("Another administrator must reset your 2FA")
    managed = [
        site_id
        for site_id, level in site_levels(Perm.USER_MANAGE).items()
        if level == FULL
    ]
    if not UserSite.objects.filter(user=target, site_id__in=managed).exists():
        raise PermissionDenied("This user is not in a site you manage")
    with transaction.atomic():
        TOTPDevice.objects.filter(user=target).delete()
        StaticDevice.objects.filter(user=target).delete()
        audit.record(TWO_FACTOR_RESET, model_label="core.User", object_pk=target.pk)
