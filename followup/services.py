"""Shared follow-up: automatic follow-ups, treatment and follow-up configuration."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from core.permissions import Perm, has_permission_at_any_site, require_site_permission
from followup.models import (
    Appointment,
    AppointmentType,
    Referral,
    ResultFollowUp,
    Treatment,
)
from lab.models import Diagnosis
from rules.models import RuleVersion
from visits.models import RiskAssessment, Visit


class FollowUpError(Exception):
    """The message is Thai text safe to show to the user."""


# Follow-ups


def on_first_notification(event):
    """Handler for testing.first_notification: create the configured follow-ups."""
    diagnosis = Diagnosis.objects.filter(pk=event.payload["diagnosis_id"]).first()
    if diagnosis is not None:
        create_follow_ups(diagnosis)


def create_follow_ups(diagnosis):
    """Create the configured referral and appointments for a diagnosis result."""
    visit = Visit.objects.get(pk=diagnosis.visit_id)
    today = timezone.localdate()
    rules = ResultFollowUp.objects.filter(
        test_type_id=diagnosis.test_type_id, result=diagnosis.result, is_active=True
    ).select_related("appointment_type", "test_type")
    for rule in rules:
        if rule.action == ResultFollowUp.Action.REFERRAL:
            Referral.objects.create(
                site_id=visit.site_id,
                client_id=visit.client_id,
                visit=visit,
                diagnosis=diagnosis,
                source_service_record_id=diagnosis.order.service_record_id,
                reason=f"{rule.test_type.name}: {diagnosis.result}"[:200],
            )
            continue
        if rule.action == ResultFollowUp.Action.APPOINTMENT:
            due = today + timedelta(days=rule.appointment_type.default_days)
        else:
            assessment = RiskAssessment.objects.filter(visit=visit).first()
            window_end = assessment.window_end_date if assessment else None
            if window_end is None or window_end <= today:
                continue
            due = window_end
        already = Appointment.objects.filter(
            client_id=visit.client_id,
            appointment_type=rule.appointment_type,
            due_date=due,
            status=Appointment.Status.SCHEDULED,
        ).exists()
        if not already:
            Appointment.objects.create(
                site_id=visit.site_id,
                client_id=visit.client_id,
                visit=visit,
                appointment_type=rule.appointment_type,
                module_id=diagnosis.order.service_record.module_id,
                due_date=due,
                created_automatically=True,
            )


# Treatment


def record_treatment(visit_id, *, drug, dose, note="", diagnosis_id=None):
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(pk=visit_id)
        require_site_permission(Perm.TREATMENT_RECORD, visit.site_id)
        if visit.status == Visit.Status.LEFT:
            raise FollowUpError("Visit นี้ออกก่อนรับบริการแล้ว")
        if not drug.strip() or not dose.strip():
            raise FollowUpError("กรอกยาและขนาดให้ครบ")
        diagnosis = None
        if diagnosis_id is not None:
            diagnosis = Diagnosis.objects.filter(
                pk=diagnosis_id, visit=visit, status=Diagnosis.Status.CURRENT
            ).first()
            if diagnosis is None:
                raise FollowUpError("ผลสรุปที่เลือกไม่ตรงกับ Visit นี้")
        return Treatment.objects.create(
            site_id=visit.site_id,
            visit=visit,
            diagnosis=diagnosis,
            drug=drug.strip(),
            dose=dose.strip(),
            note=note.strip(),
        )


# Configuration (Super admin)


def _require_system_manage():
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")


def save_appointment_type(*, code, name, default_days, is_active=True, appointment_type=None):
    _require_system_manage()
    if appointment_type is None:
        appointment_type = AppointmentType(code=code.strip())
    appointment_type.name = name.strip()
    appointment_type.default_days = default_days
    appointment_type.is_active = is_active
    appointment_type.save()
    return appointment_type


def _allowed_results(test_type):
    version = RuleVersion.objects.filter(
        rule__code=test_type.interpretation_rule_code, status=RuleVersion.Status.ACTIVE
    ).first()
    return version.allowed_results if version else None


def add_result_follow_up(test_type, *, result, action, appointment_type=None):
    _require_system_manage()
    if action not in ResultFollowUp.Action.values:
        raise FollowUpError("งานที่สร้างไม่ถูกต้อง")
    allowed = _allowed_results(test_type)
    if allowed is None:
        raise FollowUpError("การตรวจนี้ยังไม่มีกฎแปลผลที่ใช้งานอยู่")
    if result not in allowed:
        raise FollowUpError(f"ผลสรุปต้องเป็นค่าที่กฎแปลผลออกได้: {', '.join(allowed)}")
    needs_type = action != ResultFollowUp.Action.REFERRAL
    if needs_type and appointment_type is None:
        raise FollowUpError("เลือกประเภทนัด")
    return ResultFollowUp.objects.create(
        test_type=test_type,
        result=result,
        action=action,
        appointment_type=appointment_type if needs_type else None,
    )


def toggle_active(item):
    _require_system_manage()
    item.is_active = not item.is_active
    item.save()
