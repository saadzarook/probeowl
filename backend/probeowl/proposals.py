# Author: @SaadZarook
"""Probe by example: the checks that hold for a few healthy records (docs/v0.4.md).

Made from finished runs as they are stored, so from masked results: nothing is looked up here.
A masked field is taken out of the rows by its name before anything reads them, so no proposal
can show, hint at or compare its value; it is listed by name, with the reason.

In order of preference: the same value in two systems, how many records there are, a field
that takes one of a few values. Never an exact value of one record, such as an amount.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from probeowl.engine.expressions import (
    Binary,
    Call,
    ListOf,
    Literal,
    Node,
    Ref,
    Rows,
    Unavailable,
    evaluate,
    fields_used,
    parse,
)
from probeowl.engine.masking import MASKED, masked_fields
from probeowl.engine.rule_text import format_rule
from probeowl.engine.sentences import DESCRIBING, sentence
from probeowl.errors import ConfigError, RequestError
from probeowl.healthy import compare_fields, fields_with_role
from probeowl.model.catalog import ColumnRole
from probeowl.model.check import LoadedApplication
from probeowl.model.common import split_field_ref
from probeowl.model.entity import Cardinality, Entity, Location
from probeowl.model.proposal import (
    MIN_EXAMPLES,
    ExampleNotRead,
    ExampleRead,
    NotProposed,
    NotProposedReason,
    Proposal,
    ProposalKind,
    Proposals,
    ProposalValue,
)
from probeowl.model.rule import from_engine
from probeowl.model.run import Outcome, Run, RunStatus, ValueKind

# More than a person reads: the first of each kind, in order of preference.
MAX_PROPOSALS = 12
# A field with more values than this among a location's rows is not one of a few.
_FEW = 4
_FINISHED = (RunStatus.PASSED, RunStatus.FAILED, RunStatus.NOT_CHECKED)
_EXACT_KINDS = (
    ValueKind.DATETIME,
    ValueKind.DATE,
    ValueKind.TIME,
    ValueKind.INTEGER,
    ValueKind.DECIMAL,
    ValueKind.FLOAT,
)


@dataclass(frozen=True)
class _Example:
    """One run's rows per location Found, masked fields left out, and each field's type."""

    run: str
    found: dict[str, list[dict[str, Any]]]
    exact: frozenset[tuple[str, str]]

    def rows(self, location: str, *, counting: bool = False) -> list[dict[str, Any]]:
        """The evaluator's view (expressions.Data): a location not Found cannot be read."""
        if location not in self.found:
            raise Unavailable(location, "not found")
        return self.found[location]

    def fanned_out(self, location: str, row: dict[str, Any]) -> list[dict[str, Any]] | None:
        """No proposal reads a fan-out lookup."""
        return None


def propose(app: LoadedApplication, entity: Entity, runs: list[Run]) -> Proposals:
    """The checks that hold for these finished runs of the entity, and what was left out."""
    _usable_together(entity, runs)
    # A lookup that failed read nothing: its example is named, and never proposed from (#323).
    unread = {run.id: failed for run in runs if (failed := _failed_lookup(entity, run)) is not None}
    asked, runs = runs, [run for run in runs if run.id not in unread]
    if len(runs) < MIN_EXAMPLES:
        raise _too_few_read(asked, unread)
    left_out: list[NotProposed] = []
    hidden: dict[str, set[str]] = {}
    for name, location in entity.locations.items():
        masked = masked_fields(entity, location, app.rest_connectors)
        hidden[name] = {
            field for field in _field_names(runs, name) if field in masked
        } | _marked_masked(runs, name)
        left_out += [
            NotProposed(location=name, field=field, reason=NotProposedReason.PII)
            for field in sorted(hidden[name])
        ]
    examples = [_example(run, hidden) for run in runs]
    usable = {
        name: location
        for name, location in entity.locations.items()
        if all(name in example.found for example in examples)
    }
    left_out += [
        NotProposed(location=name, field=None, reason=NotProposedReason.NOT_FOUND_IN_EVERY_EXAMPLE)
        for name in entity.locations
        if name not in usable
    ]
    one_of, not_one_of = _one_of(app, entity, usable, examples)
    proposals = [
        *_same_across_systems(entity, usable, examples),
        *_counts(app, entity, usable, examples),
        *one_of,
    ][:MAX_PROPOSALS]
    return Proposals(
        examples=[_read(run, unread.get(run.id)) for run in asked],
        proposals=proposals,
        not_proposed=left_out + _unused(not_one_of, proposals),
    )


