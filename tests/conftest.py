"""Shared fixtures. All names and values here are fictional."""
import pytest

from core.context import site_scope
from core.models import Role, Site, User, UserSite
from tests.sample.models import SampleRecord


@pytest.fixture
def site_a(db):
    return Site.objects.create(code="TA", name="สาขาสมมติ A", status=Site.Status.ACTIVE)


@pytest.fixture
def site_b(db):
    return Site.objects.create(code="TB", name="สาขาสมมติ B", status=Site.Status.ACTIVE)


@pytest.fixture
def role(db):
    return Role.objects.get(code="REC")


@pytest.fixture
def member(db):
    """Create a fictional user holding the given role codes at a site."""

    def create(username, site, *role_codes):
        user, _ = User.objects.get_or_create(username=username)
        for code in role_codes:
            UserSite.objects.create(user=user, site=site, role=Role.objects.get(code=code))
        return user

    return create


@pytest.fixture
def user_a(site_a, role):
    user = User.objects.create_user("fictional_a", password="fictional-pass-1")
    UserSite.objects.create(user=user, site=site_a, role=role)
    return user


@pytest.fixture
def record_a(site_a):
    with site_scope({site_a.pk}):
        return SampleRecord.objects.create(site=site_a, note="record-a")


@pytest.fixture
def record_b(site_b):
    with site_scope({site_b.pk}):
        return SampleRecord.objects.create(site=site_b, note="record-b")
