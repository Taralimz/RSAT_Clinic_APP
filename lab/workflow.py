"""Specimen collection, result reporting, two-person confirmation and interpretation."""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from core.context import get_actor_id
from core.models import ChoiceOption, Site, User
from core.modules import get_spec, registered_codes
from core.permissions import Perm, require_site_permission
from lab.models import (
    Assay,
    AssayOption,
    Diagnosis,
    LabOrder,
    ResultSet,
    ResultValue,
    Specimen,
    TestKit,
)
from rules.logic import InvalidRule, RuleEvaluationError, RuleInputMissing
from rules.models import RuleResultNotAllowed
from rules.services import NoActiveRule, evaluate_rule
from visits.models import ServiceRecord, Visit


class LabError(Exception):
    """A lab rule was broken. The message is Thai text safe to show to the user."""


@dataclass(frozen=True)
class ReportedValue:
    assay_id: int
    kit_id: Optional[int]
    raw: str


# Specimens


def _next_specimen_number(site, collected_date):
    Site.objects.select_for_update().get(pk=site.pk)
    prefix = f"{site.code}-{collected_date:%y%m%d}-"
    used = Specimen.all_objects.filter(site=site, number__startswith=prefix).count()
    return f"{prefix}{used + 1:03d}"


def record_specimen(visit_id, method, collected_at):
    """Record a collected specimen for every order of the visit not yet covered."""
    with transaction.atomic():
        visit = Visit.objects.select_for_update().select_related("site").get(pk=visit_id)
        require_site_permission(Perm.LAB_REPORT, visit.site_id)
        if not ServiceRecord.objects.filter(collecting_records(), encounter=visit).exists():
            raise LabError("บันทึกตัวอย่างได้เฉพาะเคสที่อยู่ในขั้นเจาะเลือด")
        if not ChoiceOption.objects.filter(
            group=ChoiceOption.Group.SPECIMEN_METHOD, code=method, is_active=True
        ).exists():
            raise LabError("เลือกวิธีเก็บตัวอย่าง")
        # The form records minutes only, so the visit start is compared at minute level.
        visit_minute = visit.created_at.replace(second=0, microsecond=0)
        if collected_at > timezone.now() or collected_at < visit_minute:
            raise LabError("เวลาเก็บต้องอยู่ระหว่างเวลาเริ่ม Visit และเวลาปัจจุบัน")
        orders = list(LabOrder.objects.filter(visit=visit, specimen__isnull=True))
        if not orders:
            raise LabError("ทุกรายการตรวจมีตัวอย่างแล้ว")
        specimen = Specimen.objects.create(
            site_id=visit.site_id,
            visit=visit,
            number=_next_specimen_number(visit.site, timezone.localtime(collected_at).date()),
            method=method,
            collected_at=collected_at,
        )
        for order in orders:
            order.specimen = specimen
            order.save()
    return specimen


def collecting_records():
    """Filter for in-progress service records at their module's specimen step."""
    condition = Q(pk__in=[])
    for code in registered_codes():
        step = get_spec(code).specimen_step
        if step:
            condition |= Q(module__code=code, step=step)
    return Q(status=ServiceRecord.Status.IN_PROGRESS) & condition


def all_orders_have_specimens(visit):
    orders = LabOrder.objects.filter(visit=visit)
    return orders.exists() and not orders.filter(specimen__isnull=True).exists()


def has_confirmed_result(visit):
    return LabOrder.objects.filter(visit=visit, status=LabOrder.Status.CONFIRMED).exists()


# Reporting


