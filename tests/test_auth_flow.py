"""All accounts here are fictional."""
from base64 import b32decode
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from core import auth
from core.context import actor_context, site_scope
from core.models import AuditLog, User

PASSWORD = "fictional-long-pass-1"


@pytest.fixture
def account(db):
    return User.objects.create_user("fictional_login", password=PASSWORD)


def current_token(device):
    return f"{totp(device.bin_key):06d}"


def log_in(client, username="fictional_login", password=PASSWORD):
    return client.post("/login/", {"username": username, "password": password})


def enroll(client, account):
    log_in(client)
    client.get("/2fa/setup/")
    device = TOTPDevice.objects.get(user=account)
    response = client.post("/2fa/setup/", {"token": current_token(device)})
    device.refresh_from_db()
    return device, response


def actions_for(user):
    return list(AuditLog.objects.filter(user=user).values_list("action", flat=True))


def test_anonymous_is_sent_to_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.url.startswith("/login/")


def test_password_only_is_sent_to_setup(client, account):
    log_in(client)
    response = client.get("/")
    assert response.status_code == 302
    assert response.url == "/2fa/setup/"


def test_setup_shows_qr_without_confirming(client, account):
    log_in(client)
    response = client.get("/2fa/setup/")
    assert response.status_code == 200
    assert b"<svg" in response.content
    assert not TOTPDevice.objects.get(user=account).confirmed


def test_manual_setup_key_matches_the_qr_secret(client, account):
    log_in(client)
    secret = client.get("/2fa/setup/").context["secret"]
    device = TOTPDevice.objects.get(user=account)
    assert b32decode(secret) == device.bin_key
    assert f"secret={secret.rstrip('=')}" in device.config_url


def test_wrong_setup_code_does_not_enroll(client, account):
    log_in(client)
    client.get("/2fa/setup/")
    client.post("/2fa/setup/", {"token": "000000"})
    assert not TOTPDevice.objects.get(user=account).confirmed
    assert client.get("/").status_code == 302


def test_enrollment_verifies_session_and_shows_recovery_codes_once(client, account):
    device, response = enroll(client, account)
    assert device.confirmed
    assert len(response.context["codes"]) == 10
    assert client.get("/").status_code == 200
    assert client.get("/2fa/setup/").url == "/"


def test_next_login_requires_code(client, account):
    enroll(client, account)
    client.post("/logout/")
    log_in(client)
    response = client.get("/")
    assert response.url == "/2fa/verify/"


def test_confirmed_user_cannot_replace_device_through_setup(client, account):
    enroll(client, account)
    client.post("/logout/")
    log_in(client)
    assert client.get("/2fa/setup/").url == "/2fa/verify/"
    assert TOTPDevice.objects.filter(user=account).count() == 1


def test_verify_accepts_valid_code_and_rejects_wrong_one(client, account):
    device, _ = enroll(client, account)
    client.post("/logout/")
    log_in(client)
    client.post("/2fa/verify/", {"token": "000000"})
    assert client.get("/").url == "/2fa/verify/"

    device.refresh_from_db()
    device.last_t = -1
    device.throttling_failure_count = 0
    device.throttling_failure_timestamp = None
    device.save()
    client.post("/2fa/verify/", {"token": current_token(device)})
    assert client.get("/").status_code == 200


def test_repeated_wrong_codes_are_throttled(client, account):
    device, _ = enroll(client, account)
    client.post("/logout/")
    log_in(client)
    client.post("/2fa/verify/", {"token": "000000"})
    device.refresh_from_db()
    device.last_t = -1
    device.save()
    client.post("/2fa/verify/", {"token": current_token(device)})
    assert client.get("/").url == "/2fa/verify/"


def test_recovery_code_works_only_once(client, account):
    _, response = enroll(client, account)
    code = response.context["codes"][0]
    client.post("/logout/")
    log_in(client)
    client.post("/2fa/verify/", {"token": code})
    assert client.get("/").status_code == 200

    client.post("/logout/")
    log_in(client)
    client.post("/2fa/verify/", {"token": code})
    assert client.get("/").url == "/2fa/verify/"


