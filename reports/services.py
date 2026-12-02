"""Report configuration (D84): which group a test reports under, how results count."""
from django.core.exceptions import PermissionDenied
from django.db import transaction

from core.models import ChoiceOption
from core.permissions import Perm, has_permission_at_any_site
from reports.models import ResultClass
from rules.models import RuleVersion


class ReportConfigError(Exception):
    """The message is Thai text safe to show to the user."""


def _require_system_manage():
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")


def set_report_group(test_type, code):
    _require_system_manage()
    if code and not ChoiceOption.objects.filter(
        group=ChoiceOption.Group.REPORT_TEST_GROUP, code=code, is_active=True
    ).exists():
        raise ReportConfigError("กลุ่มรายงานไม่ถูกต้อง")
    test_type.report_group = code
    test_type.save()
    return test_type


def _allowed_results(test_type):
    version = RuleVersion.objects.filter(
        rule__code=test_type.interpretation_rule_code, status=RuleVersion.Status.ACTIVE
    ).first()
    return version.allowed_results if version else None


def set_result_class(test_type, *, result, category):
    """Say how one rule result counts. Setting it again replaces the earlier choice."""
    _require_system_manage()
    if category not in ResultClass.Category.values:
        raise ReportConfigError("ประเภทผลในรายงานไม่ถูกต้อง")
    allowed = _allowed_results(test_type)
    if allowed is None:
        raise ReportConfigError("การตรวจนี้ยังไม่มีกฎแปลผลที่ใช้งานอยู่")
    if result not in allowed:
        raise ReportConfigError(f"ผลสรุปต้องเป็นค่าที่กฎแปลผลออกได้: {', '.join(allowed)}")
    with transaction.atomic():
        current = (
            ResultClass.objects.select_for_update()
            .filter(test_type=test_type, result=result)
            .first()
        )
        if current is not None:
            if current.category == category:
                return current
            current.delete()
        return ResultClass.objects.create(test_type=test_type, result=result, category=category)


def remove_result_class(item):
    _require_system_manage()
    item.delete()
