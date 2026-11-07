"""Strict evaluator for a subset of the JsonLogic format.

Rules are written in standard JsonLogic syntax, but evaluation differs on purpose:
standard JsonLogic treats a missing variable as null and coerces types, so a rule
could fall through to a clinical result on incomplete data. Here a missing input
or a type mismatch raises an error, and no result is produced.

Variables are read lazily. A branch that is not taken does not need its inputs,
so a test that was never run only matters if the rule actually reaches it.
"""
import operator


class RuleError(Exception):
    """Base class for all rule failures."""


class InvalidRule(RuleError):
    """The rule definition is malformed."""


class RuleInputMissing(RuleError):
    """The rule reached a variable that was not supplied."""

    def __init__(self, name):
        super().__init__(f"Missing rule input: {name}")
        self.name = name


class RuleEvaluationError(RuleError):
    """A value had the wrong type for the operation."""


ORDERED = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul}


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number(value):
    if not _is_number(value):
        raise RuleEvaluationError(f"Expected a number, got {value!r}")
    return value


def _boolean(value):
    if not isinstance(value, bool):
        raise RuleEvaluationError(f"Expected true or false, got {value!r}")
    return value


def _equal(left, right):
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


def _arguments(node):
    (operation, args), = node.items()
    return operation, args if isinstance(args, list) else [args]


def evaluate(node, facts):
    if isinstance(node, list):
        return [evaluate(item, facts) for item in node]
    if not isinstance(node, dict):
        return node

    operation, args = _arguments(node)

    if operation == "var":
        if args[0] not in facts:
            raise RuleInputMissing(args[0])
        return facts[args[0]]
    if operation == "if":
        for index in range(0, len(args) - 1, 2):
            if _boolean(evaluate(args[index], facts)):
                return evaluate(args[index + 1], facts)
        return evaluate(args[-1], facts)
    if operation == "and":
        return all(_boolean(evaluate(arg, facts)) for arg in args)
    if operation == "or":
        return any(_boolean(evaluate(arg, facts)) for arg in args)
    if operation == "!":
        return not _boolean(evaluate(args[0], facts))

    values = [evaluate(arg, facts) for arg in args]
    if operation == "==":
        return _equal(*values)
    if operation == "!=":
        return not _equal(*values)
    if operation == "in":
        if not isinstance(values[1], list):
            raise RuleEvaluationError("The second argument of 'in' must be a list")
        return any(_equal(values[0], item) for item in values[1])
    if operation in ORDERED:
        return ORDERED[operation](_number(values[0]), _number(values[1]))
    if operation in ARITHMETIC:
        total = _number(values[0])
        for value in values[1:]:
            total = ARITHMETIC[operation](total, _number(value))
        return total
    raise InvalidRule(f"Unknown operator: {operation}")


def _check_arity(operation, args):
    if operation == "if":
        valid = len(args) >= 3 and len(args) % 2 == 1
    elif operation in {"and", "or", "+", "*"}:
        valid = len(args) >= 2
    elif operation in {"==", "!=", "in", "-"} or operation in ORDERED:
        valid = len(args) == 2
    elif operation in {"!", "var"}:
        valid = len(args) == 1
    else:
        raise InvalidRule(f"Unknown operator: {operation}")
    if not valid:
        raise InvalidRule(f"Wrong number of arguments for '{operation}'")


def validate_logic(node):
    """Reject malformed rules. Every 'if' must end with an explicit else branch."""
    if isinstance(node, list):
        for item in node:
            validate_logic(item)
        return
    if not isinstance(node, dict):
        return
    if len(node) != 1:
        raise InvalidRule("Each operation must have exactly one operator")

    operation, args = _arguments(node)
    _check_arity(operation, args)
    if operation == "var":
        if not isinstance(args[0], str) or not args[0]:
            raise InvalidRule("'var' needs a non-empty variable name")
        return
    for arg in args:
        validate_logic(arg)
