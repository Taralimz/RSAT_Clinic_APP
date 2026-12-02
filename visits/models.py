from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.base import SiteScopedModel


class ServiceSession(SiteScopedModel):
    """One service round at a site: a regular clinic day or a mobile outreach."""

    class Kind(models.TextChoices):
        FIXED = "fixed", "ประจำที่"
        MOBILE = "mobile", "Mobile"

    kind = models.CharField("ประเภท", max_length=10, choices=Kind.choices)
    service_date = models.DateField("วันที่ให้บริการ", default=timezone.localdate)
    location_name = models.CharField("สถานที่", max_length=200, blank=True)
    latitude = models.DecimalField("ละติจูด", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("ลองจิจูด", max_digits=9, decimal_places=6, null=True, blank=True)
    closed_at = models.DateTimeField("เวลาปิดรอบ", null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        db_table = "service_session"

    def __str__(self):
        place = f" {self.location_name}" if self.location_name else ""
        return f"{self.service_date} {self.get_kind_display()}{place}"

    @property
    def is_open(self):
        return self.closed_at is None


class Visit(SiteScopedModel):
    """One time a client comes for service. Status moves only forward, or to LEFT."""

    class Status(models.TextChoices):
        REGISTRATION = "registration", "ลงทะเบียน"
        PRETEST = "pretest", "Pre-test"
        SPECIMEN = "specimen", "เจาะเลือด"
        WAITING_RESULT = "waiting_result", "รอผล"
        POSTTEST = "posttest", "Post-test"
        DONE = "done", "เสร็จ"
        LEFT = "left", "ออกก่อนรับบริการ"

    FLOW = (
        Status.REGISTRATION,
        Status.PRETEST,
        Status.SPECIMEN,
        Status.WAITING_RESULT,
        Status.POSTTEST,
        Status.DONE,
    )
    FINISHED = (Status.DONE, Status.LEFT)

    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="visits")
    session = models.ForeignKey(ServiceSession, on_delete=models.PROTECT, related_name="visits")
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices)
    source = models.CharField("ที่มาของเคส", max_length=50)
    source_detail = models.CharField("รายละเอียดที่มา", max_length=100, blank=True)
    kp = models.CharField("กลุ่ม KP ณ วันนั้น", max_length=50, blank=True)
    pending_results_note = models.TextField("เหตุผลที่จบ Visit โดยมีผลค้าง", blank=True)

    class Meta:
        db_table = "visit"
        constraints = [
            models.UniqueConstraint(
                fields=["client"],
                condition=Q(deleted_at__isnull=True) & ~Q(status__in=["done", "left"]),
                name="one_unfinished_visit_per_client",
            )
        ]

    def __str__(self):
        return f"{self.client_id} {self.status}"

    def next_status(self):
        if self.status not in self.FLOW or self.status == self.Status.DONE:
            return None
        return self.FLOW[self.FLOW.index(self.status) + 1]


class RiskAssessment(SiteScopedModel):
    """Core Pre-test data. Standard risk questions will be added later."""

    visit = models.OneToOneField(Visit, on_delete=models.PROTECT, related_name="risk_assessment")
    last_risk_date = models.DateField("วันที่เสี่ยงล่าสุด", null=True, blank=True)
    window_end_date = models.DateField("วันสิ้นสุด Window period", null=True, blank=True)

    class Meta:
        db_table = "risk_assessment"


class VisitEvent(SiteScopedModel):
    """When a visit entered a status. The time is the server's, recorded at the click."""

    visit = models.ForeignKey(Visit, on_delete=models.PROTECT, related_name="events")
    status = models.CharField("สถานะ", max_length=20, choices=Visit.Status.choices)
    at = models.DateTimeField("เวลา", default=timezone.now)

    class Meta:
        db_table = "visit_event"
        ordering = ["at", "pk"]
