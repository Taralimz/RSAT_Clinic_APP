"""Lab catalog, specimens, results and diagnoses.

Results are reported as a versioned ResultSet and confirmed by a different person.
A correction is a new ResultSet; the old one is superseded, never edited. A Diagnosis
comes only from the rules engine at confirmation, and users cannot change it.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q

from core.base import AuditedModel, SiteScopedModel

DEFAULT_WINDOW_DAYS = 14


class LabRecordLocked(Exception):
    """A confirmed result or a diagnosis cannot be edited."""


class TestType(AuditedModel):
    """Central test catalog. Names and windows are configuration, never code."""

    __test__ = False  # Not a pytest test class, despite the name.

    code = models.CharField("รหัส", max_length=50, unique=True)
    name = models.CharField("ชื่อการตรวจ", max_length=200)
    window_days = models.PositiveIntegerField("Window period (วัน)", default=DEFAULT_WINDOW_DAYS)
    interpretation_rule_code = models.CharField("รหัสกฎแปลผล", max_length=100, blank=True)
    # A ChoiceOption code (group report_test_group), such as "hiv". Reports count
    # tests by group, so no test name is written in report code (D84).
    report_group = models.CharField(
        "กลุ่มในรายงาน", max_length=50, blank=True, default="", db_default=""
    )
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "test_type"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Assay(AuditedModel):
    """One measurement within a test, such as A1, A2, A3, Anti-TP or RPR titer.

    Its code is the variable name the interpretation rule reads.
    """

    class Kind(models.TextChoices):
        CHOICE = "choice", "เลือกผล"
        NUMBER = "number", "ตัวเลข"
        TITER = "titer", "Titer"

    test_type = models.ForeignKey(TestType, on_delete=models.PROTECT, related_name="assays")
    code = models.CharField("รหัสตัวแปร", max_length=50)
    name = models.CharField("ชื่อ", max_length=200)
    kind = models.CharField("ชนิดผล", max_length=10, choices=Kind.choices)
    unit = models.CharField("หน่วย", max_length=30, blank=True)
    min_value = models.DecimalField("ค่าต่ำสุด", max_digits=12, decimal_places=3, null=True, blank=True)
    max_value = models.DecimalField("ค่าสูงสุด", max_digits=12, decimal_places=3, null=True, blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "assay"
        ordering = ["sort_order", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["test_type", "code"], name="unique_assay_code")
        ]

    def __str__(self):
        return self.name


class AssayOption(AuditedModel):
    """A selectable result for a choice assay, such as reactive or non-reactive."""

    assay = models.ForeignKey(Assay, on_delete=models.PROTECT, related_name="options")
    code = models.CharField("รหัส", max_length=50)
    label = models.CharField("ข้อความ", max_length=100)
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "assay_option"
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["assay", "code"], name="unique_assay_option")
        ]

    def __str__(self):
        return self.label


class TestKit(AuditedModel):
    __test__ = False

    assay = models.ForeignKey(Assay, on_delete=models.PROTECT, related_name="kits")
    brand = models.CharField("ยี่ห้อ", max_length=200)
    lot = models.CharField("Lot", max_length=100)
    expiry_date = models.DateField("วันหมดอายุ")
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "test_kit"
        ordering = ["expiry_date", "pk"]

    def __str__(self):
        return f"{self.brand} Lot {self.lot} (หมดอายุ {self.expiry_date:%d/%m/%Y})"


class Specimen(SiteScopedModel):
    visit = models.ForeignKey("visits.Visit", on_delete=models.PROTECT, related_name="specimens")
    number = models.CharField("เลขตัวอย่าง", max_length=40, unique=True)
    method = models.CharField("วิธีเก็บ", max_length=50)
    collected_at = models.DateTimeField("เวลาเก็บจริง")

    class Meta:
        db_table = "specimen"

    def __str__(self):
        return self.number


class LabOrder(SiteScopedModel):
    class Status(models.TextChoices):
        ORDERED = "ordered", "สั่งตรวจ"
        REPORTED = "reported", "รอยืนยันผล"
        CONFIRMED = "confirmed", "ยืนยันผลแล้ว"

    visit = models.ForeignKey("visits.Visit", on_delete=models.PROTECT, related_name="lab_orders")
    # The service that ordered the test. Lab is shared by every module that orders tests.
    service_record = models.ForeignKey(
        "visits.ServiceRecord", on_delete=models.PROTECT, related_name="lab_orders"
    )
    test_type = models.ForeignKey(TestType, on_delete=models.PROTECT, related_name="orders")
    specimen = models.ForeignKey(
        Specimen, null=True, blank=True, on_delete=models.PROTECT, related_name="orders"
    )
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


class ResultSet(SiteScopedModel):
    """One report of results for an order. Version 2 and later are corrections."""

    class Status(models.TextChoices):
        REPORTED = "reported", "รอยืนยัน"
        CONFIRMED = "confirmed", "ยืนยันแล้ว"
        REJECTED = "rejected", "ส่งกลับ"
        SUPERSEDED = "superseded", "ถูกแทนที่ด้วยผลแก้ไข"

    order = models.ForeignKey(LabOrder, on_delete=models.PROTECT, related_name="result_sets")
    version = models.PositiveIntegerField("เวอร์ชัน")
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    reported_at = models.DateTimeField("เวลารายงาน")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reviewed_at = models.DateTimeField("เวลายืนยันหรือส่งกลับ", null=True, blank=True)
    correction_reason = models.TextField("เหตุผลที่แก้ผล", blank=True)
    review_note = models.TextField("หมายเหตุผู้ยืนยัน", blank=True)

    class Meta:
        db_table = "result_set"
        constraints = [
            models.UniqueConstraint(fields=["order", "version"], name="unique_result_version"),
            models.UniqueConstraint(
                fields=["order"], condition=Q(status="reported"), name="one_pending_result_set"
            ),
            models.UniqueConstraint(
                fields=["order"], condition=Q(status="confirmed"), name="one_confirmed_result_set"
            ),
            models.CheckConstraint(
                condition=~Q(reviewed_by=F("reported_by")),
                name="reviewer_is_not_reporter",
            ),
            models.CheckConstraint(
                condition=Q(status="reported")
                | (Q(reviewed_by__isnull=False) & Q(reviewed_at__isnull=False)),
                name="reviewed_sets_have_reviewer",
            ),
        ]


class ResultValue(SiteScopedModel):
    """A reported value. Never edited: a correction reports a new ResultSet."""

    result_set = models.ForeignKey(ResultSet, on_delete=models.PROTECT, related_name="values")
    assay = models.ForeignKey(Assay, on_delete=models.PROTECT, related_name="+")
    kit = models.ForeignKey(TestKit, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    option_code = models.CharField(max_length=50, blank=True)
    number = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    titer = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = "result_value"
        constraints = [
            models.UniqueConstraint(fields=["result_set", "assay"], name="unique_value_per_assay")
        ]

    def display(self):
        if self.assay.kind == Assay.Kind.CHOICE:
            option = self.assay.options.filter(code=self.option_code).first()
            return option.label if option else self.option_code
        if self.assay.kind == Assay.Kind.TITER:
            return f"1:{self.titer}"
        unit = f" {self.assay.unit}" if self.assay.unit else ""
        return f"{self.number.normalize():f}{unit}"


class Diagnosis(SiteScopedModel):
    """The interpreted result from the rules engine. Only status and notification change."""

    class Status(models.TextChoices):
        CURRENT = "current", "ใช้อยู่"
        SUPERSEDED = "superseded", "ถูกแทนที่ด้วยผลแก้ไข"

    LOCKED_FIELDS = ("visit_id", "order_id", "result_set_id", "test_type_id", "result", "rule_version_id")

    visit = models.ForeignKey("visits.Visit", on_delete=models.PROTECT, related_name="diagnoses")
    order = models.ForeignKey(LabOrder, on_delete=models.PROTECT, related_name="diagnoses")
    result_set = models.OneToOneField(ResultSet, on_delete=models.PROTECT, related_name="diagnosis")
    test_type = models.ForeignKey(TestType, on_delete=models.PROTECT, related_name="+")
    result = models.CharField("ผลสรุป", max_length=50)
    rule_version = models.ForeignKey("rules.RuleVersion", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.CURRENT
    )
    is_correction = models.BooleanField("เป็นผลแก้ไข", default=False)
    notified_at = models.DateTimeField("เวลาแจ้งผล", null=True, blank=True)

    class Meta:
        db_table = "diagnosis"
        constraints = [
            models.UniqueConstraint(
                fields=["order"], condition=Q(status="current"), name="one_current_diagnosis"
            )
        ]

    def save(self, **kwargs):
        before = self._audit_snapshot or {}
        for name in self.LOCKED_FIELDS:
            if name in before and before[name] != getattr(self, name):
                raise LabRecordLocked("Diagnoses come from the rules engine and cannot be edited")
        super().save(**kwargs)

    def delete(self, using=None, keep_parents=False):
        raise LabRecordLocked("Diagnoses are never deleted")
