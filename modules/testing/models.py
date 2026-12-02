"""Testing module tables. result_notification moved here from followup in R2b.

The table name did not change; migrations moved only Django's model state.
"""
from django.db import models

from core.base import SiteScopedModel


class ResultNotification(SiteScopedModel):
    """Whether a confirmed result was told to the client. Append-only history."""

    class Outcome(models.TextChoices):
        NOTIFIED = "notified", "แจ้งผลแล้ว"
        NOT_NOTIFIED = "not_notified", "ไม่ได้แจ้ง"

    result_set = models.ForeignKey(
        "lab.ResultSet", on_delete=models.PROTECT, related_name="notifications"
    )
    outcome = models.CharField("ผลการแจ้ง", max_length=20, choices=Outcome.choices)
    reason = models.TextField("เหตุผลที่ไม่ได้แจ้ง", blank=True)

    class Meta:
        db_table = "result_notification"
        ordering = ["pk"]
