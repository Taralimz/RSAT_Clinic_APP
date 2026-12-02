"""Post-test: record whether each confirmed result was told to the client."""
from django.db import transaction
from django.utils import timezone

from core.events import publish
from core.permissions import Perm, require_site_permission
from followup.services import FollowUpError
from lab.models import Diagnosis, LabOrder, ResultSet
from modules.testing.models import ResultNotification
from visits.services import VisitError


def _latest_outcome(result_set):
    latest = result_set.notifications.order_by("-pk").first()
    return latest.outcome if latest else None


def outstanding(visit):
    """Confirmed results with no notification record, and orders not yet confirmed."""
    confirmed = ResultSet.objects.filter(order__visit=visit, status=ResultSet.Status.CONFIRMED)
    unrecorded = confirmed.exclude(notifications__isnull=False).count()
    unconfirmed = LabOrder.objects.filter(visit=visit).exclude(
        status=LabOrder.Status.CONFIRMED
    ).count()
    return unrecorded, unconfirmed


def before_close(service_record, pending_note):
    """Encounter close hook. Every confirmed result needs a notification record."""
    unrecorded, unconfirmed = outstanding(service_record.encounter)
    if unrecorded:
        raise VisitError("ยังมีผลที่ยังไม่ได้บันทึกการแจ้งผล")
    if unconfirmed and not pending_note.strip():
        raise VisitError("ยังมีผลค้าง ต้องระบุเหตุผลก่อนจบ Visit")
    return bool(unconfirmed)


def record_notification(result_set_id, notified, reason=""):
    """Record whether a confirmed result was told. The first record triggers follow-ups."""
    with transaction.atomic():
        result_set = (
            ResultSet.objects.select_for_update()
            .select_related("order__visit", "order__test_type")
            .get(pk=result_set_id)
        )
        require_site_permission(Perm.RESULT_NOTIFY, result_set.site_id)
        if result_set.status != ResultSet.Status.CONFIRMED:
            raise FollowUpError("บันทึกการแจ้งได้เฉพาะผลที่ยืนยันแล้วและยังใช้อยู่")
        previous = _latest_outcome(result_set)
        if previous == ResultNotification.Outcome.NOTIFIED:
            raise FollowUpError("บันทึกว่าแจ้งผลนี้แล้ว")
        if not notified and not reason.strip():
            raise FollowUpError("ระบุเหตุผลที่ไม่ได้แจ้งผล")
        ResultNotification.objects.create(
            site_id=result_set.site_id,
            result_set=result_set,
            outcome=(
                ResultNotification.Outcome.NOTIFIED
                if notified
                else ResultNotification.Outcome.NOT_NOTIFIED
            ),
            reason="" if notified else reason.strip(),
        )
        diagnosis = Diagnosis.objects.filter(
            result_set=result_set, status=Diagnosis.Status.CURRENT
        ).first()
        if notified and diagnosis is not None and diagnosis.notified_at is None:
            diagnosis.notified_at = timezone.now()
            diagnosis.save()
        if previous is None and diagnosis is not None:
            # Follow-ups are created even when not told, so positives are not lost (D61).
            publish(
                "testing.first_notification",
                site_id=result_set.site_id,
                diagnosis_id=diagnosis.pk,
                result_set_id=result_set.pk,
            )


def posttest_summary(visit):
    """Confirmed results with their diagnosis and latest notification outcome."""
    require_site_permission(Perm.LAB_VIEW_CONFIRMED, visit.site_id)
    sets = (
        ResultSet.objects.filter(order__visit=visit, status=ResultSet.Status.CONFIRMED)
        .select_related("order__test_type")
        .prefetch_related("values__assay", "notifications")
    )
    diagnoses = {
        d.result_set_id: d
        for d in Diagnosis.objects.filter(visit=visit, status=Diagnosis.Status.CURRENT)
    }
    return [(rs, diagnoses.get(rs.pk), _latest_outcome(rs)) for rs in sets]
