from dataclasses import dataclass
from typing import Any

from rules.logic import RuleError
from rules.models import RuleVersion


class NoActiveRule(RuleError):
    """No approved version exists, so no result can be produced."""


@dataclass(frozen=True)
class RuleResult:
    value: Any
    rule_code: str
    version: int
    rule_version_id: int


def evaluate_rule(code, facts):
    """Run the live version of a rule. Store rule_version_id with any saved result."""
    try:
        version = RuleVersion.objects.select_related("rule").get(
            rule__code=code,
            rule__deleted_at__isnull=True,
            status=RuleVersion.Status.ACTIVE,
        )
    except RuleVersion.DoesNotExist:
        raise NoActiveRule(f"No active version for rule: {code}") from None
    return RuleResult(
        value=version.run(facts),
        rule_code=code,
        version=version.version,
        rule_version_id=version.pk,
    )
