from django.contrib.auth.models import AbstractUser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.base import AuditedModel, AuditMixin, SiteScopedModel


class User(AuditMixin, AbstractUser):
    license_number = models.CharField("เลขใบอนุญาตประกอบวิชาชีพ", max_length=50, blank=True)
    is_rule_approver = models.BooleanField("อนุมัติกฎทางคลินิกได้", default=False)
    must_change_password = models.BooleanField("ต้องเปลี่ยนรหัสผ่าน", default=False)
    failed_login_count = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    audit_sensitive_fields = frozenset({"password"})
    audit_ignored_fields = frozenset({"last_login", "failed_login_count", "locked_until"})

    class Meta:
        db_table = "app_user"

    @property
    def is_locked(self):
        return self.locked_until is not None and self.locked_until > timezone.now()

    def delete(self, using=None, keep_parents=False):
        raise NotImplementedError("Users are deactivated with is_active, never deleted")


class Site(AuditedModel):
    class Status(models.TextChoices):
        PREPARING = "preparing", "เตรียม"
        ACTIVE = "active", "เปิดใช้"
        SUSPENDED = "suspended", "ระงับ"
        CLOSED = "closed", "ปิด"

    ACCESSIBLE_STATUSES = (Status.PREPARING, Status.ACTIVE)

    code = models.CharField("รหัสสาขา", max_length=20, unique=True)
    name = models.CharField("ชื่อสาขา", max_length=200)
    address = models.TextField("ที่อยู่", blank=True)
    license_number = models.CharField("เลขใบอนุญาตสถานพยาบาล", max_length=50, blank=True)
    nhso_code = models.CharField("รหัสหน่วยบริการ สปสช.", max_length=20, blank=True)
    status = models.CharField(
        "สถานะ", max_length=20, choices=Status.choices, default=Status.PREPARING
    )
    settings = models.JSONField("ค่าตั้ง", default=dict, blank=True)

    class Meta:
        db_table = "site"

    def __str__(self):
        return f"{self.code} {self.name}"

    @property
    def audit_site_id(self):
        return self.pk


class Role(AuditedModel):
    code = models.CharField("รหัสบทบาท", max_length=50, unique=True)
    name = models.CharField("ชื่อบทบาท", max_length=100)

    class Meta:
        db_table = "role"

    def __str__(self):
        return self.name


class ChoiceOption(AuditedModel):
    """Configurable dropdown values. Records store the code, never the label."""

    class Group(models.TextChoices):
        SEX_AT_BIRTH = "sex_at_birth", "เพศกำเนิด"
        GENDER_IDENTITY = "gender_identity", "อัตลักษณ์ทางเพศ"
        NATIONALITY = "nationality", "สัญชาติ"
        VISIT_SOURCE = "visit_source", "ที่มาของเคส"
        KP = "kp", "กลุ่ม KP"
        SPECIMEN_METHOD = "specimen_method", "วิธีเก็บตัวอย่าง"
        INSURANCE_RIGHT = "insurance_right", "สิทธิการรักษา"
        CLIENT_IDENTIFIER = "client_identifier", "ประเภทตัวระบุ (HN ฯลฯ)"
        CONTACT_CHANNEL = "contact_channel", "ช่องทางติดตามนัด"
        REPORT_TEST_GROUP = "report_test_group", "กลุ่มการตรวจในรายงาน"

    group = models.CharField("กลุ่ม", max_length=30, choices=Group.choices)
    code = models.CharField("รหัส", max_length=50)
    label = models.CharField("ข้อความ", max_length=100)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "choice_option"
        ordering = ["group", "sort_order", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["group", "code"], name="unique_choice_code")
        ]

    def __str__(self):
        return self.label


class UserSite(AuditedModel):
    """Grants a user a role at a site. Soft deleting it revokes access."""

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="site_roles")
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="user_roles")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="user_sites")

    class Meta:
        db_table = "user_site"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "site", "role"],
                condition=Q(deleted_at__isnull=True),
                name="unique_active_user_site_role",
            )
        ]


def accessible_site_ids(user_id):
    """Sites a user may work in. Superuser status grants nothing extra."""
    return frozenset(
        UserSite.objects.filter(
            user_id=user_id,
            site__status__in=Site.ACCESSIBLE_STATUSES,
            site__deleted_at__isnull=True,
        ).values_list("site_id", flat=True)
    )


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise NotImplementedError("audit_log is append-only")

    def delete(self):
        raise NotImplementedError("audit_log is append-only")

    delete.queryset_only = True


class AuditLog(models.Model):
    """Append-only. A database trigger also rejects UPDATE and DELETE."""

    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        User, null=True, on_delete=models.PROTECT, related_name="audit_entries"
    )
    action = models.CharField(max_length=30)
    model_label = models.CharField(max_length=100)
    object_pk = models.CharField(max_length=64)
    site = models.ForeignKey(Site, null=True, on_delete=models.PROTECT, related_name="+")
    changes = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    detail = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        db_table = "audit_log"
        indexes = [
            models.Index(fields=["model_label", "object_pk"]),
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["site", "created_at"]),
        ]

    def save(self, **kwargs):
        if not self._state.adding:
            raise NotImplementedError("audit_log is append-only")
        super().save(**kwargs)

    def delete(self, using=None, keep_parents=False):
        raise NotImplementedError("audit_log is append-only")


class ServiceModule(AuditedModel):
    """Service catalog. A row makes a module known; code in modules/ makes it work."""

    class Kind(models.TextChoices):
        EPISODIC = "episodic", "รับบริการเป็นครั้ง"
        CONTINUOUS = "continuous", "ดูแลต่อเนื่อง (มี episode)"

    class Sensitivity(models.TextChoices):
        STANDARD = "standard", "ทั่วไป"
        CLINICAL = "clinical", "ข้อมูลทางคลินิก"
        HIGH = "high", "อ่อนไหวสูง"

    code = models.CharField("รหัส", max_length=50, unique=True)
    name = models.CharField("ชื่อบริการ", max_length=200)
    kind = models.CharField("ชนิด", max_length=20, choices=Kind.choices)
    sensitivity = models.CharField(
        "ระดับความอ่อนไหว", max_length=20, choices=Sensitivity.choices, default=Sensitivity.CLINICAL
    )
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_active = models.BooleanField("ใช้งานอยู่", default=True)

    class Meta:
        db_table = "service_module"
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return self.name


class SiteServiceModule(SiteScopedModel):
    """A module this site offers. Soft delete turns it off for the site."""

    module = models.ForeignKey(ServiceModule, on_delete=models.PROTECT, related_name="site_links")

    class Meta:
        db_table = "site_service_module"
        constraints = [
            models.UniqueConstraint(
                fields=["site", "module"],
                condition=Q(deleted_at__isnull=True),
                name="unique_active_site_service_module",
            )
        ]


class DomainEvent(SiteScopedModel):
    """Outbox of events between modules. Payload holds ids only, never PII. Append-only."""

    name = models.CharField(max_length=100)
    payload = models.JSONField(default=dict, encoder=DjangoJSONEncoder)

    class Meta:
        db_table = "domain_event"
        ordering = ["pk"]
        indexes = [models.Index(fields=["name", "created_at"])]
