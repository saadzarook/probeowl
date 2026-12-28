# Author: @SaadZarook
"""A rule as one plain sentence: what a block shows, and an expectation's title until edited.

    count(cards where status == 'active') <= 1     At most 1 card is active
    exists(webhook)                                There is a webhook delivery
    payment.amount == record.amount                The provider payment's amount equals …

Only the shapes listed in docs/v0.4.md have a sentence. Any other rule has none, and is shown as
its text: a sentence is never a guess at what a rule means. The words come from the entity: a
location is named by its title, in the singular or plural its count needs, and the location the
root key finds is the entity itself ("the top-up").
"""

from dataclasses import dataclass
from decimal import Decimal

from probeowl.engine.expressions import Binary, Call, ListOf, Literal, Node, Ref, Rows, Unary
from probeowl.engine.rule_text import format_rule
from probeowl.model.entity import Cardinality, Entity

# Fields whose value describes the record by itself: a card whose status is active is "an
# active card". Any other field is named: "a card with tier gold".
_DESCRIBING = {"status", "state", "type", "kind", "direction"}
_COUNTS = {
    "==": "exactly",
    "<=": "at most",
    ">=": "at least",
    "<": "fewer than",
    ">": "more than",
}
_COMPARES = {
    "==": "equals",
    "!=": "differs from",
    "<": "is less than",
    "<=": "is at most",
    ">": "is greater than",
    ">=": "is at least",
}
_VALUES = {
    "==": "",
    "!=": "other than ",
    "<": "less than ",
    "<=": "at most ",
    ">": "greater than ",
    ">=": "at least ",
}
_MOMENTS = {">": "after", "<": "before", ">=": "at or after", "<=": "at or before"}


@dataclass(frozen=True)
class _Noun:
    one: str
    many: str

    def counted(self, count: Decimal) -> str:
        return self.one if count == 1 else self.many


def sentence(node: Node, entity: Entity, condition: bool = False) -> str | None:
    """The rule as a sentence, or None when no sentence covers it."""
    said = _Sentences(entity).of(node)
    if said is None or not condition:
        return said
    return f"Only when {_lower_first(said)}"


def _lower_first(text: str) -> str:
    first = text.split(" ", 1)[0]
    # An acronym keeps its capitals: "API calls" is never "aPI calls".
    if len(first) > 1 and first.isupper():
        return text
    return text[:1].lower() + text[1:]


def _upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def _singular(words: str) -> str:
    head, _, last = words.rpartition(" ")
    lowered = last.lower()
    if lowered.endswith("ies") and len(last) > 3:
        last = last[:-3] + "y"
    elif lowered.endswith(("ses", "xes", "ches", "shes")):
        last = last[:-2]
    elif lowered.endswith("s") and not lowered.endswith(("ss", "us", "is")):
        last = last[:-1]
    return f"{head} {last}".strip()


def _plural(words: str) -> str:
    head, _, last = words.rpartition(" ")
    lowered = last.lower()
    if lowered.endswith("y") and len(last) > 1 and lowered[-2] not in "aeiou":
        last = last[:-1] + "ies"
    elif lowered.endswith(("s", "x", "ch", "sh")):
        last += "es"
    else:
        last += "s"
    return f"{head} {last}".strip()


def _a(words: str) -> str:
    return f"{'an' if words[:1].lower() in 'aeiou' else 'a'} {words}"


def _value(node: Node) -> str | None:
    """A literal as a sentence says it: a string bare, a number as written."""
    if not isinstance(node, Literal):
        return None
    if node.value is None:
        return "empty"
    if isinstance(node.value, str):
        return node.value
    return format_rule(node)


def _field_is(node: Node | None) -> tuple[str, str] | None:
    """(field, value) of a filter that is one `field == 'value'`, the only kind with words."""
    if (
        isinstance(node, Binary)
        and node.op == "=="
        and isinstance(node.left, Ref)
        and len(node.left.parts) == 1
        and isinstance(node.right, Literal)
        and isinstance(node.right.value, str)
    ):
        return node.left.parts[0], node.right.value
    return None


