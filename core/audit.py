"""Write audit entries. Call log_access whenever sensitive data is opened."""
from django.apps import apps

from core.context import get_actor_id, get_ip_address

CREATE = "create"
UPDATE = "update"
DELETE = "delete"
VIEW_PII = "view_pii"


def record(
    action, *, model_label, object_pk, site_id=None, changes=None, detail="", user_id=None
):
    """Record an event. Pass user_id only before the actor is set, such as at login."""
    audit_log = apps.get_model("core", "AuditLog")
    return audit_log.objects.create(
        user_id=user_id if user_id is not None else get_actor_id(),
        action=action,
        model_label=model_label,
        object_pk=str(object_pk),
        site_id=site_id,
        changes=changes or {},
        detail=detail,
        ip_address=get_ip_address(),
    )


def log_access(instance, action=VIEW_PII, detail=""):
    return record(
        action,
        model_label=instance._meta.label,
        object_pk=instance.pk,
        site_id=instance.audit_site_id,
        detail=detail,
    )