def _usable_together(entity: Entity, runs: list[Run]) -> None:
    if len({run.id for run in runs}) != len(runs):
        raise RequestError("each example is a different run", {"runs": "a run is given twice"})
    for run in runs:
        if run.entity != entity.entity:
            raise _refused(run, f"is a run of {run.entity}, not of {entity.entity}")
        if run.status not in _FINISHED:
            raise _refused(run, f"is {run.status.value}: an example is a run that finished")
        if run.environment != runs[0].environment:
            raise _refused(
                run, f"ran in {run.environment}, and run {runs[0].id} in {runs[0].environment}"
            )


def _refused(run: Run, why: str) -> RequestError:
    message = f"run {run.id} {why}"
    return RequestError(message, {"runs": message})


def _top_level(run: Run, location: str) -> Iterator[list[dict[str, Any]]]:
    for result in run.locations:
        if result.location == location and result.parent is None and result.evidence is not None:
            yield result.evidence.rows


def _field_names(runs: list[Run], location: str) -> list[str]:
    """Every field name the location's rows carry in any example. Names only: no value is read."""
    names: dict[str, None] = {}
    for run in runs:
        for rows in _top_level(run, location):
            for row in rows:
                names.update(dict.fromkeys(row))
    return list(names)


def _marked_masked(runs: list[Run], location: str) -> set[str]:
    """Fields a run stored masked whatever the entity says now: its lists may have changed."""
    return {
        field
        for run in runs
        for rows in _top_level(run, location)
        for row in rows
        for field, value in row.items()
        if value == MASKED
    }


def _example(run: Run, hidden: dict[str, set[str]]) -> _Example:
    found: dict[str, list[dict[str, Any]]] = {}
    exact: set[tuple[str, str]] = set()
    for result in run.locations:
        if result.parent is not None or result.outcome is not Outcome.FOUND:
            continue
        if result.evidence is None or not result.evidence.rows:
            continue
        masked = hidden.get(result.location, set())
        # Scalars only: an object or a list is not a value a rule compares.
        found[result.location] = [
            {
                field: value
                for field, value in row.items()
                if field not in masked and not isinstance(value, dict | list)
            }
            for row in result.evidence.rows
        ]
        exact |= {
            (result.location, field)
            for field, kind in result.evidence.column_types.items()
            if kind in _EXACT_KINDS
        }
    return _Example(run.id, found, frozenset(exact))


def _read(run: Run, not_read: ExampleNotRead | None) -> ExampleRead:
    top = [result for result in run.locations if result.parent is None]
    return ExampleRead(
        run=run.id,
        subject=run.subject,
        found=sum(result.outcome is Outcome.FOUND for result in top),
        locations=len(top),
        not_read=not_read,
    )


def _failed_lookup(entity: Entity, run: Run) -> ExampleNotRead | None:
    """The first top-level lookup of the run that failed, if one did.

    Error only: Missing, and Blocked under a Missing record, are answers about the record.
    """
    for result in run.locations:
        if result.parent is None and result.outcome is Outcome.ERROR:
            location = entity.locations.get(result.location)
            return ExampleNotRead(
                location=result.location,
                title=(location.title if location is not None else None) or result.location,
                reason=result.reason or "the lookup failed",
            )
    return None


def _too_few_read(runs: list[Run], unread: dict[str, ExampleNotRead]) -> RequestError:
    read = len(runs) - len(unread)
    named = "; ".join(
        f"{run.subject or f'run {run.id}'} couldn't be read ({unread[run.id].title}: "
        f"{unread[run.id].reason})"
        for run in runs
        if run.id in unread
    )
    message = (
        f"{MIN_EXAMPLES} examples must be read, and "
        f"{'none was' if read == 0 else f'only {read} was'}: {named}"
    )
    return RequestError(message, {"examples": message})