class _Sentences:
    def __init__(self, entity: Entity):
        self._entity = entity
        # The location the root key finds is the subject itself.
        self._root = next(
            (name for name, location in entity.locations.items() if location.key_from is None),
            None,
        )

    def of(self, node: Node) -> str | None:
        if isinstance(node, Unary) and node.op == "not":
            inner = node.operand
            if isinstance(inner, Call) and inner.name == "exists":
                return self._exists(inner, there=False)
            if isinstance(inner, Binary) and inner.op == "in":
                return self._in(inner, negated=True)
            return None
        if isinstance(node, Call):
            if node.name == "exists":
                return self._exists(node, there=True)
            if node.name == "unique":
                return self._unique(node)
            if node.name in ("all", "any", "none"):
                return self._each(node)
            return None
        if isinstance(node, Binary):
            if node.op == "in":
                return self._in(node, negated=False)
            if node.op in _COMPARES:
                return self._count(node) or self._sums(node) or self._compare(node)
        return None

    # --- Nouns ----------------------------------------------------------------------------

    def _noun(self, name: str) -> _Noun | None:
        if name == self._root:
            title = _lower_first(self._entity.title)
            return _Noun(title, _plural(title))
        location = self._entity.locations.get(name)
        if location is not None:
            title = _lower_first(location.title)
            if location.cardinality is Cardinality.MANY:
                return _Noun(_singular(title), title)
            return _Noun(title, _plural(title))
        for parent in self._entity.locations.values():
            child = parent.each.get(name)
            if child is not None:
                title = _lower_first(child.title)
                return _Noun(title, _plural(title))
        return None

    def _filtered(self, rows: Rows) -> tuple[_Noun, str, str] | None:
        """The rows' noun, with what goes before it ("active ") and after it (" with tier gold")."""
        noun = self._noun(rows.location)
        if noun is None:
            return None
        if rows.where is None:
            return noun, "", ""
        pair = _field_is(rows.where)
        if pair is None:
            return None
        field, value = pair
        return (
            (noun, f"{value} ", "")
            if field in _DESCRIBING
            else (noun, "", f" with {field} {value}")
        )

    # --- Sentences ------------------------------------------------------------------------

    def _exists(self, call: Call, there: bool) -> str | None:
        found = self._filtered(call.rows) if call.rows is not None else None
        if found is None:
            return None
        noun, before, after = found
        named = f"{before}{noun.one}{after}"
        return f"There is {_a(named)}" if there else f"There is no {named}"

    def _count(self, node: Binary) -> str | None:
        call, number = node.left, node.right
        if not (isinstance(call, Call) and call.name == "count" and call.rows is not None):
            return None
        if not (isinstance(number, Literal) and isinstance(number.value, Decimal)):
            return None
        how = _COUNTS.get(node.op)
        noun = self._noun(call.rows.location)
        if how is None or noun is None:
            return None
        count, shown = number.value, format_rule(number)
        named = noun.counted(count)
        if call.rows.where is None:
            verb = "is" if count == 1 else "are"
            return f"There {verb} {how} {shown} {named}"
        pair = _field_is(call.rows.where)
        if pair is None:
            return None
        field, value = pair
        if field in _DESCRIBING:
            verb = "is" if count == 1 else "are"
            return f"{_upper_first(how)} {shown} {named} {verb} {value}"
        verb = "has" if count == 1 else "have"
        return f"{_upper_first(how)} {shown} {named} {verb} {field} {value}"

    def _owned(self, node: Node) -> str | None:
        """ "the provider payment's amount", for location.field."""
        if not (isinstance(node, Ref) and len(node.parts) == 2):
            return None
        noun = self._noun(node.parts[0])
        return None if noun is None else f"the {noun.one}'s {node.parts[1]}"

    def _compare(self, node: Binary) -> str | None:
        left = self._owned(node.left)
        if left is None:
            return None
        right = self._owned(node.right)
        if right is not None:
            return f"{_upper_first(left)} {_COMPARES[node.op]} {right}"
        value = _value(node.right)
        if value is None:
            return None
        if node.op == "==":
            return f"{_upper_first(left)} is {value}"
        if node.op == "!=":
            return f"{_upper_first(left)} is not {value}"
        return f"{_upper_first(left)} {_COMPARES[node.op]} {value}"

    def _in(self, node: Binary, negated: bool) -> str | None:
        left = self._owned(node.left)
        if left is None or not isinstance(node.right, ListOf) or not node.right.items:
            return None
        values = [_value(item) for item in node.right.items]
        if any(value is None for value in values):
            return None
        said = [value for value in values if value is not None]
        listed = said[0] if len(said) == 1 else f"{', '.join(said[:-1])} or {said[-1]}"
        return f"{_upper_first(left)} is {'not ' if negated else ''}{listed}"

    def _unique(self, call: Call) -> str | None:
        rows = call.rows
        if rows is None or rows.field is None or rows.where is not None:
            return None
        noun = self._noun(rows.location)
        return None if noun is None else f"No two {noun.many} share {_a(rows.field)}"

    def _each(self, call: Call) -> str | None:
        if call.rows is None or call.predicate is None:
            return None
        found = self._filtered(call.rows)
        has = self._has(call.predicate)
        if found is None or has is None:
            return None
        noun, before, after = found
        start = {"all": "Every", "any": "At least one", "none": "No"}[call.name]
        return f"{start} {before}{noun.one}{after} has {has}"

    def _has(self, predicate: Node) -> str | None:
        """What each row has: "valid_to after now", "status active", "the same status on …"."""
        if not (isinstance(predicate, Binary) and predicate.op in _COMPARES):
            return None
        left, right = predicate.left, predicate.right
        # controller.status == status: a lookup per row agrees with the row.
        for other, own in ((left, right), (right, left)):
            if (
                predicate.op == "=="
                and isinstance(other, Ref)
                and len(other.parts) == 2
                and isinstance(own, Ref)
                and own.parts == other.parts[1:]
            ):
                noun = self._noun(other.parts[0])
                return None if noun is None else f"the same {own.parts[0]} on the {noun.one}"
        if not (isinstance(left, Ref) and len(left.parts) == 1):
            return None
        field = left.parts[0]
        if isinstance(right, Call) and right.name == "now":
            when = _MOMENTS.get(predicate.op)
            return None if when is None else f"{field} {when} now"
        value = _value(right)
        return None if value is None else f"{field} {_VALUES[predicate.op]}{value}"

    def _sums(self, node: Binary) -> str | None:
        """sum(ledger.amount where direction == 'credit') == sum(… 'debit')."""
        left, right = node.left, node.right
        if node.op != "==" or not (isinstance(left, Call) and left.name == "sum"):
            return None
        first = self._summed(left)
        if first is None:
            return None
        noun, what = first
        if isinstance(right, Call) and right.name == "sum" and right.rows is not None:
            second = self._summed(right)
            same = left.rows is not None and right.rows.location == left.rows.location
            if second is None or not same:
                return None
            return f"The {noun.many}' {what} add up to their {second[1]}"
        value = _value(right)
        return None if value is None else f"The {noun.many}' {what} add up to {value}"

    def _summed(self, call: Call) -> tuple[_Noun, str] | None:
        rows = call.rows
        if rows is None or rows.field is None:
            return None
        found = self._filtered(Rows(rows.location, None, rows.where))
        if found is None or found[2]:
            return None  # only a describing filter reads well before the field
        noun, before, _ = found
        return noun, f"{before}{_plural(rows.field)}"
