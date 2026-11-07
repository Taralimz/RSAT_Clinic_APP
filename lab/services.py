"""Central lab catalog. Only a Super admin may change it, and every change is audited."""
import re

from django.core.exceptions import PermissionDenied

from core.permissions import Perm, has_permission_at_any_site
from lab.models import Assay, AssayOption, TestKit, TestType
from rules.models import Rule

VARIABLE_CODE = re.compile(r"^[a-z][a-z0-9_]{0,49}$")


class CatalogError(Exception):
    """The message is Thai text safe to show to the user."""


def _require_system_manage():
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")


def save_test_type(*, code, name, window_days, is_active=True, test_type=None):
    """Create or edit a catalog entry. A code never changes, since orders refer to it.

    A new window applies to Pre-test records saved afterwards. Saved records keep the
    window end date they were given.
    """
    _require_system_manage()
    if test_type is None:
        test_type = TestType(code=code.strip())
    test_type.name = name.strip()
    test_type.window_days = window_days
    test_type.is_active = is_active
    test_type.save()
    return test_type


def set_interpretation_rule(test_type, rule_code):
    """Link a test to an interpretation rule. Confirmation needs that rule to be live."""
    _require_system_manage()
    if rule_code and not Rule.objects.filter(
        code=rule_code, category=Rule.Category.INTERPRETATION
    ).exists():
        raise CatalogError("ไม่พบกฎแปลผลนี้")
    test_type.interpretation_rule_code = rule_code
    test_type.save()


def add_assay(test_type, *, code, name, kind, unit="", min_value=None, max_value=None):
    _require_system_manage()
    if not VARIABLE_CODE.match(code):
        raise CatalogError("รหัสตัวแปรใช้ได้เฉพาะ a-z, 0-9 และ _ และต้องขึ้นต้นด้วยตัวอักษร")
    if kind not in Assay.Kind.values:
        raise CatalogError("ชนิดผลไม่ถูกต้อง")
    if min_value is not None and max_value is not None and min_value > max_value:
        raise CatalogError("ค่าต่ำสุดต้องไม่มากกว่าค่าสูงสุด")
    if Assay.objects.filter(test_type=test_type, code=code).exists():
        raise CatalogError("รหัสตัวแปรนี้มีอยู่แล้ว")
    return Assay.objects.create(
        test_type=test_type,
        code=code,
        name=name.strip(),
        kind=kind,
        unit=unit.strip(),
        min_value=min_value,
        max_value=max_value,
        sort_order=test_type.assays.count(),
    )


def add_assay_option(assay, *, code, label):
    _require_system_manage()
    if assay.kind != Assay.Kind.CHOICE:
        raise CatalogError("เพิ่มตัวเลือกได้เฉพาะผลชนิดเลือกผล")
    if not VARIABLE_CODE.match(code):
        raise CatalogError("รหัสใช้ได้เฉพาะ a-z, 0-9 และ _ และต้องขึ้นต้นด้วยตัวอักษร")
    if AssayOption.objects.filter(assay=assay, code=code).exists():
        raise CatalogError("รหัสนี้มีอยู่แล้ว")
    return AssayOption.objects.create(assay=assay, code=code, label=label.strip())


def add_kit(assay, *, brand, lot, expiry_date):
    _require_system_manage()
    if not brand.strip() or not lot.strip() or expiry_date is None:
        raise CatalogError("กรอกยี่ห้อ Lot และวันหมดอายุให้ครบ")
    return TestKit.objects.create(
        assay=assay, brand=brand.strip(), lot=lot.strip(), expiry_date=expiry_date
    )


def toggle_active(item):
    """Deactivate instead of deleting, since past results refer to these rows."""
    _require_system_manage()
    item.is_active = not item.is_active
    item.save()


def active_test_types():
    return TestType.objects.filter(is_active=True)
