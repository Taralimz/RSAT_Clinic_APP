from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.db.models import F, Max, Q
from django.utils import timezone

from core.base import AuditedModel
from core.context import get_actor_id
from core.models import User
from core.permissions import Perm, has_permission_at_any_site
from rules.logic import InvalidRule, RuleError, evaluate, validate_logic


class RuleApprovalError(RuleError):
    """A version does not meet the conditions for going live."""


class RuleVersionLocked(RuleError):
    """An approved version cannot be changed. Create a new version."""


class RuleResultNotAllowed(RuleError):
    """The rule produced a value outside its declared results."""


class Rule(AuditedModel):
    """Stable identity of a rule. Its logic lives in RuleVersion."""

    class Category(models.TextChoices):
        INTERPRETATION = "interpretation", "แปลผล"
        VALIDATION = "validation", "ตรวจความถูกต้อง"
        CONSISTENCY = "consistency", "ความสอดคล้อง"
        DERIVATION = "derivation", "คำนวณ"
        ACTION = "action", "การดำเนินการ"
        SAFETY = "safety", "แจ้งเตือนความปลอดภัย"
        COMPLETENESS = "completeness", "ความครบถ้วน"

    class Level(models.TextChoices):
        NONE = "", "ไม่ระบุ"
        WARN = "warn", "เตือน"
        BLOCK = "block", "ห้าม"

    code = models.CharField("รหัสกฎ", max_length=100, unique=True)
    name = models.CharField("ชื่อกฎ", max_length=200)
    category = models.CharField("ประเภท", max_length=20, choices=Category.choices)
    level = models.CharField(
        "ระดับ", max_length=10, choices=Level.choices, default=Level.NONE, blank=True
    )

    class Meta:
        db_table = "rule"

    def __str__(self):
        return self.code

    def delete(self, using=None, keep_parents=False):
        if self.versions.filter(status=RuleVersion.Status.ACTIVE).exists():
            raise RuleVersionLocked("Retire the active version before deleting a rule")
        return super().delete(using=using, keep_parents=keep_parents)

    def new_draft(self, *, logic, allowed_results=(), test_cases=()):
        if not has_permission_at_any_site(Perm.RULE_DRAFT):
            raise PermissionDenied("Missing permission: rule.draft")
        with transaction.atomic():
            Rule.objects.select_for_update().get(pk=self.pk)
            latest = RuleVersion.all_objects.filter(rule=self).aggregate(Max("version"))
            return RuleVersion.objects.create(
                rule=self,
                version=(latest["version__max"] or 0) + 1,
                logic=logic,
                allowed_results=list(allowed_results),
                test_cases=list(test_cases),
            )


