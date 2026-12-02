import pytest
from django.apps import apps
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.test import RequestFactory

from core.base import SiteScopedModel
from core.context import SiteScopeRequired, current_site_ids, site_scope
from core.middleware import RequestContextMiddleware
from core.models import Site, User, UserSite
from tests.sample.models import SampleRecord

# Tables that are not service data. Adding to this list needs a security review.
NOT_SERVICE_TABLES = {
    "User",
    "Site",
    "Role",
    "UserSite",
    "AuditLog",
    "Rule",
    "RuleVersion",
    "ChoiceOption",
    "TestType",
    "Assay",
    "AssayOption",
    "TestKit",
    "AppointmentType",
    "ResultFollowUp",
    # One system-wide number (alert days), no client data. See D66.
    "LinkageSetting",
    # Central service catalog, no client data. See docs/architecture.md section 3.
    "ServiceModule",
}
# django_otp tables hold staff credentials, not service data.


def notes_seen_by(user, verified=True):
    request = RequestFactory().get("/")
    request.user = user
    user.is_verified = lambda: verified
    seen = []

    def view(_request):
        seen.extend(SampleRecord.objects.values_list("note", flat=True))
        return HttpResponse()

    RequestContextMiddleware(view)(request)
    return seen


def test_every_project_table_is_site_scoped_or_explicitly_exempt():
    for label in ("core", "rules", "clients", "visits", "lab", "followup", "sample"):
        for model in apps.get_app_config(label).get_models():
            if model.__name__ not in NOT_SERVICE_TABLES:
                assert issubclass(model, SiteScopedModel), model.__name__


@pytest.mark.django_db
def test_query_without_scope_fails_instead_of_returning_everything(record_a):
    with pytest.raises(SiteScopeRequired):
        list(SampleRecord.objects.all())


def test_scope_shows_only_its_own_site(record_a, record_b, site_a):
    with site_scope({site_a.pk}):
        assert list(SampleRecord.objects.all()) == [record_a]


def test_record_from_another_site_cannot_be_fetched_by_id(record_b, site_a):
    with site_scope({site_a.pk}):
        with pytest.raises(SampleRecord.DoesNotExist):
            SampleRecord.objects.get(pk=record_b.pk)


def test_deleted_rows_manager_is_still_site_scoped(record_b, site_a):
    with site_scope({site_a.pk}):
        assert not SampleRecord.all_objects.filter(pk=record_b.pk).exists()


def test_cannot_create_record_for_another_site(site_a, site_b):
    with site_scope({site_a.pk}):
        with pytest.raises(PermissionDenied):
            SampleRecord.objects.create(site=site_b, note="blocked")


def test_cannot_save_loaded_record_outside_scope(record_a, site_b):
    record_a.note = "changed"
    with site_scope({site_b.pk}):
        with pytest.raises(PermissionDenied):
            record_a.save()


def test_cannot_delete_record_outside_scope(record_a, site_b):
    with site_scope({site_b.pk}):
        with pytest.raises(PermissionDenied):
            record_a.delete()


def test_cannot_move_record_to_another_site_by_editing(record_a, site_a, site_b):
    with site_scope({site_a.pk, site_b.pk}):
        record = SampleRecord.objects.get(pk=record_a.pk)
        record.site = site_b
        with pytest.raises(PermissionDenied):
            record.save()


def test_hand_built_instance_cannot_overwrite_another_sites_row(record_b, site_a):
    with site_scope({site_a.pk}):
        forged = SampleRecord(pk=record_b.pk, site=site_a, note="forged")
        with pytest.raises(IntegrityError), transaction.atomic():
            forged.save()
    with site_scope({record_b.site_id}):
        assert SampleRecord.objects.get(pk=record_b.pk).note == "record-b"


def test_anonymous_request_sees_nothing(record_a):
    assert notes_seen_by(AnonymousUser()) == []


def test_user_sees_only_assigned_site(user_a, record_a, record_b):
    assert notes_seen_by(user_a) == ["record-a"]


def test_password_alone_without_2fa_sees_nothing(user_a, record_a):
    assert notes_seen_by(user_a, verified=False) == []


def test_superuser_gets_no_cross_site_access(record_a, record_b):
    admin = User.objects.create_superuser("fictional_admin", password="fictional-pass-2")
    assert notes_seen_by(admin) == []


def test_revoked_membership_removes_access(user_a, record_a):
    UserSite.objects.get(user=user_a).delete()
    assert notes_seen_by(user_a) == []


@pytest.mark.parametrize("status", [Site.Status.SUSPENDED, Site.Status.CLOSED])
def test_inactive_site_removes_access(user_a, site_a, record_a, status):
    site_a.status = status
    site_a.save()
    assert notes_seen_by(user_a) == []


def test_scope_is_cleared_when_view_raises(user_a):
    request = RequestFactory().get("/")
    request.user = user_a
    user_a.is_verified = lambda: True

    def view(_request):
        raise ValueError("boom")

    with pytest.raises(ValueError):
        RequestContextMiddleware(view)(request)
    with pytest.raises(SiteScopeRequired):
        current_site_ids()
