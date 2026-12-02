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
        return f"{self.service_date} {self.point_name}"

    @property
    def point_name(self):
        """The service point without the date, such as "Mobile ตลาด A" (D94)."""
        place = f" {self.location_name}" if self.location_name else ""
        return f"{self.get_kind_display()}{place}"

    @property
    def is_open(self):
        return self.closed_at is None


class SessionStaff(SiteScopedModel):
    """Who was on duty in a session (D90). Staff may join or leave during the day."""

    session = models.ForeignKey(
        ServiceSession, on_delete=models.PROTECT, related_name="staff_on_duty"
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    started_at = models.DateTimeField("เริ่มประจำ", default=timezone.now)
    ended_at = models.DateTimeField("ออกจากรอบ", null=True, blank=True)

    class Meta:
        db_table = "session_staff"
        ordering = ["started_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "user"],
                condition=Q(deleted_at__isnull=True) & Q(ended_at__isnull=True),
                name="one_active_duty_per_session_user",
            )
        ]


class Visit(SiteScopedModel):
    """One encounter: one time a client comes for service.

    The status is generic. Each service's own steps live on its service record
    (docs/architecture.md section 3), so new modules need no new visit status.
    """

    class Status(models.TextChoices):
        WAITING = "waiting", "รอรับบริการ"
        IN_SERVICE = "in_service", "กำลังรับบริการ"
        DONE = "done", "เสร็จ"
        LEFT = "left", "ออกก่อนรับบริการ"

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



class RiskAssessment(SiteScopedModel):
    """Core Pre-test data. Standard risk questions will be added later."""

    visit = models.OneToOneField(Visit, on_delete=models.PROTECT, related_name="risk_assessment")
    service_record = models.ForeignKey(
        "visits.ServiceRecord",
        on_delete=models.PROTECT,
        related_name="risk_assessments",
    )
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


class ServiceEpisode(SiteScopedModel):
    """Continuous care in one module, such as PrEP or ART, across many encounters.

    Returning to care after an episode ended starts a new episode, so history and
    retention counts stay correct.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "กำลังดูแล"
        ENDED = "ended", "สิ้นสุดแล้ว"

    client = models.ForeignKey(
        "clients.Client", on_delete=models.PROTECT, related_name="service_episodes"
    )
    module = models.ForeignKey("core.ServiceModule", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.ACTIVE
    )
    started_on = models.DateField("วันเริ่ม")
    ended_on = models.DateField("วันสิ้นสุด", null=True, blank=True)
    end_reason = models.TextField("เหตุผลที่สิ้นสุด", blank=True)

    class Meta:
        db_table = "service_episode"
        ordering = ["-started_on", "-pk"]
        constraints = [
            models.UniqueConstraint(
                # Per site: see visits/encounter.py _active_episode.
                fields=["client", "module", "site"],
                condition=Q(deleted_at__isnull=True) & Q(status="active"),
                name="one_active_episode_per_client_module",
            ),
            models.CheckConstraint(
                condition=Q(status="active", ended_on__isnull=True)
                | Q(status="ended", ended_on__isnull=False),
                name="episode_end_date_matches_status",
            ),
        ]


class ServiceRecord(SiteScopedModel):
    """One service given in one encounter. Module-specific tables hang off this row."""

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "กำลังให้บริการ"
        COMPLETED = "completed", "เสร็จ"
        CANCELLED = "cancelled", "ยกเลิก"

    encounter = models.ForeignKey(Visit, on_delete=models.PROTECT, related_name="service_records")
    # Same as encounter.client. Kept here so reports count clients without a join.
    client = models.ForeignKey(
        "clients.Client", on_delete=models.PROTECT, related_name="service_records"
    )
    module = models.ForeignKey("core.ServiceModule", on_delete=models.PROTECT, related_name="+")
    episode = models.ForeignKey(
        ServiceEpisode,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="service_records",
    )
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.IN_PROGRESS
    )
    # Current step code from the module's ModuleSpec.steps. Blank if it has none.
    step = models.CharField("ขั้นตอน", max_length=30, blank=True, default="")
    completed_at = models.DateTimeField("เวลาเสร็จ", null=True, blank=True)
    cancel_reason = models.TextField("เหตุผลที่ยกเลิก", blank=True)

    class Meta:
        db_table = "service_record"
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["encounter", "module"],
                condition=Q(deleted_at__isnull=True) & ~Q(status="cancelled"),
                name="one_live_service_per_encounter_module",
            )
        ]


class ServiceStepEvent(SiteScopedModel):
    """When a service record entered a step. The time is the server's, at the click."""

    service_record = models.ForeignKey(
        ServiceRecord, on_delete=models.PROTECT, related_name="step_events"
    )
    step = models.CharField("ขั้นตอน", max_length=30)
    at = models.DateTimeField("เวลา", default=timezone.now)

    class Meta:
        db_table = "service_step_event"
        ordering = ["at", "pk"]