# --- The same value in two systems ------------------------------------------------------------


def _same_across_systems(
    entity: Entity, usable: dict[str, Location], examples: list[_Example]
) -> Iterator[Proposal]:
    single = [
        name
        for name, location in usable.items()
        if location.cardinality is not Cardinality.MANY
        and all(len(example.found[name]) == 1 for example in examples)
    ]
    for index, first in enumerate(single):
        for second in single[index + 1 :]:
            if usable[first].using == usable[second].using:
                continue  # one system: a join there says more than a probe would
            # The record every lookup starts from reads best on the right: payment == record.
            left, right = (second, first) if usable[first].key_from is None else (first, second)
            for ours, theirs in _shared_fields(examples, left, right):
                if _links(entity, usable, (left, ours), (right, theirs)):
                    continue
                node = Binary("==", Ref((left, ours)), Ref((right, theirs)))
                values = {
                    example.run: example.found[left][0].get(ours)
                    for example in examples
                    if example.found[left][0].get(ours) is not None
                    and example.found[right][0].get(theirs) is not None
                }
                held = [
                    example.run
                    for example in examples
                    if example.run in values and _holds(node, example)
                ]
                proposal = _proposal(
                    ProposalKind.SAME_ACROSS_SYSTEMS, node, entity, examples, held, values
                )
                if proposal is not None:
                    yield proposal


def _shared_fields(examples: list[_Example], left: str, right: str) -> list[tuple[str, str]]:
    """Fields the two locations both have, by name whatever its case, as each spells it."""
    theirs = {field.lower(): field for example in examples for field in example.found[right][0]}
    ours: dict[str, None] = {}
    for example in examples:
        ours.update(dict.fromkeys(example.found[left][0]))
    return [(field, theirs[field.lower()]) for field in ours if field.lower() in theirs]


def _links(
    entity: Entity,
    usable: dict[str, Location],
    one: tuple[str, str],
    other: tuple[str, str],
) -> bool:
    """Whether the two fields are equal by construction: the key one location was found by."""
    if one[1].lower() == entity.root_key.lower():
        return True
    for (name, _), source in ((one, other), (other, one)):
        key_from = usable[name].key_from
        if key_from is not None:
            location, field = split_field_ref(key_from)
            if (location, field.lower()) == (source[0], source[1].lower()):
                return True
    return False


# --- How many records -------------------------------------------------------------------------


def _counts(
    app: LoadedApplication,
    entity: Entity,
    usable: dict[str, Location],
    examples: list[_Example],
) -> Iterator[Proposal]:
    for name, location in usable.items():
        if location.cardinality is not Cardinality.MANY:
            continue
        wheres: list[Node | None] = [None]
        for field in _describing(app, location, examples, name):
            seen = sorted({row[field] for example in examples for row in example.found[name]})
            wheres += [Binary("==", Ref((field,)), Literal(value)) for value in seen]
        for where in wheres:
            call = Call("count", Rows(name, None, where), None)
            counts = {example.run: evaluate(call, example) for example in examples}
            low, high = min(counts.values()), max(counts.values())
            if low == high:
                node = Binary("==", call, Literal(low))
            elif where is None:
                node = Binary(">=", call, Literal(low))
            else:
                node = Binary("<=", call, Literal(high))
            held = [example.run for example in examples if _holds(node, example)]
            proposal = _proposal(ProposalKind.COUNT, node, entity, examples, held, counts)
            if proposal is not None:
                yield proposal


def _describes(app: LoadedApplication, location: Location) -> set[str]:
    """The fields, lowercase, that say what kind of record it is: a status, a type.

    The catalog's status role where a column has one, whatever the column is called; and the
    names a status usually has, for a REST field or a column nobody has marked.
    """
    marked = fields_with_role(app, location, ColumnRole.STATUS)
    return {field.lower() for field in marked} | DESCRIBING


