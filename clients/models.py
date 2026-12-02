"""Client tables. `site` is the client's home site.

The all_sites managers skip site filtering. They exist for duplicate checks and may
only be used in clients/services.py, which a test enforces.
"""
import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q, Value
from django.db.models.functions import MD5, Cast, Concat, Random, Substr, Upper

from core.base import AuditedManager, SiteScopedManager, SiteScopedModel
from core.context import current_site_ids
from core.fields import EncryptedTextField


class ClientManager(AuditedManager):
    """A client is visible at the home site and at sites linked after confirmation."""

    def get_queryset(self):
        site_ids = current_site_ids()
        linked = ClientSite.objects.filter(site_id__in=site_ids).values("client_id")
        return super().get_queryset().filter(Q(site_id__in=site_ids) | Q(pk__in=linked))


def new_report_ref():
    """A meaningless code for reports and exports in place of the UIC (D36, D85)."""
    return "P" + secrets.token_hex(5).upper()


class Client(SiteScopedModel):
    uic = models.CharField("UIC", max_length=20, unique=True)
    # The database default covers rows written by code that predates this column.
    report_ref = models.CharField(
        "รหัสอ้างอิงในรายงาน",
        max_length=20,
        unique=True,
        default=new_report_ref,
        db_default=Concat(
            Value("P"), Upper(Substr(MD5(Cast(Random(), output_field=models.TextField())), 1, 10))
        ),
    )
    nickname = models.CharField("ชื่อเล่น", max_length=100, blank=True)
    birth_year = models.PositiveIntegerField("ปีเกิด (ค.ศ.)", null=True, blank=True)
    sex_at_birth = models.CharField("เพศกำเนิด", max_length=50, blank=True)
    gender_identity = models.CharField("อัตลักษณ์ทางเพศ", max_length=50, blank=True)
    nationality = models.CharField("สัญชาติ", max_length=50, blank=True)
    # A ChoiceOption code (group insurance_right). One value for the person, edited
    # through clients.services.set_insurance_right from any site linked to them (D81).
    insurance_right = models.CharField(
        "สิทธิการรักษา", max_length=50, blank=True, default="", db_default=""
    )
    merged_into = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    audit_sensitive_fields = frozenset({"nickname"})

    objects = ClientManager()
    all_objects = ClientManager(include_deleted=True)
    all_sites = AuditedManager()
    all_sites_with_deleted = AuditedManager(include_deleted=True)

    class Meta:
        db_table = "client"
        default_manager_name = "objects"

    def __str__(self):
        return self.uic


class ClientPII(SiteScopedModel):
    """Read through clients.services.reveal_pii, which writes the audit entry."""

    ENCRYPTED_FIELDS = (
        "first_name",
        "last_name",
        "national_id",
        "phone",
        "line_id",
        "address",
        "birth_date",
    )
    HASH_FIELDS = ("national_id_hash", "name_birth_hash", "phone_birth_hash")

    client = models.OneToOneField(Client, on_delete=models.PROTECT, related_name="pii")
    first_name = EncryptedTextField(null=True, blank=True)
    last_name = EncryptedTextField(null=True, blank=True)
    national_id = EncryptedTextField(null=True, blank=True)
    phone = EncryptedTextField(null=True, blank=True)
    line_id = EncryptedTextField(null=True, blank=True)
    address = EncryptedTextField(null=True, blank=True)
    birth_date = EncryptedTextField(null=True, blank=True)
    national_id_hash = models.CharField(max_length=64, blank=True, db_index=True)
    name_birth_hash = models.CharField(max_length=64, blank=True, db_index=True)
    phone_birth_hash = models.CharField(max_length=64, blank=True, db_index=True)

    audit_sensitive_fields = frozenset(ENCRYPTED_FIELDS + HASH_FIELDS)

    objects = SiteScopedManager()
    all_objects = SiteScopedManager(include_deleted=True)
    all_sites = AuditedManager()

    class Meta:
        db_table = "client_pii"
        default_manager_name = "objects"


class ClientIdentifier(SiteScopedModel):
    """A secondary identifier, such as an HN, issued by one site (decision A2, D80).

    The value identifies a person, so it is encrypted like client_pii and read only
    through reveal_pii. The keyed hash lets staff search by it and blocks reuse of
    the same value for another client at the same site.
    """

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="identifiers")
    # A ChoiceOption code (group client_identifier), such as "hn".
    kind = models.CharField("ประเภท", max_length=50)
    value = EncryptedTextField()
    value_hash = models.CharField(max_length=64, db_index=True)

    audit_sensitive_fields = frozenset({"value", "value_hash"})

    class Meta:
        db_table = "client_identifier"
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "site", "value_hash"],
                condition=Q(deleted_at__isnull=True),
                name="unique_identifier_value_per_site",
            ),
            models.UniqueConstraint(
                fields=["client", "kind", "site"],
                condition=Q(deleted_at__isnull=True),
                name="one_identifier_per_client_kind_site",
            ),
        ]


class ClientAssignment(SiteScopedModel):
    """Gives a Linkage worker access to one client at one site."""

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="assignments")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="client_assignments"
    )

    class Meta:
        db_table = "client_assignment"
        constraints = [
            models.UniqueConstraint(
                fields=["client", "user", "site"],
                condition=Q(deleted_at__isnull=True),
                name="unique_active_client_assignment",
            )
        ]


class ClientSite(SiteScopedModel):
    """Links a client to another site after staff confirm it is the same person."""

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="site_links")

    class Meta:
        db_table = "client_site"
        constraints = [
            models.UniqueConstraint(
                fields=["client", "site"],
                condition=Q(deleted_at__isnull=True),
                name="unique_active_client_site",
            )
        ]
