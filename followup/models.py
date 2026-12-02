"""Post-test notification, follow-up configuration, referrals, appointments, treatment."""
from django.db import models
from django.db.models import Q

from core.base import AuditedModel, SiteScopedModel


class AppointmentType(AuditedModel):
    """Central configuration, such as retest at 45 days or treatment follow-up."""

    code = models.CharField("รหัส", max_length=50, unique=True)
    name = models.CharField("ชื่อ", max_length=200)
    default_days = models.PositiveIntegerField("นัดหลังวันแจ้งผล (วัน)")
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "appointment_type"
        ordering = ["default_days", "pk"]

    def __str__(self):
        return self.name


class ResultFollowUp(AuditedModel):
    """Which follow-up a diagnosis result creates. Configuration, never code."""

    class Action(models.TextChoices):
        REFERRAL = "referral", "สร้างรายการส่งต่อและ Linkage"
        APPOINTMENT = "appointment", "นัดตามประเภทนัด"
        RETEST_IF_IN_WINDOW = "retest_if_in_window", "นัดตรวจซ้ำวันสิ้นสุด Window ถ้ายังอยู่ใน Window"

    test_type = models.ForeignKey("lab.TestType", on_delete=models.PROTECT, related_name="follow_ups")
    result = models.CharField("ผลสรุป", max_length=50)
    action = models.CharField("งานที่สร้าง", max_length=30, choices=Action.choices)
    appointment_type = models.ForeignKey(
        AppointmentType, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "result_follow_up"


class ReferralFacility(SiteScopedModel):
    """A destination hospital or clinic in the site's local network."""

    name = models.CharField("ชื่อสถานพยาบาล", max_length=200)
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "referral_facility"
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class LinkageSetting(AuditedModel):
    """System-wide linkage settings. One row, pk=1, so every site is measured the same."""

    alert_days = models.PositiveIntegerField("เตือนเมื่อยังไม่เริ่มยาเกิน (วัน)", default=7)

    class Meta:
        db_table = "linkage_setting"


class Referral(SiteScopedModel):
    """Referral and linkage (R4b, D82).

    External: to a facility outside the clinic, tracked to treatment started.
    Internal: to another service module at the same site; it closes by itself when
    that module starts a service for the client. A referral has a facility or a
    target module, never both.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "รอส่งต่อ"
        SENT = "sent", "ส่งแล้ว"
        ARRIVED = "arrived", "ถึงปลายทาง"
        TREATMENT_STARTED = "treatment_started", "เริ่มรักษา/รับบริการแล้ว"
        LOST = "lost", "หายจากการติดตาม"
        REFUSED = "refused", "ปฏิเสธ"

    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="referrals")
    # The encounter the referral came from. Empty for referrals made from the profile.
    visit = models.ForeignKey(
        "visits.Visit", null=True, blank=True, on_delete=models.PROTECT, related_name="referrals"
    )
    source_service_record = models.ForeignKey(
        "visits.ServiceRecord",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="referrals_out",
        verbose_name="บริการต้นทาง",
    )
    target_module = models.ForeignKey(
        "core.ServiceModule",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="บริการปลายทางภายใน",
    )
    diagnosis = models.ForeignKey(
        "lab.Diagnosis", null=True, blank=True, on_delete=models.PROTECT, related_name="referrals"
    )
    reason = models.CharField("เหตุผล", max_length=200)
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    facility = models.ForeignKey(
        ReferralFacility,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="referrals",
        verbose_name="สถานพยาบาลปลายทาง",
    )
    treatment_started_on = models.DateField("วันเริ่มรักษา/รับบริการ", null=True, blank=True)
    destination_response = models.TextField("ผลตอบกลับจากปลายทาง", blank=True)

    class Meta:
        db_table = "referral"
        constraints = [
            models.CheckConstraint(
                condition=Q(facility__isnull=True) | Q(target_module__isnull=True),
                name="referral_external_or_internal",
            )
        ]

    @property
    def is_internal(self):
        return self.target_module_id is not None


class ReferralEvent(SiteScopedModel):
    """Status history of a referral. Append-only, enforced by a database trigger."""

    referral = models.ForeignKey(Referral, on_delete=models.PROTECT, related_name="events")
    from_status = models.CharField("จากสถานะ", max_length=20, choices=Referral.Status.choices)
    to_status = models.CharField("เป็นสถานะ", max_length=20, choices=Referral.Status.choices)
    event_date = models.DateField("วันที่")
    note = models.TextField("หมายเหตุ", blank=True)

    class Meta:
        db_table = "referral_event"
        ordering = ["pk"]


class Appointment(SiteScopedModel):
    """An appointment for one service (R4c, D83). Reminders by LINE/SMS come later.

    Only scheduled appointments change. Rescheduling closes this one and points to
    the new one, so the history of each date stays.
    """

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "นัดแล้ว"
        ATTENDED = "attended", "มาตามนัด"
        MISSED = "missed", "ขาดนัด"
        RESCHEDULED = "rescheduled", "เลื่อนนัด"
        CANCELLED = "cancelled", "ยกเลิก"

    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="appointments")
    visit = models.ForeignKey(
        "visits.Visit", null=True, blank=True, on_delete=models.PROTECT, related_name="appointments"
    )
    appointment_type = models.ForeignKey(AppointmentType, on_delete=models.PROTECT, related_name="+")
    # The service the appointment is for, and the care episode for continuous ones.
    module = models.ForeignKey(
        "core.ServiceModule",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="บริการ",
    )
    episode = models.ForeignKey(
        "visits.ServiceEpisode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    due_date = models.DateField("วันนัด")
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.SCHEDULED
    )
    created_automatically = models.BooleanField("ระบบสร้างให้", default=False)
    note = models.TextField("หมายเหตุ", blank=True)
    closed_on = models.DateField("วันที่ปิดนัด", null=True, blank=True)
    close_reason = models.TextField("เหตุผล", blank=True)
    rescheduled_to = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="rescheduled_from",
    )

    class Meta:
        db_table = "appointment"
        indexes = [models.Index(fields=["site", "status", "due_date"])]


class AppointmentContact(SiteScopedModel):
    """One follow-up attempt for an appointment, such as a reminder call."""

    appointment = models.ForeignKey(
        Appointment, on_delete=models.PROTECT, related_name="contacts"
    )
    contacted_on = models.DateField("วันที่ติดต่อ")
    # A ChoiceOption code (group contact_channel).
    channel = models.CharField("ช่องทาง", max_length=50)
    reached = models.BooleanField("ติดต่อได้")
    note = models.TextField("หมายเหตุ (ห้ามใส่ชื่อหรือเลขบัตร)", blank=True)

    class Meta:
        db_table = "appointment_contact"
        ordering = ["contacted_on", "pk"]


class Treatment(SiteScopedModel):
    """Treatment given at the clinic. The prescriber is the user who recorded it."""

    visit = models.ForeignKey("visits.Visit", on_delete=models.PROTECT, related_name="treatments")
    diagnosis = models.ForeignKey(
        "lab.Diagnosis", null=True, blank=True, on_delete=models.PROTECT, related_name="treatments"
    )
    drug = models.CharField("ยา", max_length=200)
    dose = models.CharField("ขนาดและวิธีใช้", max_length=200)
    note = models.TextField("หมายเหตุ", blank=True)

    class Meta:
        db_table = "treatment"
