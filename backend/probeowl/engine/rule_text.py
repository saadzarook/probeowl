# Author: @SaadZarook
"""A rule's tree written back as text: the one way the expression language is written.

    format_rule(parse("count( cards ) <=1")) == "count(cards) <= 1"

parse(format_rule(tree)) is the same tree, for every tree parse can give. So a block, which is a
view of a rule's tree, writes text the one parser accepts (docs/v0.4.md), and a rule opened and
saved unchanged is the same rule.
"""

from decimal import Decimal

from probeowl.engine.expressions import (
    Binary,
    Call,
    ListOf,
    Literal,
    Node,
    Ref,
    Rows,
    Unary,
    parse,
)
from probeowl.errors import ConfigError

# How tightly each form binds, as the parser reads them: or, and, not, a comparison or in,
# + and -, * and /, a minus sign, and what stands alone.
_OR, _AND, _NOT, _COMPARISON, _SUM, _TERM, _MINUS, _PRIMARY = range(1, 9)
_BINARY = {"or": _OR, "and": _AND, "+": _SUM, "-": _SUM, "*": _TERM, "/": _TERM}


def format_rule(node: Node) -> str:
    """The rule as it is always written; ConfigError for a tree the language can't write."""
    text = _text(node)
    # The one check that covers every way a tree can be wrong: a name that is a keyword, a
    # function with the wrong arguments, a value the language has no literal for.
    try:
        same = parse(text) == node
    except ConfigError:
        same = False
    if not same:
        raise ConfigError("this is not a rule the expression language can write")
    return text


def _text(node: Node) -> str:
    if isinstance(node, Literal):
        return _literal(node.value)
    if isinstance(node, ListOf):
        return "[" + ", ".join(_text(item) for item in node.items) + "]"
    if isinstance(node, Ref):
        return ".".join(node.parts)
    if isinstance(node, Unary):
        return _unary(node)
    if isinstance(node, Binary):
        return _binary(node)
    return _call(node)


def _literal(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")  # as written: 500.00 stays 500.00, never 5E+2
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise ConfigError("this is not a rule the expression language can write")


def _precedence(node: Node) -> int:
    if isinstance(node, Unary):
        # not (a in b) is written a not in b: a comparison.
        if node.op == "not":
            return _COMPARISON if _is_in(node.operand) else _NOT
        return _MINUS
    if isinstance(node, Binary):
        return _BINARY.get(node.op, _COMPARISON)
    return _PRIMARY


def _is_in(node: Node) -> bool:
    return isinstance(node, Binary) and node.op == "in"


def _within(node: Node, at_least: int) -> str:
    """The node's text, in brackets when it binds less tightly than its place needs."""
    text = _text(node)
    return text if _precedence(node) >= at_least else f"({text})"


def _unary(node: Unary) -> str:
    if node.op == "not":
        if isinstance(node.operand, Binary) and node.operand.op == "in":
            inner = node.operand
            return f"{_within(inner.left, _SUM)} not in {_within(inner.right, _SUM)}"
        return f"not {_within(node.operand, _NOT)}"
    return f"-{_within(node.operand, _MINUS)}"


def _binary(node: Binary) -> str:
    own = _precedence(node)
    if own == _COMPARISON:
        # A comparison never chains: each side is a sum or tighter.
        return f"{_within(node.left, _SUM)} {node.op} {_within(node.right, _SUM)}"
    # The rest group to the left: a - (b - c) keeps its brackets, (a - b) - c needs none.
    return f"{_within(node.left, own)} {node.op} {_within(node.right, own + 1)}"


def _call(node: Call) -> str:
    if node.rows is None:
        return f"{node.name}()"
    inside = _rows(node.rows)
    if node.predicate is not None:
        inside += f", {_text(node.predicate)}"
    return f"{node.name}({inside})"


def _rows(rows: Rows) -> str:
    text = rows.location if rows.field is None else f"{rows.location}.{rows.field}"
    return text if rows.where is None else f"{text} where {_text(rows.where)}"
