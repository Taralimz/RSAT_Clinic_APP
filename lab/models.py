from django.db import models
from django.db.models import Q

from core.base import AuditedModel, SiteScopedModel

DEFAULT_WINDOW_DAYS = 14


class TestType(AuditedModel):
    """Central test catalog. Names and windows are configuration, never code."""

    __test__ = False  # Not a pytest test class, despite the name.

    code = models.CharField("รหัส", max_length=50, unique=True)
    name = models.CharField("ชื่อการตรวจ", max_length=200)
    window_days = models.PositiveIntegerField("Window period (วัน)", default=DEFAULT_WINDOW_DAYS)
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "test_type"
        ordering = ["name"]

    def __str__(self):
        return self.name


class LabOrder(SiteScopedModel):
    class Status(models.TextChoices):
        ORDERED = "ordered", "สั่งตรวจ"

    visit = models.ForeignKey("visits.Visit", on_delete=models.PROTECT, related_name="lab_orders")
    test_type = models.ForeignKey(TestType, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.ORDERED
    )

    class Meta:
        db_table = "lab_order"
        constraints = [
            models.UniqueConstraint(
                fields=["visit", "test_type"],
                condition=Q(deleted_at__isnull=True),
                name="unique_active_order_per_test",
            )
        ]
