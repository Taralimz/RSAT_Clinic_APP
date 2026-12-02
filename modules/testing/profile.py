"""Testing module sections on the Client 360 page (D77).

Shows counts and states only, never result values: result values stay behind the
lab result permissions on the Post-test and results pages.
"""
from django.urls import reverse

from core.modules import Alert, Panel, TimelineItem
from lab.models import LabOrder, ResultSet
from modules.testing.apps import MODULE_CODE
from modules.testing.flow import STEPS
from modules.testing.models import ResultNotification
from visits.models import ServiceRecord


def panel(client, site_id):
    records = ServiceRecord.objects.filter(
        client=client, site_id=site_id, module__code=MODULE_CODE
    ).select_related("encounter")
    current = records.filter(status=ServiceRecord.Status.IN_PROGRESS).first()
    last_done = records.filter(status=ServiceRecord.Status.COMPLETED).order_by("-completed_at").first()
    unnotified = ResultSet.objects.filter(
        site_id=site_id,
        order__visit__client=client,
        status=ResultSet.Status.CONFIRMED,
        notifications__isnull=True,
    ).select_related("order")
    pending = LabOrder.objects.filter(
        site_id=site_id,
        visit__client=client,
        status__in=[LabOrder.Status.ORDERED, LabOrder.Status.REPORTED],
    ).count()

    lines = [
        ("ตรวจครั้งล่าสุด", f"{last_done.completed_at:%d/%m/%Y}" if last_done else "ยังไม่เคยตรวจที่สาขานี้"),
        ("ขั้นปัจจุบัน", dict(STEPS).get(current.step, "-") if current else "-"),
        ("ผลรอแจ้ง", unnotified.count()),
        ("ผลยังไม่ออก", pending),
    ]
    alerts = []
    for visit_id in sorted({result_set.order.visit_id for result_set in unnotified}):
        alerts.append(
            Alert("มีผลตรวจที่ยืนยันแล้วแต่ยังไม่ได้บันทึกการแจ้งผล", reverse("posttest", args=[visit_id]))
        )
    links = []
    if current is not None:
        links.append(("Pre-test", reverse("pretest", args=[current.encounter_id])))
        links.append(("Post-test", reverse("posttest", args=[current.encounter_id])))
    return Panel(lines=tuple(lines), alerts=tuple(alerts), links=tuple(links))


def timeline(client, site_id):
    notifications = ResultNotification.objects.filter(
        site_id=site_id, result_set__order__visit__client=client
    ).select_related("result_set__order__test_type")
    return [
        TimelineItem(
            at=notification.created_at,
            title=f"{notification.get_outcome_display()}: {notification.result_set.order.test_type.name}",
            detail=notification.reason,
        )
        for notification in notifications
    ]
