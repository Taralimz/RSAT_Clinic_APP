from django.core.exceptions import PermissionDenied

from core.permissions import Perm, has_permission_at_any_site
from lab.models import TestType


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


def active_test_types():
    return TestType.objects.filter(is_active=True)
