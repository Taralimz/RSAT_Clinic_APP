"""The rule below is fictional and is not a real testing guideline."""
import pytest

from rules.logic import (
    InvalidRule,
    RuleEvaluationError,
    RuleInputMissing,
    evaluate,
    validate_logic,
)

FICTIONAL_RULE = {
    "if": [
        {"==": [{"var": "test_1"}, "nonreactive"]},
        "negative",
        {
            "and": [
                {"==": [{"var": "test_2"}, "reactive"]},
                {"==": [{"var": "test_3"}, "reactive"]},
            ]
        },
        "positive",
        "inconclusive",
    ]
}


@pytest.mark.parametrize(
    "facts, expected",
    [
        ({"test_1": "nonreactive"}, "negative"),
        ({"test_1": "reactive", "test_2": "reactive", "test_3": "reactive"}, "positive"),
        ({"test_1": "reactive", "test_2": "reactive", "test_3": "nonreactive"}, "inconclusive"),
        ({"test_1": "reactive", "test_2": "nonreactive"}, "inconclusive"),
    ],
)
def test_mixed_results(facts, expected):
    assert evaluate(FICTIONAL_RULE, facts) == expected


@pytest.mark.parametrize(
    "facts, missing",
    [
        ({}, "test_1"),
        ({"test_1": "reactive"}, "test_2"),
        ({"test_1": "reactive", "test_2": "reactive"}, "test_3"),
    ],
)
def test_missing_input_gives_no_result_instead_of_falling_through(facts, missing):
    with pytest.raises(RuleInputMissing) as error:
        evaluate(FICTIONAL_RULE, facts)
    assert error.value.name == missing


def test_untaken_branch_does_not_need_its_inputs():
    assert evaluate(FICTIONAL_RULE, {"test_1": "nonreactive"}) == "negative"


def test_explicit_null_is_a_value_not_a_missing_input():
    assert evaluate({"==": [{"var": "x"}, None]}, {"x": None}) is True


@pytest.mark.parametrize(
    "logic, facts",
    [
        ({">": [{"var": "x"}, 5]}, {"x": None}),
        ({">": [{"var": "x"}, 5]}, {"x": "9"}),
        ({">": [{"var": "x"}, 5]}, {"x": True}),
        ({"+": [{"var": "x"}, 1]}, {"x": "1"}),
        ({"and": [{"var": "x"}, True]}, {"x": 1}),
        ({"if": [{"var": "x"}, 1, 2]}, {"x": "yes"}),
        ({"!": [{"var": "x"}]}, {"x": 0}),
        ({"in": ["a", {"var": "x"}]}, {"x": "abc"}),
    ],
)
def test_type_mismatch_raises_instead_of_coercing(logic, facts):
    with pytest.raises(RuleEvaluationError):
        evaluate(logic, facts)


def test_true_and_one_are_not_equal():
    assert evaluate({"==": [1, True]}, {}) is False
    assert evaluate({"in": [1, [True]]}, {}) is False


def test_arithmetic_for_score_calculation():
    logic = {"+": [{"var": "q1"}, {"var": "q2"}, {"var": "q3"}]}
    assert evaluate(logic, {"q1": 1, "q2": 2, "q3": 3}) == 6


@pytest.mark.parametrize(
    "logic",
    [
        {"unknown_op": [1, 2]},
        {"==": [1]},
        {"if": [True, "no-else"]},
        {"var": ""},
        {"var": 1},
        {"==": [1, 1], "!=": [1, 2]},
        {"if": [{"nested_unknown": [1]}, 1, 2]},
    ],
)
def test_malformed_rule_is_rejected(logic):
    with pytest.raises(InvalidRule):
        validate_logic(logic)


def test_valid_rule_passes_validation():
    validate_logic(FICTIONAL_RULE)