def _parse_value(assay, raw):
    raw = raw.strip()
    if assay.kind == Assay.Kind.CHOICE:
        if not AssayOption.objects.filter(assay=assay, code=raw, is_active=True).exists():
            raise LabError(f"ผล {assay.name} ไม่อยู่ในตัวเลือก")
        return {"option_code": raw}
    if assay.kind == Assay.Kind.TITER:
        match = re.fullmatch(r"(?:1\s*:\s*)?(\d{1,6})", raw)
        if not match or int(match[1]) < 1:
            raise LabError(f"Titer ของ {assay.name} ต้องอยู่ในรูป 1:8")
        return {"titer": int(match[1])}
    try:
        number = Decimal(raw)
    except InvalidOperation:
        raise LabError(f"ผล {assay.name} ต้องเป็นตัวเลข") from None
    if not number.is_finite():
        raise LabError(f"ผล {assay.name} ต้องเป็นตัวเลข")
    if assay.min_value is not None and number < assay.min_value:
        raise LabError(f"ผล {assay.name} ต่ำกว่าช่วงที่ยอมรับ")
    if assay.max_value is not None and number > assay.max_value:
        raise LabError(f"ผล {assay.name} สูงกว่าช่วงที่ยอมรับ")
    return {"number": number}


def _valid_kit(assay, kit_id, today):
    if kit_id is None:
        if assay.kits.filter(is_active=True).exists():
            raise LabError(f"เลือกชุดตรวจของ {assay.name}")
        return None
    kit = TestKit.objects.filter(pk=kit_id, assay=assay, is_active=True).first()
    if kit is None:
        raise LabError(f"ชุดตรวจของ {assay.name} ไม่ถูกต้อง")
    if kit.expiry_date < today:
        raise LabError(f"ชุดตรวจของ {assay.name} หมดอายุแล้ว")
    return kit


def report_results(order_id, values, correction_reason=""):
    """Report results for an order. On a confirmed order this is a correction."""
    with transaction.atomic():
        order = LabOrder.objects.select_for_update().select_related("test_type").get(pk=order_id)
        require_site_permission(Perm.LAB_REPORT, order.site_id)
        if order.specimen_id is None:
            raise LabError("ยังไม่มีตัวอย่างสำหรับรายการนี้")
        if order.result_sets.filter(status=ResultSet.Status.REPORTED).exists():
            raise LabError("มีผลที่รอยืนยันอยู่แล้ว")
        correcting = order.status == LabOrder.Status.CONFIRMED
        if correcting and not correction_reason.strip():
            raise LabError("การแก้ผลที่ยืนยันแล้วต้องระบุเหตุผล")
        if not values:
            raise LabError("กรอกผลอย่างน้อย 1 รายการ")

        assays = {a.pk: a for a in Assay.objects.filter(test_type=order.test_type, is_active=True)}
        today = timezone.localdate()
        parsed = []
        for value in values:
            assay = assays.get(value.assay_id)
            if assay is None:
                raise LabError("รายการผลไม่ตรงกับการตรวจนี้")
            parsed.append((assay, _valid_kit(assay, value.kit_id, today), _parse_value(assay, value.raw)))
        if len({assay.pk for assay, _, _ in parsed}) != len(parsed):
            raise LabError("กรอกผลซ้ำ")

        latest = ResultSet.objects.filter(order=order).aggregate(Max("version"))["version__max"]
        result_set = ResultSet.objects.create(
            site_id=order.site_id,
            order=order,
            version=(latest or 0) + 1,
            status=ResultSet.Status.REPORTED,
            reported_by_id=get_actor_id(),
            reported_at=timezone.now(),
            correction_reason=correction_reason.strip() if correcting else "",
        )
        for assay, kit, fields in parsed:
            ResultValue.objects.create(
                site_id=order.site_id, result_set=result_set, assay=assay, kit=kit, **fields
            )
        if not correcting:
            order.status = LabOrder.Status.REPORTED
            order.save()
    return result_set


# Interpretation and confirmation


def _fact(value):
    if value.option_code:
        return value.option_code
    if value.titer is not None:
        return value.titer
    number = value.number
    return int(number) if number == number.to_integral_value() else float(number)


def facts_for(result_set):
    return {
        value.assay.code: _fact(value)
        for value in result_set.values.select_related("assay")
    }


