"""Shared fixtures. All names and values here are fictional."""
import pytest
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice

from core.context import site_scope
from core.models import Role, ServiceModule, Site, SiteServiceModule, User, UserSite
from tests.sample.models import SampleRecord


def _site(code, name):
    """A fictional site offering the testing module, like every site at migration time."""
    site = Site.objects.create(code=code, name=name, status=Site.Status.ACTIVE)
    with site_scope({site.pk}):
        SiteServiceModule.objects.create(site=site, module=ServiceModule.objects.get(code="testing"))
    return site


@pytest.fixture
def site_a(db):
    return _site("TA", "สาขาสมมติ A")


@pytest.fixture
def site_b(db):
    return _site("TB", "สาขาสมมติ B")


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
def login_as(client):
    """Sign the test client in as a user who has passed 2FA."""

    def login(user):
        client.force_login(user)
        device, _ = TOTPDevice.objects.get_or_create(user=user, name="test", confirmed=True)
        session = client.session
        session[DEVICE_ID_SESSION_KEY] = device.persistent_id
        session.save()
        return client

    return login


@pytest.fixture
def record_a(site_a):
    with site_scope({site_a.pk}):
        return SampleRecord.objects.create(site=site_a, note="record-a")


@pytest.fixture
def record_b(site_b):
    with site_scope({site_b.pk}):
        return SampleRecord.objects.create(site=site_b, note="record-b")
