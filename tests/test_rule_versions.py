"""All rules here are fictional and are not real testing guidelines."""
import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError, connection, transaction

from core.context import actor_context
from core.models import AuditLog, User
from rules.logic import InvalidRule, RuleInputMissing
from rules.models import (
    Rule,
    RuleApprovalError,
    RuleResultNotAllowed,
    RuleVersion,
    RuleVersionLocked,
)
from rules.services import NoActiveRule, evaluate_rule

CODE = "fictional_interpretation"
RESULTS = ["positive", "negative"]
LOGIC = {"if": [{"==": [{"var": "t"}, "reactive"]}, "positive", "negative"]}
CASES = [
    {"facts": {"t": "reactive"}, "expected": "positive"},
    {"facts": {"t": "nonreactive"}, "expected": "negative"},
]


@pytest.fixture
def author(member, site_a):
    return member("fictional_author", site_a, "SU")


@pytest.fixture
def approver(db):
    return User.objects.create_user(
        "fictional_approver",
        password="fictional-pass-5",
        license_number="FICTION-001",
        is_rule_approver=True,
    )


@pytest.fixture
def rule(db):
    return Rule.objects.create(
        code=CODE, name="กฎสมมติ", category=Rule.Category.INTERPRETATION
    )


def draft(rule, author, logic=LOGIC, results=RESULTS, cases=CASES):
    with actor_context(author.pk):
        return rule.new_draft(logic=logic, allowed_results=results, test_cases=cases)


def approve(version, approver):
    with actor_context(approver.pk):
        version.approve()


@pytest.fixture
def live(rule, author, approver):
    version = draft(rule, author)
    approve(version, approver)
    return version


def test_no_result_without_an_approved_version(rule, author):
    draft(rule, author)
    with pytest.raises(NoActiveRule):
        evaluate_rule(CODE, {"t": "reactive"})


def test_result_records_which_version_produced_it(live):
    result = evaluate_rule(CODE, {"t": "reactive"})
    assert result.value == "positive"
    assert result.version == 1
    assert result.rule_version_id == live.pk


def test_missing_input_gives_no_result(live):
    with pytest.raises(RuleInputMissing):
        evaluate_rule(CODE, {})


def test_new_version_retires_the_old_one(rule, live, author, approver):
    new_logic = {"if": [{"==": [{"var": "t"}, "reactive"]}, "negative", "positive"]}
    new_cases = [
        {"facts": {"t": "reactive"}, "expected": "negative"},
        {"facts": {"t": "nonreactive"}, "expected": "positive"},
    ]
    second = draft(rule, author, logic=new_logic, cases=new_cases)
    assert second.version == 2
    assert evaluate_rule(CODE, {"t": "reactive"}).version == 1

    approve(second, approver)

    live.refresh_from_db()
    assert live.status == RuleVersion.Status.RETIRED
    assert evaluate_rule(CODE, {"t": "reactive"}).version == 2


def test_only_permitted_role_can_draft(rule, member, site_a):
    with pytest.raises(PermissionDenied):
        draft(rule, member("fictional_counselor", site_a, "CNS"))


def test_superuser_flag_cannot_draft(rule):
    admin = User.objects.create_superuser("fictional_root", password="fictional-pass-7")
    with pytest.raises(PermissionDenied):
        draft(rule, admin)


def test_approval_right_is_granted_per_person(rule, author):
    licensed = User.objects.create_user(
        "fictional_licensed", password="fictional-pass-8", license_number="FICTION-003"
    )
    version = draft(rule, author)
    with pytest.raises(RuleApprovalError):
        approve(version, licensed)


def test_author_cannot_approve_own_version(rule, author):
    author.license_number = "FICTION-002"
    author.is_rule_approver = True
    author.save()
    version = draft(rule, author)
    with pytest.raises(RuleApprovalError):
        approve(version, author)


def test_last_editor_cannot_approve(rule, author, approver):
    version = draft(rule, author)
    version.logic = {"if": [{"==": [{"var": "t"}, "reactive"]}, "positive", "negative"]}
    with actor_context(approver.pk):
        version.save()
    with pytest.raises(RuleApprovalError):
        approve(version, approver)


def test_approver_needs_license_number(rule, author):
    unlicensed = User.objects.create_user(
        "fictional_other", password="fictional-pass-6", is_rule_approver=True
    )
    version = draft(rule, author)
    with pytest.raises(RuleApprovalError):
        approve(version, unlicensed)


def test_approval_needs_a_signed_in_actor(rule, author):
    version = draft(rule, author)
    with pytest.raises(RuleApprovalError):
        version.approve()


def test_failing_test_case_blocks_approval(rule, author, approver):
    wrong = [
        {"facts": {"t": "reactive"}, "expected": "negative"},
        {"facts": {"t": "nonreactive"}, "expected": "positive"},
    ]
    version = draft(rule, author, cases=wrong)
    with pytest.raises(RuleApprovalError):
        approve(version, approver)
    version.refresh_from_db()
    assert version.status == RuleVersion.Status.DRAFT