def interpret(result_set):
    """Run the test's rule. Raises LabError when no result can be given."""
    code = result_set.order.test_type.interpretation_rule_code
    if not code:
        return None
    try:
        return evaluate_rule(code, facts_for(result_set))
    except NoActiveRule:
        raise LabError("ยังไม่มีกฎแปลผลที่อนุมัติสำหรับการตรวจนี้") from None
    except RuleInputMissing as missing:
        raise LabError(f"ต้องรายงานผล {missing.name} เพิ่มก่อนจึงแปลผลได้") from None
    except (RuleEvaluationError, RuleResultNotAllowed, InvalidRule):
        raise LabError("กฎแปลผลใช้กับค่าที่รายงานไม่ได้ ให้ตรวจผลหรือแจ้งผู้ดูแลกฎ") from None


def preview(result_set):
    """What confirmation would produce, for the reviewer to see first."""
    try:
        result = interpret(result_set)
    except LabError as problem:
        return None, str(problem)
    return result, ""


def _locked_set_for_review(result_set_id):
    result_set = (
        ResultSet.objects.select_for_update()
        .select_related("order__test_type")
        .get(pk=result_set_id)
    )
    require_site_permission(Perm.LAB_CONFIRM, result_set.site_id)
    if result_set.status != ResultSet.Status.REPORTED:
        raise LabError("ผลนี้ไม่ได้อยู่ในสถานะรอยืนยัน")
    actor_id = get_actor_id()
    if result_set.reported_by_id == actor_id:
        raise PermissionDenied("The person who reported a result cannot confirm it")
    if not User.objects.get(pk=actor_id).license_number:
        raise PermissionDenied("Confirming results needs a professional license number")
    return result_set


def confirm_results(result_set_id):
    with transaction.atomic():
        result_set = _locked_set_for_review(result_set_id)
        order = LabOrder.objects.select_for_update().get(pk=result_set.order_id)
        interpreted = interpret(result_set)

        previous = ResultSet.objects.filter(order=order, status=ResultSet.Status.CONFIRMED).first()
        if previous is not None:
            previous.status = ResultSet.Status.SUPERSEDED
            previous.save()
            for diagnosis in Diagnosis.objects.filter(order=order, status=Diagnosis.Status.CURRENT):
                diagnosis.status = Diagnosis.Status.SUPERSEDED
                diagnosis.save()

        result_set.status = ResultSet.Status.CONFIRMED
        result_set.reviewed_by_id = get_actor_id()
        result_set.reviewed_at = timezone.now()
        result_set.save()
        order.status = LabOrder.Status.CONFIRMED
        order.save()

        if interpreted is not None:
            Diagnosis.objects.create(
                site_id=order.site_id,
                visit_id=order.visit_id,
                order=order,
                result_set=result_set,
                test_type_id=order.test_type_id,
                result=interpreted.value,
                rule_version_id=interpreted.rule_version_id,
                is_correction=previous is not None,
            )
    return result_set


def reject_results(result_set_id, note):
    if not note.strip():
        raise LabError("ระบุเหตุผลที่ส่งกลับ")
    with transaction.atomic():
        result_set = _locked_set_for_review(result_set_id)
        result_set.status = ResultSet.Status.REJECTED
        result_set.reviewed_by_id = get_actor_id()
        result_set.reviewed_at = timezone.now()
        result_set.review_note = note.strip()
        result_set.save()
        order = LabOrder.objects.select_for_update().get(pk=result_set.order_id)
        if order.status == LabOrder.Status.REPORTED:
            order.status = LabOrder.Status.ORDERED
            order.save()
    return result_set


def confirmed_results(visit):
    """What counselors may see: confirmed result sets and current diagnoses only."""
    require_site_permission(Perm.LAB_VIEW_CONFIRMED, visit.site_id)
    sets = (
        ResultSet.objects.filter(order__visit=visit, status=ResultSet.Status.CONFIRMED)
        .select_related("order__test_type", "order__specimen")
        .prefetch_related("values__assay", "values__kit")
    )
    diagnoses = {
        d.result_set_id: d
        for d in Diagnosis.objects.filter(visit=visit, status=Diagnosis.Status.CURRENT)
    }
    return [(result_set, diagnoses.get(result_set.pk)) for result_set in sets]
