"""Pre-test counseling: last risk date, KP for the visit, tests ordered and window."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.models import ChoiceOption
from core.modules import require_module
from core.permissions import Perm, require_site_permission
from lab.models import LabOrder, TestType
from modules.testing.apps import MODULE_CODE
from modules.testing.flow import PRETEST
from visits.models import RiskAssessment, ServiceRecord, Visit
from visits.services import VisitError


def window_end(last_risk_date, test_types):
    """The latest window end across the tests ordered, or None if it cannot be known."""
    if last_risk_date is None or not test_types:
        return None
    return last_risk_date + timedelta(days=max(test.window_days for test in test_types))


def _valid_kp(code):
    return ChoiceOption.objects.filter(
        group=ChoiceOption.Group.KP, code=code, is_active=True
    ).exists()


def testing_record(visit):
    """The live testing service record of this encounter, or None."""
    return (
        ServiceRecord.objects.filter(encounter=visit, module__code=MODULE_CODE)
        .exclude(status=ServiceRecord.Status.CANCELLED)
        .first()
    )


def at_step(record, step):
    return (
        record is not None
        and record.status == ServiceRecord.Status.IN_PROGRESS
        and record.step == step
    )


def save_pretest(visit_id, *, last_risk_date, kp, test_type_ids):
    """Record Pre-test. Allowed only while the visit is at the Pre-test step."""
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(pk=visit_id)
        require_site_permission(Perm.COUNSELING_RECORD, visit.site_id)
        # The site must still offer the testing service.
        require_module(visit.site_id, MODULE_CODE)
        record = testing_record(visit)
        if not at_step(record, PRETEST):
            raise VisitError("บันทึก Pre-test ได้เฉพาะเคสที่อยู่ในขั้น Pre-test")
        if last_risk_date is not None and last_risk_date > timezone.localdate():
            raise VisitError("วันที่เสี่ยงล่าสุดต้องไม่เกินวันนี้")
        if not _valid_kp(kp):
            raise VisitError("เลือกกลุ่ม KP")
        wanted = set(test_type_ids)
        tests = list(TestType.objects.filter(pk__in=wanted, is_active=True))
        if len(tests) != len(wanted):
            raise VisitError("รายการตรวจไม่ถูกต้อง")

        assessment = RiskAssessment.objects.filter(visit=visit).first()
        if assessment is None:
            assessment = RiskAssessment(site_id=visit.site_id, visit=visit, service_record=record)
        assessment.last_risk_date = last_risk_date
        assessment.window_end_date = window_end(last_risk_date, tests)
        assessment.save()

        visit.kp = kp
        visit.save()

        current = {order.test_type_id: order for order in LabOrder.objects.filter(visit=visit)}
        for test_type_id, order in current.items():
            if test_type_id not in wanted:
                order.delete()
        for test in tests:
            if test.pk not in current:
                LabOrder.objects.create(
                    site_id=visit.site_id, visit=visit, service_record=record, test_type=test
                )
    return assessment
