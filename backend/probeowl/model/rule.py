# Author: @SaadZarook
"""A rule's tree as the API carries it, for blocks: the engine's own nodes, one for one.

Every field is always given, null where there is none, so a tree reads the same sent and
returned.

There is one grammar, in probeowl.engine.expressions. These models hold no rule of their own:
a tree read here is turned into the engine's nodes and written by its formatter, which refuses
any tree the parser would not give back.
"""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import Field

from probeowl.engine import expressions as engine
from probeowl.errors import ConfigError
from probeowl.model.common import Name, ProbeOwlModel

# The most rules one request parses, and the longest rule: far more than any probe holds.
MAX_RULES = 100
MAX_RULE_LENGTH = 2000

RuleText = Annotated[str, Field(min_length=1, max_length=MAX_RULE_LENGTH)]


class NumberNode(ProbeOwlModel):
    """A number, as written: 500.00 stays 500.00."""

    node: Literal["number"]
    text: str = Field(pattern=r"^\d+(\.\d+)?$", max_length=64)


class StringNode(ProbeOwlModel):
    """A string."""

    node: Literal["string"]
    value: str = Field(max_length=MAX_RULE_LENGTH)


class BooleanNode(ProbeOwlModel):
    """true or false."""

    node: Literal["boolean"]
    value: bool


class NullNode(ProbeOwlModel):
    """null."""

    node: Literal["null"]


class ListNode(ProbeOwlModel):
    """A list, for `in`."""

    node: Literal["list"]
    items: list["RuleNode"]


class RefNode(ProbeOwlModel):
    """A field: record.status, or a bare status inside a where or all/any/none."""

    node: Literal["ref"]
    parts: list[str] = Field(min_length=1)


class UnaryNode(ProbeOwlModel):
    """not x, or -x."""

    node: Literal["unary"]
    op: Literal["not", "-"]
    operand: "RuleNode"


class BinaryNode(ProbeOwlModel):
    """A comparison, `in`, `and`, `or` or arithmetic."""

    node: Literal["binary"]
    op: Literal["==", "!=", "<", "<=", ">", ">=", "in", "and", "or", "+", "-", "*", "/"]
    left: "RuleNode"
    right: "RuleNode"


class RuleRows(ProbeOwlModel):
    """The rows of a location, optionally one field of them, optionally filtered."""

    location: str
    field: str | None
    where: "RuleNode | None"


class CallNode(ProbeOwlModel):
    """count, exists, sum, min, max, unique, all, any, none or now."""

    node: Literal["call"]
    name: Literal["count", "exists", "sum", "min", "max", "unique", "all", "any", "none", "now"]
    rows: RuleRows | None
    predicate: "RuleNode | None"


RuleNode = Annotated[
    NumberNode
    | StringNode
    | BooleanNode
    | NullNode
    | ListNode
    | RefNode
    | UnaryNode
    | BinaryNode
    | CallNode,
    Field(discriminator="node"),
]

for _model in (ListNode, UnaryNode, BinaryNode, RuleRows, CallNode):
    _model.model_rebuild()


class ParseRules(ProbeOwlModel):
    """Rules to read, each for its tree and its sentence."""

    entity: Name = Field(description="Whose locations and cardinalities word the sentences.")
    rules: list[RuleText] = Field(min_length=1, max_length=MAX_RULES)
    condition: bool = Field(
        default=False, description='True for a step\'s when:, worded "Only when …".'
    )


class FormatRule(ProbeOwlModel):
    """A tree to write as a rule's text."""

    entity: Name = Field(description="Whose locations and cardinalities word the sentence.")
    tree: RuleNode
    condition: bool = Field(
        default=False, description='True for a step\'s when:, worded "Only when …".'
    )


class ParsedRule(ProbeOwlModel):
    """One rule: its text as it is always written, its tree and its sentence."""

    rule: str = Field(
        description=(
            "The rule as format writes it. A rule written another way (its spacing, quotes or "
            "spare brackets) differs from this, and stays as written until a person changes "
            "it. The text as sent when it doesn't parse."
        )
    )
    tree: RuleNode | None = Field(description="Null when the rule doesn't parse.")
    sentence: str | None = Field(description="Null when no sentence covers the rule.")
    error: str | None = Field(description="Why it doesn't parse, as the save checks say it.")


def to_engine(node: RuleNode) -> engine.Node:
    """The engine's node for a tree the API was given; ConfigError for a number it can't read."""
    if isinstance(node, NumberNode):
        try:
            return engine.Literal(Decimal(node.text))
        except InvalidOperation as err:
            raise ConfigError(f"{node.text!r} is not a number") from err
    if isinstance(node, StringNode | BooleanNode):
        return engine.Literal(node.value)
    if isinstance(node, NullNode):
        return engine.Literal(None)
    if isinstance(node, ListNode):
        return engine.ListOf(tuple(to_engine(item) for item in node.items))
    if isinstance(node, RefNode):
        return engine.Ref(tuple(node.parts))
    if isinstance(node, UnaryNode):
        return engine.Unary(node.op, to_engine(node.operand))
    if isinstance(node, BinaryNode):
        return engine.Binary(node.op, to_engine(node.left), to_engine(node.right))
    rows = node.rows
    return engine.Call(
        node.name,
        None
        if rows is None
        else engine.Rows(
            rows.location, rows.field, None if rows.where is None else to_engine(rows.where)
        ),
        None if node.predicate is None else to_engine(node.predicate),
    )


def from_engine(node: engine.Node) -> RuleNode:
    """The API's tree for a node the parser gave."""
    if isinstance(node, engine.Literal):
        value = node.value
        if value is None:
            return NullNode(node="null")
        if isinstance(value, bool):
            return BooleanNode(node="boolean", value=value)
        if isinstance(value, Decimal):
            return NumberNode(node="number", text=format(value, "f"))
        return StringNode(node="string", value=str(value))
    if isinstance(node, engine.ListOf):
        return ListNode(node="list", items=[from_engine(item) for item in node.items])
    if isinstance(node, engine.Ref):
        return RefNode(node="ref", parts=list(node.parts))
    if isinstance(node, engine.Unary):
        return UnaryNode.model_validate(
            {"node": "unary", "op": node.op, "operand": from_engine(node.operand)}
        )
    if isinstance(node, engine.Binary):
        return BinaryNode.model_validate(
            {
                "node": "binary",
                "op": node.op,
                "left": from_engine(node.left),
                "right": from_engine(node.right),
            }
        )
    rows = node.rows
    return CallNode.model_validate(
        {
            "node": "call",
            "name": node.name,
            "rows": None
            if rows is None
            else RuleRows(
                location=rows.location,
                field=rows.field,
                where=None if rows.where is None else from_engine(rows.where),
            ),
            "predicate": None if node.predicate is None else from_engine(node.predicate),
        }
    )
