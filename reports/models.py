"""Report configuration. The numbers themselves come from views in the reporting schema."""
from django.db import models
from django.db.models import Q

from core.base import AuditedModel


class ResultClass(AuditedModel):
    """How a rule result counts in reports, per test (D84).

    Rule results are free codes set by each interpretation rule, so the clinic
    states which ones are positive. Results without a row count as unclassified.
    """

    class Category(models.TextChoices):
        POSITIVE = "positive", "บวก"
        NEGATIVE = "negative", "ลบ"
        INDETERMINATE = "indeterminate", "สรุปไม่ได้"

    test_type = models.ForeignKey(
        "lab.TestType", on_delete=models.PROTECT, related_name="result_classes"
    )
    result = models.CharField("ผลสรุป", max_length=50)
    category = models.CharField("นับเป็น", max_length=20, choices=Category.choices)

    class Meta:
        db_table = "report_result_class"
        ordering = ["test_type", "result"]
        constraints = [
            models.UniqueConstraint(
                fields=["test_type", "result"],
                condition=Q(deleted_at__isnull=True),
                name="one_class_per_test_result",
            )
        ]
