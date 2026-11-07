import pytest

from core.context import site_scope
from core.models import User
from tests.sample.models import SampleRecord


def test_delete_hides_record_but_keeps_row(record_a, site_a):
    with site_scope({site_a.pk}):
        record_a.delete()
        assert not SampleRecord.objects.filter(pk=record_a.pk).exists()
        kept = SampleRecord.all_objects.get(pk=record_a.pk)
    assert kept.deleted_at is not None


def test_queryset_delete_is_soft(record_a, site_a):
    with site_scope({site_a.pk}):
        SampleRecord.objects.filter(pk=record_a.pk).delete()
        assert SampleRecord.objects.count() == 0
        assert SampleRecord.all_objects.count() == 1


def test_bulk_writes_are_rejected(record_a, site_a):
    with site_scope({site_a.pk}):
        with pytest.raises(NotImplementedError):
            SampleRecord.objects.update(note="x")
        with pytest.raises(NotImplementedError):
            SampleRecord.objects.bulk_create([SampleRecord(site=site_a, note="x")])
        with pytest.raises(NotImplementedError):
            SampleRecord.objects.bulk_update([record_a], ["note"])


def test_user_cannot_be_deleted(user_a):
    with pytest.raises(NotImplementedError):
        user_a.delete()
    assert User.objects.filter(pk=user_a.pk).exists()
