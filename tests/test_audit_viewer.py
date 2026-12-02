"""M9 audit log viewer. All users, sites and entries here are fictional."""
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from core import audit
from core.audit_views import search, top_pii_viewers, visible_entries
from core.auth import LOGIN, LOGIN_FAILED
from core.context import actor_context, site_scope
from core.models import AuditLog, UserSite
from tests.lab_helpers import staff


@contextmanager
def as_member(user):
    """Like the middleware: the actor's scope is every site they belong to."""
    sites = set(UserSite.objects.filter(user=user).values_list("site_id", flat=True))
    with actor_context(user.pk), site_scope(sites):
        yield


def entry(action, *, site=None, user=None, model="tests.Fictional", pk="1"):
    return audit.record(
        action, model_label=model, object_pk=pk, site_id=site.pk if site else None,
        user_id=user.pk if user else None,
    )


@pytest.fixture
def people(site_a, site_b):
    return {
        "sa_a": staff("fictional_sa_a", site_a, "SA"),
        "rec_a": staff("fictional_rec_a", site_a, "REC"),
        "rec_b": staff("fictional_rec_b", site_b, "REC"),
        "su": staff("fictional_su", site_a, "SU"),
    }


def visible_ids(user):
    with as_member(user):
        return set(visible_entries().values_list("pk", flat=True))


def test_site_admin_sees_own_site_and_own_staff_sign_ins(site_a, site_b, people):
    own = entry("update", site=site_a)
    other = entry("update", site=site_b)
    own_login = entry(LOGIN, user=people["rec_a"])
    other_login = entry(LOGIN, user=people["rec_b"])
    unknown_failure = entry(LOGIN_FAILED)
    system = entry("update", model="core.ServiceModule")
    seen = visible_ids(people["sa_a"])
    assert {own.pk, own_login.pk} <= seen
    assert not seen & {other.pk, other_login.pk, unknown_failure.pk, system.pk}


def test_system_manager_also_sees_rows_without_a_site(site_a, site_b, people):
    system = entry("update", model="core.ServiceModule")
    failure = entry(LOGIN_FAILED)
    other = entry("update", site=site_b)
    seen = visible_ids(people["su"])
    assert {system.pk, failure.pk} <= seen
    assert other.pk not in seen


@pytest.mark.parametrize("role", ["REC", "CNS", "ME", "LAB"])
def test_other_roles_cannot_open_audit(site_a, role):
    user = staff(f"fictional_{role.lower()}", site_a, role)
    with as_member(user), pytest.raises(PermissionDenied):
        visible_entries()


def test_filters_and_pii_viewer_summary(site_a, people):
    for _ in range(3):
        entry(audit.VIEW_PII, site=site_a, user=people["rec_a"], model="clients.ClientPII", pk="7")
    entry(audit.VIEW_PII, site=site_a, user=people["sa_a"], model="clients.ClientPII", pk="8")
    entry("update", site=site_a, user=people["rec_a"])
    today = timezone.localdate()
    with as_member(people["sa_a"]):
        entries = visible_entries()
        found = search(entries, start=today, end=today, username="fictional_rec_a", action="view_pii")
        assert found.count() == 3
        assert search(entries, start=today, end=today, object_pk="8").count() == 1
        earlier = today - timedelta(days=3)
        assert search(entries, start=earlier, end=earlier).count() == 0
        top = top_pii_viewers(entries, today, today)
    assert top[0] == {"user__username": "fictional_rec_a", "count": 3}


def test_page_lists_entries_and_records_its_own_viewing(login_as, site_a, people):
    entry(audit.VIEW_PII, site=site_a, user=people["rec_a"], model="clients.ClientPII", pk="7")
    client = login_as(people["sa_a"])
    page = client.get("/audit/?action=view_pii").content.decode()
    assert "clients.ClientPII #7" in page
    assert "fictional_rec_a" in page
    assert AuditLog.objects.filter(action="view_audit_log", user=people["sa_a"]).exists()
    assert 'href="/audit/"' in page


def test_page_forbidden_without_permission(login_as, people):
    assert login_as(people["rec_a"]).get("/audit/").status_code == 403


def test_bad_dates_fall_back_to_defaults(login_as, people):
    response = login_as(people["sa_a"]).get("/audit/?start=forged&end=2026-13-40&page=x")
    assert response.status_code == 200