def test_test_case_with_missing_input_blocks_approval(rule, author, approver):
    cases = [{"facts": {}, "expected": "positive"}, CASES[1]]
    version = draft(rule, author, cases=cases)
    with pytest.raises(RuleApprovalError):
        approve(version, approver)


def test_approval_needs_test_cases(rule, author, approver):
    version = draft(rule, author, cases=[])
    with pytest.raises(RuleApprovalError):
        approve(version, approver)


def test_every_allowed_result_needs_a_test_case(rule, author, approver):
    version = draft(rule, author, cases=CASES[:1])
    with pytest.raises(RuleApprovalError):
        approve(version, approver)


def test_approval_checks_stored_logic_not_unsaved_edits(rule, author, approver):
    version = draft(rule, author)
    version.logic = {"if": [True, "positive", "negative"]}
    approve(version, approver)
    assert version.logic == LOGIC
    assert evaluate_rule(CODE, {"t": "nonreactive"}).value == "negative"


def test_result_outside_allowed_list_is_rejected(rule, author, approver):
    logic = {"if": [{"==": [{"var": "t"}, "reactive"]}, "positive", "unexpected"]}
    version = draft(rule, author, logic=logic, cases=CASES)
    with pytest.raises(RuleApprovalError):
        approve(version, approver)
    assert version.failed_test_cases()
    with pytest.raises(RuleResultNotAllowed):
        version.run({"t": "nonreactive"})


def test_interpretation_rule_must_declare_results(rule, author):
    with pytest.raises(InvalidRule):
        draft(rule, author, results=[])


def test_malformed_logic_cannot_be_drafted(rule, author):
    with pytest.raises(InvalidRule):
        draft(rule, author, logic={"unknown_op": [1]})


def test_malformed_test_case_cannot_be_drafted(rule, author):
    with pytest.raises(InvalidRule):
        draft(rule, author, cases=[{"facts": {}}])


def test_draft_can_be_edited(rule, author):
    version = draft(rule, author)
    version.test_cases = CASES[:1]
    version.save()
    version.refresh_from_db()
    assert version.test_cases == CASES[:1]


def test_active_version_logic_cannot_be_changed(live):
    version = RuleVersion.objects.get(pk=live.pk)
    version.logic = {"if": [True, "positive", "negative"]}
    with pytest.raises(RuleVersionLocked):
        version.save()


def test_draft_cannot_go_live_by_setting_status(rule, author):
    version = draft(rule, author)
    version.status = RuleVersion.Status.ACTIVE
    with pytest.raises(RuleVersionLocked):
        version.save()


def test_retired_version_cannot_return_to_active(rule, live, author, approver):
    approve(draft(rule, author), approver)
    old = RuleVersion.objects.get(pk=live.pk)
    old.status = RuleVersion.Status.ACTIVE
    with pytest.raises(RuleVersionLocked):
        old.save()


def test_approved_version_cannot_be_deleted(live):
    with pytest.raises(RuleVersionLocked):
        live.delete()


def test_rule_with_active_version_cannot_be_deleted(rule, live):
    with pytest.raises(RuleVersionLocked):
        rule.delete()


def test_deleted_draft_keeps_its_version_number(rule, author):
    draft(rule, author).delete()
    assert draft(rule, author).version == 2


def test_approval_is_audited_with_approver(live, approver):
    entry = AuditLog.objects.filter(
        model_label="rules.RuleVersion", object_pk=str(live.pk), action="update"
    ).last()
    assert entry.user == approver
    assert entry.changes["status"]["after"] == "active"


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE rule_version SET logic = '{\"var\": \"x\"}'",
        "UPDATE rule_version SET test_cases = '[]'",
        "DELETE FROM rule_version",
    ],
)
def test_database_rejects_tampering_with_live_version(live, sql):
    with pytest.raises(DatabaseError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql)
    assert RuleVersion.objects.get(pk=live.pk).logic == LOGIC


def test_database_rejects_going_live_without_approval(rule, author):
    version = draft(rule, author)
    with pytest.raises(IntegrityError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE rule_version SET status = 'active' WHERE id = %s", [version.pk]
            )


def test_database_rejects_self_approval(rule, author):
    version = draft(rule, author)
    with pytest.raises(IntegrityError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE rule_version SET status = 'active', approved_at = now(), "
                "approved_by_id = created_by_id WHERE id = %s",
                [version.pk],
            )


def test_database_allows_only_one_active_version(rule, live, author, approver):
    second = draft(rule, author)
    with pytest.raises(IntegrityError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE rule_version SET status = 'active', approved_at = now(), "
                "approved_by_id = %s WHERE id = %s",
                [approver.pk, second.pk],
            )
