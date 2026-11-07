from unittest import mock

import pytest
from django.db import DatabaseError, connection, transaction
from django.test import RequestFactory, override_settings

from core import audit
from core.context import actor_context, site_scope
from core.middleware import client_ip
from core.models import AuditLog
from tests.sample.models import SampleRecord

LABEL = "sample.SampleRecord"


def entries_for(record):
    return AuditLog.objects.filter(model_label=LABEL, object_pk=str(record.pk)).order_by("id")


def test_create_records_actor_ip_and_site(user_a, site_a):
    with actor_context(user_a.pk, "192.0.2.10"), site_scope({site_a.pk}):
        record = SampleRecord.objects.create(site=site_a, note="new")
    entry = entries_for(record).get()
    assert entry.action == audit.CREATE
    assert entry.user == user_a
    assert entry.ip_address == "192.0.2.10"
    assert entry.site == site_a
    assert entry.changes["note"] == {"before": None, "after": "new"}
    record.refresh_from_db()
    assert record.created_by == user_a


def test_update_records_only_changed_fields(record_a, site_a):
    with site_scope({site_a.pk}):
        record = SampleRecord.objects.get(pk=record_a.pk)
        record.note = "edited"
        record.save()
    assert entries_for(record).last().changes == {
        "note": {"before": "record-a", "after": "edited"}
    }


def test_consecutive_updates_each_compare_with_previous_value(record_a, site_a):
    with site_scope({site_a.pk}):
        record_a.note = "second"
        record_a.save()
        record_a.note = "third"
        record_a.save()
    assert entries_for(record_a).last().changes["note"]["before"] == "second"


def test_save_without_changes_adds_no_entry(record_a, site_a):
    with site_scope({site_a.pk}):
        SampleRecord.objects.get(pk=record_a.pk).save()
    assert entries_for(record_a).count() == 1


def test_sensitive_value_never_reaches_audit_log(record_a, site_a):
    with site_scope({site_a.pk}):
        record_a.secret = "fictional-secret"
        record_a.save()
    entry = entries_for(record_a).last()
    assert entry.changes == {"secret": {"changed": True}}
    assert "fictional-secret" not in str(entry.changes)


def test_password_change_never_reaches_audit_log(user_a):
    old_hash = user_a.password
    user_a.set_password("fictional-pass-3")
    user_a.save()
    entry = AuditLog.objects.filter(model_label="core.User").last()
    assert entry.changes == {"password": {"changed": True}}
    assert old_hash not in str(entry.changes)


def test_soft_delete_is_logged_with_actor(user_a, record_a, site_a):
    with actor_context(user_a.pk), site_scope({site_a.pk}):
        record_a.delete()
    entry = entries_for(record_a).last()
    assert entry.action == audit.DELETE
    assert entry.user == user_a


def test_change_rolls_back_when_audit_write_fails(site_a):
    with site_scope({site_a.pk}):
        with mock.patch("core.audit.record", side_effect=RuntimeError("audit down")):
            with pytest.raises(RuntimeError):
                SampleRecord.objects.create(site=site_a, note="unaudited")
        assert SampleRecord.objects.count() == 0


def test_log_access_records_pii_view(user_a, record_a):
    with actor_context(user_a.pk, "192.0.2.20"):
        audit.log_access(record_a, detail="กดดูข้อมูล")
    entry = entries_for(record_a).last()
    assert entry.action == audit.VIEW_PII
    assert entry.user == user_a
    assert entry.site_id == record_a.site_id


def test_membership_change_is_audited(user_a):
    assert AuditLog.objects.filter(model_label="core.UserSite").exists()


def test_audit_entry_cannot_be_changed_by_application_code(record_a):
    entry = entries_for(record_a).get()
    entry.detail = "tampered"
    with pytest.raises(NotImplementedError):
        entry.save()
    with pytest.raises(NotImplementedError):
        entry.delete()
    with pytest.raises(NotImplementedError):
        AuditLog.objects.all().delete()
    with pytest.raises(NotImplementedError):
        AuditLog.objects.update(detail="tampered")


@pytest.mark.parametrize(
    "sql",
    ["UPDATE audit_log SET detail = 'tampered'", "DELETE FROM audit_log"],
)
def test_database_rejects_audit_tampering_through_raw_sql(record_a, sql):
    with pytest.raises(DatabaseError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql)
    assert entries_for(record_a).get().detail == ""


def request_with(remote_addr, forwarded=None):
    meta = {"REMOTE_ADDR": remote_addr}
    if forwarded:
        meta["HTTP_X_FORWARDED_FOR"] = forwarded
    return RequestFactory().get("/", **meta)


def test_forged_forwarded_header_is_ignored_without_trusted_proxy():
    assert client_ip(request_with("192.0.2.1", "198.51.100.9")) == "192.0.2.1"


@override_settings(AUDIT_TRUSTED_PROXY_COUNT=1)
def test_trusted_proxy_uses_hop_it_added_not_client_supplied_one():
    request = request_with("10.0.0.1", "198.51.100.9, 192.0.2.50")
    assert client_ip(request) == "192.0.2.50"


@override_settings(AUDIT_TRUSTED_PROXY_COUNT=1)
def test_malformed_forwarded_value_falls_back_to_remote_addr():
    assert client_ip(request_with("10.0.0.1", "not-an-ip")) == "10.0.0.1"
