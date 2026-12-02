"""D93: development-only sign-in without 2FA, and its guards. Fictional users only."""
import os
import subprocess
import sys

from django.test import override_settings

from core.auth import second_factor_passed
from tests.lab_helpers import staff


def test_two_factor_is_required_by_default(client, site_a):
    user = staff("fictional_cns", site_a, "CNS")
    client.force_login(user)
    assert client.get("/api/v1/me/").status_code == 401
    assert client.get("/queue/").status_code == 302


@override_settings(DEBUG=True, DEV_SKIP_2FA=True)
def test_development_can_skip_two_factor(client, site_a):
    user = staff("fictional_cns", site_a, "CNS")
    client.force_login(user)
    me = client.get("/api/v1/me/")
    assert me.status_code == 200 and me.json()["dev_skip_2fa"] is True
    page = client.get("/queue/")
    assert page.status_code == 200
    assert "กำลังข้าม 2FA (เฉพาะเครื่องพัฒนา)" in page.content.decode()


@override_settings(DEBUG=True, DEV_SKIP_2FA=True)
def test_skipping_two_factor_never_skips_the_temporary_password(client, site_a):
    user = staff("fictional_cns", site_a, "CNS")
    user.must_change_password = True
    user.save()
    client.force_login(user)
    assert client.get("/api/v1/me/").json()["code"] == "password_change_required"
    assert client.get("/queue/").status_code == 302


@override_settings(DEBUG=False, DEV_SKIP_2FA=True)
def test_flag_has_no_effect_without_debug(site_a):
    user = staff("fictional_cns", site_a, "CNS")
    user.is_verified = lambda: False  # as django-otp sets it on a request without 2FA
    assert second_factor_passed(user) is False


def test_server_refuses_to_start_with_the_flag_and_debug_off():
    env = {**os.environ, "DJANGO_DEV_SKIP_2FA": "true", "DJANGO_DEBUG": "false"}
    result = subprocess.run(
        [sys.executable, "-c", "import django, os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); django.setup()"],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "DJANGO_DEV_SKIP_2FA is for development only" in result.stderr
