import os
import subprocess
import sys
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.conf import settings
from django.db import OperationalError
from django.utils import timezone

PRINT_SETTINGS = (
    "import config.settings as s; "
    "print(s.DEBUG, getattr(s, 'SESSION_COOKIE_SECURE', None))"
)


def load_settings_without(*names):
    env = {key: value for key, value in os.environ.items() if key not in names}
    return subprocess.run(
        [sys.executable, "-c", PRINT_SETTINGS],
        capture_output=True,
        text=True,
        env=env,
        cwd=settings.BASE_DIR,
    )


def test_uses_thai_language_and_bangkok_timezone():
    assert settings.LANGUAGE_CODE == "th"
    assert settings.TIME_ZONE == "Asia/Bangkok"
    assert settings.USE_TZ is True
    assert timezone.get_default_timezone() == ZoneInfo("Asia/Bangkok")


def test_session_expires_after_15_idle_minutes():
    assert settings.SESSION_COOKIE_AGE == 900
    assert settings.SESSION_SAVE_EVERY_REQUEST is True


def test_startup_fails_without_secret_key():
    result = load_settings_without("DJANGO_SECRET_KEY")
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr


@pytest.mark.parametrize("name", ["PII_ENCRYPTION_KEYS", "PII_HASH_KEY"])
def test_startup_fails_without_pii_keys(name):
    result = load_settings_without(name)
    assert result.returncode != 0
    assert name in result.stderr


def test_debug_is_off_and_cookies_secure_by_default():
    # Defaults: the development-only 2FA skip (D93) is not part of them.
    result = load_settings_without("DJANGO_DEBUG", "DJANGO_DEV_SKIP_2FA")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False True"


@pytest.mark.django_db
def test_healthz_reports_ok_when_database_responds(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_healthz_hides_database_error_details(client):
    failure = OperationalError("secret-host")
    with mock.patch("core.views.connection.cursor", side_effect=failure):
        response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert b"secret-host" not in response.content
