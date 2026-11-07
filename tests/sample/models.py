from django.db import models

from core.base import SiteScopedModel


class SampleRecord(SiteScopedModel):
    note = models.CharField(max_length=100)
    secret = models.CharField(max_length=100, blank=True)

    audit_sensitive_fields = frozenset({"secret"})