def test_session_key_changes_when_2fa_passes(client, account):
    log_in(client)
    client.get("/2fa/setup/")
    before = client.session.session_key
    device = TOTPDevice.objects.get(user=account)
    client.post("/2fa/setup/", {"token": current_token(device)})
    assert client.session.session_key != before


def test_admin_cannot_be_reached_with_password_only(client, db):
    User.objects.create_superuser("fictional_login", password=PASSWORD)
    log_in(client)
    assert client.get("/admin/").url == "/2fa/setup/"


def test_admin_password_form_is_replaced(client):
    response = client.post("/admin/login/", {"username": "x", "password": "y"})
    assert response.status_code in (301, 302, 405, 410)
    assert client.get("/admin/login/").url == "/login/"


def test_five_failures_lock_the_account(client, account):
    for _ in range(auth.MAX_FAILED_LOGINS):
        log_in(client, password="wrong-password")
    account.refresh_from_db()
    assert account.is_locked
    log_in(client)
    assert client.get("/").url.startswith("/login/")
    assert auth.ACCOUNT_LOCKED in actions_for(account)


def test_failures_while_locked_do_not_extend_the_lock(client, account):
    for _ in range(auth.MAX_FAILED_LOGINS):
        log_in(client, password="wrong-password")
    account.refresh_from_db()
    locked_until = account.locked_until
    log_in(client, password="wrong-password")
    account.refresh_from_db()
    assert account.locked_until == locked_until


def test_lock_expires(client, account):
    User.objects.filter(pk=account.pk).update(
        locked_until=timezone.now() - timedelta(seconds=1)
    )
    log_in(client)
    assert client.get("/").url == "/2fa/setup/"


def test_successful_login_clears_failures(client, account):
    log_in(client, password="wrong-password")
    log_in(client)
    account.refresh_from_db()
    assert account.failed_login_count == 0


def test_login_events_are_audited(client, account):
    log_in(client, password="wrong-password")
    device, _ = enroll(client, account)
    client.post("/logout/")
    actions = actions_for(account)
    for action in (auth.LOGIN_FAILED, auth.LOGIN, auth.TWO_FACTOR_ENROLLED, auth.LOGOUT):
        assert action in actions


def test_failed_2fa_is_audited(client, account):
    log_in(client)
    client.get("/2fa/setup/")
    client.post("/2fa/setup/", {"token": "000000"})
    assert auth.TWO_FACTOR_FAILED in actions_for(account)


def test_unknown_username_is_audited_without_storing_it(client, db):
    log_in(client, username="possibly-a-mistyped-password")
    entry = AuditLog.objects.get(action=auth.LOGIN_FAILED)
    assert entry.user is None
    assert "possibly" not in entry.detail


def test_passwords_are_not_audited(client, account):
    log_in(client, password="wrong-password")
    assert "wrong-password" not in str(list(AuditLog.objects.values()))


def test_site_admin_can_reset_2fa_at_shared_site(client, member, site_a):
    target = member("fictional_login", site_a, "REC")
    target.set_password(PASSWORD)
    target.save()
    enroll(client, target)
    admin = member("fictional_site_admin", site_a, "SA")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        auth.reset_two_factor(target)
    assert not TOTPDevice.objects.filter(user=target).exists()
    assert not StaticDevice.objects.filter(user=target).exists()
    assert AuditLog.objects.get(action=auth.TWO_FACTOR_RESET).user == admin


def test_cannot_reset_own_2fa(member, site_a):
    admin = member("fictional_site_admin", site_a, "SA")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            auth.reset_two_factor(admin)


def test_cannot_reset_2fa_of_user_at_another_site(member, site_a, site_b):
    admin = member("fictional_site_admin", site_a, "SA")
    target = member("fictional_other", site_b, "REC")
    with actor_context(admin.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            auth.reset_two_factor(target)


def test_ordinary_role_cannot_reset_2fa(member, site_a):
    user = member("fictional_counselor", site_a, "CNS")
    target = member("fictional_other", site_a, "REC")
    with actor_context(user.pk), site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            auth.reset_two_factor(target)