def _describing(
    app: LoadedApplication, location: Location, examples: list[_Example], name: str
) -> list[str]:
    """A many location's describing fields that take only a few values among its rows."""
    describes = _describes(app, location)
    fields: dict[str, set[Any]] = {}
    for example in examples:
        for row in example.found[name]:
            for field, value in row.items():
                fields.setdefault(field, set()).add(value)
    return [
        field
        for field, values in fields.items()
        if field.lower() in describes
        and len(values) <= _FEW
        and all(isinstance(value, str) for value in values)
    ]


# --- One of a few values ----------------------------------------------------------------------


def _one_of(
    app: LoadedApplication,
    entity: Entity,
    usable: dict[str, Location],
    examples: list[_Example],
) -> tuple[list[Proposal], list[NotProposed]]:
    proposals: list[Proposal] = []
    left_out: list[NotProposed] = []
    for name, location in usable.items():
        if location.cardinality is Cardinality.MANY or any(
            len(example.found[name]) != 1 for example in examples
        ):
            continue
        varying = {field.lower() for field in compare_fields(app, location).varying}
        describes = _describes(app, location)
        fields: dict[str, None] = {}
        for example in examples:
            fields.update(dict.fromkeys(example.found[name][0]))
        for field in fields:
            values = {example.run: example.found[name][0].get(field) for example in examples}
            if any(value is None or isinstance(value, bool) for value in values.values()):
                continue
            if field.lower() in varying:
                left_out.append(_left_out(name, field, NotProposedReason.EXPECTED_TO_VARY))
                continue
            exact = any((name, field) in example.exact for example in examples)
            distinct = sorted({str(value) for value in values.values()})
            # An amount, a timestamp or an ID is one record's own value, never a rule.
            if exact or len(distinct) == len(examples) or any(map(_exact, values.values())):
                left_out.append(_left_out(name, field, NotProposedReason.ONE_RECORD_ONLY))
                continue
            if field.lower() not in describes:
                # The same user or app version in three examples says nothing about the next.
                continue
            node = Binary("in", Ref((name, field)), ListOf(tuple(map(Literal, distinct))))
            held = [example.run for example in examples if _holds(node, example)]
            proposal = _proposal(ProposalKind.ONE_OF, node, entity, examples, held, values)
            if proposal is not None:
                proposals.append(proposal)
    return proposals, left_out


def _left_out(location: str, field: str, reason: NotProposedReason) -> NotProposed:
    return NotProposed(location=location, field=field, reason=reason)


def _exact(value: Any) -> bool:
    """Whether a value is a number or a moment, also when an API sent it as text."""
    if not isinstance(value, str):
        return True
    try:
        Decimal(value)
    except InvalidOperation:
        pass
    else:
        return True
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


# --- Shared -----------------------------------------------------------------------------------


def _holds(node: Node, example: _Example) -> bool:
    try:
        return evaluate(node, example) is True
    except Unavailable:
        return False


def _proposal(
    kind: ProposalKind,
    node: Node,
    entity: Entity,
    examples: list[_Example],
    held: list[str],
    values: dict[str, Any],
) -> Proposal | None:
    """The proposal, when it held for most examples and the language can write it."""
    if len(held) < 2 or 2 * len(held) <= len(examples):
        return None
    try:
        rule = format_rule(node)
    except ConfigError:
        return None  # a field named after a keyword: no rule can name it
    return Proposal(
        kind=kind,
        rule=rule,
        tree=from_engine(node),
        sentence=sentence(node, entity),
        held_for=held,
        holds_for_all=len(held) == len(examples),
        values=[
            ProposalValue(run=example.run, value=_text(values[example.run]))
            for example in examples
            if example.run in values
        ],
    )


def _text(value: Any) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _unused(left_out: list[NotProposed], proposals: list[Proposal]) -> list[NotProposed]:
    """Without the fields a proposal reads: amount is in 'equal across systems', so not left out."""
    used = {
        (location, field.lower())
        for proposal in proposals
        for location, field in fields_used(parse(proposal.rule))
    }
    return [
        item
        for item in left_out
        if item.field is None or (item.location, item.field.lower()) not in used
    ]
