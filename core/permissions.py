"""Role permissions from docs/permissions.md. Anything not listed here is denied.

Permissions apply per site: a role held at one site grants nothing at another, and
Django's is_superuser grants nothing. Check permissions in the service layer.
"""
from enum import StrEnum

from django.core.exceptions import PermissionDenied

from core.context import current_site_ids, get_actor_id
from core.models import Site, UserSite


class Perm(StrEnum):
    CLIENT_LIST = "client.list"
    CLIENT_LIST_UIC_ONLY = "client.list_uic_only"
    CLIENT_REGISTER = "client.register"
    CLIENT_LINK = "client.link"
    CLIENT_EDIT = "client.edit"
    PII_REVEAL = "pii.reveal"
    QUEUE_MANAGE = "queue.manage"
    COUNSELING_RECORD = "counseling.record"
    LAB_REPORT = "lab.report"
    LAB_CONFIRM = "lab.confirm"
    LAB_VIEW_UNCONFIRMED = "lab.view_unconfirmed"
    LAB_VIEW_CONFIRMED = "lab.view_confirmed"
    RESULT_VIEW_CROSS_SITE = "result.view_cross_site"
    RESULT_NOTIFY = "result.notify"
    TREATMENT_RECORD = "treatment.record"
    LINKAGE_MANAGE = "linkage.manage"
    APPOINTMENT_MANAGE = "appointment.manage"
    DASHBOARD_VIEW = "dashboard.view"
    REPORT_VIEW = "report.view"
    REPORT_CASE_LIST = "report.case_list"
    EXPORT_DEIDENTIFIED = "export.deidentified"
    USER_MANAGE = "user.manage"
    SITE_SETTINGS = "site.settings"
    SYSTEM_MANAGE = "system.manage"
    RULE_DRAFT = "rule.draft"
    FORM_EDIT = "form.edit"
    FORM_APPROVE = "form.approve"
    AUDIT_VIEW = "audit.view"


FULL = "full"
ASSIGNED = "assigned"


def _grant(level, *permissions):
    return {permission: level for permission in permissions}


ROLE_PERMISSIONS = {
    "REC": _grant(
        FULL,
        Perm.CLIENT_LIST,
        Perm.CLIENT_REGISTER,
        Perm.CLIENT_LINK,
        Perm.CLIENT_EDIT,
        Perm.PII_REVEAL,
        Perm.QUEUE_MANAGE,
        Perm.APPOINTMENT_MANAGE,
    ),
    "CNS": _grant(
        FULL,
        Perm.CLIENT_LIST,
        Perm.CLIENT_REGISTER,
        Perm.CLIENT_LINK,
        Perm.CLIENT_EDIT,
        Perm.PII_REVEAL,
        Perm.QUEUE_MANAGE,
        Perm.COUNSELING_RECORD,
        Perm.LAB_VIEW_CONFIRMED,
        Perm.RESULT_VIEW_CROSS_SITE,
        Perm.RESULT_NOTIFY,
        Perm.LINKAGE_MANAGE,
        Perm.APPOINTMENT_MANAGE,
    ),
    "LAB": _grant(
        FULL,
        Perm.CLIENT_LIST_UIC_ONLY,
        Perm.QUEUE_MANAGE,
        Perm.LAB_REPORT,
        Perm.LAB_VIEW_UNCONFIRMED,
        Perm.LAB_VIEW_CONFIRMED,
    ),
    "MT": _grant(
        FULL,
        Perm.CLIENT_LIST,
        Perm.PII_REVEAL,
        Perm.QUEUE_MANAGE,
        Perm.LAB_REPORT,
        Perm.LAB_CONFIRM,
        Perm.LAB_VIEW_UNCONFIRMED,
        Perm.LAB_VIEW_CONFIRMED,
        Perm.RESULT_VIEW_CROSS_SITE,
    ),
    "LNK": _grant(
        ASSIGNED,
        Perm.CLIENT_LIST,
        Perm.PII_REVEAL,
        Perm.LAB_VIEW_CONFIRMED,
        Perm.RESULT_VIEW_CROSS_SITE,
        Perm.LINKAGE_MANAGE,
        Perm.APPOINTMENT_MANAGE,
    ),
    "MD": _grant(
        FULL,
        Perm.CLIENT_LIST,
        Perm.PII_REVEAL,
        Perm.QUEUE_MANAGE,
        Perm.LAB_VIEW_CONFIRMED,
        Perm.RESULT_VIEW_CROSS_SITE,
        Perm.TREATMENT_RECORD,
        Perm.LINKAGE_MANAGE,
        Perm.APPOINTMENT_MANAGE,
    ),
    "SA": _grant(
        FULL,
        Perm.CLIENT_LIST,
        Perm.QUEUE_MANAGE,
        Perm.DASHBOARD_VIEW,
        Perm.REPORT_VIEW,
        Perm.REPORT_CASE_LIST,
        Perm.USER_MANAGE,
        Perm.SITE_SETTINGS,
        Perm.AUDIT_VIEW,
    ),
    "ME": _grant(
        FULL,
        Perm.DASHBOARD_VIEW,
        Perm.REPORT_VIEW,
        Perm.REPORT_CASE_LIST,
        Perm.EXPORT_DEIDENTIFIED,
        Perm.FORM_APPROVE,
    ),
    "RES": _grant(FULL, Perm.EXPORT_DEIDENTIFIED),
    "FA": _grant(FULL, Perm.FORM_EDIT),
    "SU": _grant(
        FULL,
        Perm.DASHBOARD_VIEW,
        Perm.REPORT_VIEW,
        Perm.USER_MANAGE,
        Perm.SITE_SETTINGS,
        Perm.SYSTEM_MANAGE,
        Perm.RULE_DRAFT,
        Perm.FORM_APPROVE,
        Perm.AUDIT_VIEW,
    ),
}


def site_levels(permission):
    """Map each site in scope where the actor holds this permission to its level."""
    actor_id = get_actor_id()
    if actor_id is None:
        return {}
    memberships = UserSite.objects.filter(
        user_id=actor_id, site_id__in=current_site_ids()
    ).values_list("site_id", "role__code")
    levels = {}
    for site_id, role_code in memberships:
        level = ROLE_PERMISSIONS.get(role_code, {}).get(permission)
        if level and levels.get(site_id) != FULL:
            levels[site_id] = level
    return levels


def require_site_permission(permission, site_id):
    if site_levels(permission).get(site_id) != FULL:
        raise PermissionDenied(f"Missing permission: {permission}")


def require_any_site_permission(permission):
    if FULL not in site_levels(permission).values():
        raise PermissionDenied(f"Missing permission: {permission}")


def has_permission_at_any_site(permission):
    """For central work such as rules, which belongs to no single site."""
    actor_id = get_actor_id()
    if actor_id is None:
        return False
    roles = [
        code for code, granted in ROLE_PERMISSIONS.items() if granted.get(permission) == FULL
    ]
    return UserSite.objects.filter(
        user_id=actor_id,
        role__code__in=roles,
        site__status__in=Site.ACCESSIBLE_STATUSES,
        site__deleted_at__isnull=True,
    ).exists()