class RuleVersion(AuditedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "ร่าง"
        ACTIVE = "active", "ใช้งาน"
        RETIRED = "retired", "เลิกใช้"

    LOCKED_FIELDS = (
        "rule_id",
        "version",
        "logic",
        "allowed_results",
        "test_cases",
        "approved_by_id",
        "approved_at",
    )
    ALLOWED_TRANSITIONS = {
        (Status.DRAFT, Status.DRAFT),
        (Status.ACTIVE, Status.ACTIVE),
        (Status.ACTIVE, Status.RETIRED),
        (Status.RETIRED, Status.RETIRED),
    }

    rule = models.ForeignKey(Rule, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField("เวอร์ชัน")
    status = models.CharField(
        "สถานะ", max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    logic = models.JSONField("เงื่อนไข")
    allowed_results = models.JSONField("ผลที่อนุญาต", default=list, blank=True)
    test_cases = models.JSONField("ชุดทดสอบ", default=list, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    _approving = False

    class Meta:
        db_table = "rule_version"
        constraints = [
            models.UniqueConstraint(
                fields=["rule", "version"], name="unique_rule_version_number"
            ),
            models.UniqueConstraint(
                fields=["rule"],
                condition=Q(status="active"),
                name="one_active_version_per_rule",
            ),
            models.CheckConstraint(
                condition=Q(status="draft")
                | (
                    Q(approved_by__isnull=False)
                    & Q(approved_at__isnull=False)
                    & ~Q(approved_by=F("created_by"))
                ),
                name="live_version_approved_by_another_user",
            ),
        ]

    def __str__(self):
        return f"{self.rule_id} v{self.version}"

    def _validate_definition(self):
        validate_logic(self.logic)
        if not isinstance(self.allowed_results, list):
            raise InvalidRule("allowed_results must be a list")
        if self.rule.category == Rule.Category.INTERPRETATION and not self.allowed_results:
            raise InvalidRule("Interpretation rules must declare their allowed results")
        if not isinstance(self.test_cases, list):
            raise InvalidRule("test_cases must be a list")
        for case in self.test_cases:
            if not isinstance(case, dict) or not {"facts", "expected"} <= case.keys():
                raise InvalidRule("Each test case needs 'facts' and 'expected'")
            if not isinstance(case["facts"], dict):
                raise InvalidRule("Test case 'facts' must be an object")

    def _check_change_is_allowed(self):
        before = self._audit_snapshot or {}
        previous = before.get("status", self.Status.DRAFT)
        if previous != self.Status.DRAFT:
            for name in self.LOCKED_FIELDS:
                if name in before and before[name] != getattr(self, name):
                    raise RuleVersionLocked(f"Cannot change {name} after approval")
        approving = self._approving and self.status == self.Status.ACTIVE
        if (previous, self.status) not in self.ALLOWED_TRANSITIONS and not approving:
            raise RuleVersionLocked(f"Cannot move from {previous} to {self.status}")

    def save(self, **kwargs):
        self._check_change_is_allowed()
        if self.status == self.Status.DRAFT:
            self._validate_definition()
        super().save(**kwargs)

    def delete(self, using=None, keep_parents=False):
        if self.status != self.Status.DRAFT:
            raise RuleVersionLocked("Only drafts can be deleted")
        return super().delete(using=using, keep_parents=keep_parents)

    def run(self, facts):
        value = evaluate(self.logic, facts)
        if self.allowed_results and value not in self.allowed_results:
            raise RuleResultNotAllowed(f"Result not allowed: {value!r}")
        return value

    def failed_test_cases(self):
        failures = []
        for case in self.test_cases:
            try:
                actual = self.run(case["facts"])
            except RuleError as error:
                failures.append({"case": case, "error": str(error)})
                continue
            if actual != case["expected"]:
                failures.append({"case": case, "actual": actual})
        return failures

    def _check_ready_for_approval(self, approver_id):
        if self.status != self.Status.DRAFT:
            raise RuleApprovalError("Only drafts can be approved")
        if approver_id is None or self.created_by_id is None:
            raise RuleApprovalError("Approval needs a known author and approver")
        if approver_id in (self.created_by_id, self.updated_by_id):
            raise RuleApprovalError("The approver must not have written this version")
        approver = User.objects.get(pk=approver_id)
        if not approver.is_rule_approver:
            raise RuleApprovalError("This user has not been granted rule approval")
        if not approver.license_number:
            raise RuleApprovalError("The approver needs a professional license number")
        if not self.test_cases:
            raise RuleApprovalError("Approval needs at least one test case")
        expected = [case["expected"] for case in self.test_cases]
        uncovered = [r for r in self.allowed_results if r not in expected]
        if uncovered:
            raise RuleApprovalError(f"No test case covers: {uncovered}")
        failures = self.failed_test_cases()
        if failures:
            raise RuleApprovalError(f"Test cases failed: {failures}")

    def approve(self):
        """Put this version live and retire the previous one.

        Works from the stored row, so unsaved edits on this instance are ignored.
        The approver is the signed-in actor and cannot be passed in.
        """
        approver_id = get_actor_id()
        with transaction.atomic():
            Rule.objects.select_for_update().get(pk=self.rule_id)
            current = RuleVersion.objects.select_for_update().get(pk=self.pk)
            current._check_ready_for_approval(approver_id)
            live = RuleVersion.objects.filter(
                rule_id=self.rule_id, status=self.Status.ACTIVE
            )
            for version in live:
                version.status = self.Status.RETIRED
                version.save()
            current.status = self.Status.ACTIVE
            current.approved_by_id = approver_id
            current.approved_at = timezone.now()
            current._approving = True
            current.save()
        self.refresh_from_db()
