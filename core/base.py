"""Abstract models that enforce audit, soft delete and site isolation.

Service tables must inherit SiteScopedModel. Known bypasses are raw SQL and
Model._base_manager, which Django needs for saves and forward relations. Do not
use either to read service data.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.utils import timezone

from core import audit
from core.context import current_site_ids, get_actor_id


class AuditedQuerySet(models.QuerySet):
    """Blocks bulk writes that would skip the audit trail."""

    def delete(self):
        with transaction.atomic():
            count = sum(obj.delete()[0] for obj in self)
        return count, {self.model._meta.label: count}

    delete.alters_data = True
    delete.queryset_only = True

    def update(self, **kwargs):
        raise NotImplementedError("Bulk update skips audit; save each instance")

    def bulk_create(self, *args, **kwargs):
        raise NotImplementedError("Bulk create skips audit; save each instance")

    def bulk_update(self, *args, **kwargs):
        raise NotImplementedError("Bulk update skips audit; save each instance")


class AuditedManager(models.Manager.from_queryset(AuditedQuerySet)):
    def __init__(self, include_deleted=False):
        super().__init__()
        self.include_deleted = include_deleted

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.include_deleted:
            return queryset
        return queryset.filter(deleted_at__isnull=True)


class SiteScopedManager(AuditedManager):
    def get_queryset(self):
        return super().get_queryset().filter(site_id__in=current_site_ids())


class AuditMixin(models.Model):
    """Records every create and change in the same transaction as the write."""

    # Attribute names whose values must never be copied into audit_log.
    audit_sensitive_fields = frozenset()
    audit_ignored_fields = frozenset()
    _audit_snapshot = None

    class Meta:
        abstract = True

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._audit_snapshot = instance._audit_values()
        return instance

    def refresh_from_db(self, using=None, fields=None, from_queryset=None):
        super().refresh_from_db(using=using, fields=fields, from_queryset=from_queryset)
        values = self._audit_values()
        if fields is None:
            self._audit_snapshot = values
        else:
            attnames = self._attnames(fields)
            refreshed = {k: v for k, v in values.items() if k in attnames}
            self._audit_snapshot = {**(self._audit_snapshot or {}), **refreshed}

    @property
    def audit_site_id(self):
        return getattr(self, "site_id", None)

    def _attnames(self, field_names):
        return {self._meta.get_field(name).attname for name in field_names}

    def _audit_values(self):
        return {
            field.attname: self.__dict__[field.attname]
            for field in self._meta.concrete_fields
            if field.attname in self.__dict__
        }

    def _audit_changes(self, before, after, names, adding):
        changes = {}
        for name in names:
            if not adding and name in before and before[name] == after[name]:
                continue
            if name in self.audit_sensitive_fields:
                changes[name] = {"changed": True}
            else:
                changes[name] = {"before": before.get(name), "after": after[name]}
        return changes

    def save(self, *, audit_action=None, **kwargs):
        adding = self._state.adding
        update_fields = kwargs.get("update_fields")
        with transaction.atomic():
            super().save(**kwargs)
            before = self._audit_snapshot or {}
            after = self._audit_values()
            saved = after
            if update_fields is not None:
                attnames = self._attnames(update_fields)
                saved = {k: v for k, v in after.items() if k in attnames}
            names = set(saved) - self.audit_ignored_fields
            changes = self._audit_changes(before, after, names, adding)
            action = audit_action or (audit.CREATE if adding else audit.UPDATE)
            if changes or action != audit.UPDATE:
                audit.record(
                    action,
                    model_label=self._meta.label,
                    object_pk=self.pk,
                    site_id=self.audit_site_id,
                    changes=changes,
                )
            self._audit_snapshot = {**before, **saved}


class AuditedModel(AuditMixin):
    """Base for all application tables: who/when columns and soft delete."""

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    audit_ignored_fields = frozenset(
        {"created_at", "created_by_id", "updated_at", "updated_by_id"}
    )

    objects = AuditedManager()
    all_objects = AuditedManager(include_deleted=True)

    class Meta:
        abstract = True

    def save(self, **kwargs):
        actor_id = get_actor_id()
        if self._state.adding:
            self.created_by_id = actor_id
        self.updated_by_id = actor_id
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {
                *kwargs["update_fields"],
                "updated_at",
                "updated_by",
            }
        super().save(**kwargs)

    def delete(self, using=None, keep_parents=False):
        """Soft delete. Rows are never removed by application code."""
        if self.deleted_at is not None:
            return 0, {}
        self.deleted_at = timezone.now()
        self.deleted_by_id = get_actor_id()
        self.save(update_fields=["deleted_at", "deleted_by"], audit_action=audit.DELETE)
        return 1, {self._meta.label: 1}


class SiteScopedModel(AuditedModel):
    """Base for service tables. Reads and writes are limited to the current scope."""

    site = models.ForeignKey("core.Site", on_delete=models.PROTECT, related_name="+")

    objects = SiteScopedManager()
    all_objects = SiteScopedManager(include_deleted=True)

    class Meta:
        abstract = True

    def save(self, **kwargs):
        original_site_id = (self._audit_snapshot or {}).get("site_id")
        if original_site_id is not None and original_site_id != self.site_id:
            raise PermissionDenied("Records cannot move between sites by editing")
        if self.site_id not in current_site_ids():
            raise PermissionDenied("Record belongs to a site outside the current scope")
        if self._state.adding and self.pk is not None:
            # Without this, a hand-built instance could overwrite another site's row.
            kwargs["force_insert"] = True
        super().save(**kwargs)
