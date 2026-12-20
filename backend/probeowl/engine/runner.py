# Author: @SaadZarook
"""Run one probe on one subject: read its locations, then test its expectations."""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from decimal import Decimal
from difflib import get_close_matches
from typing import Any

from probeowl.connectors.lookup import ReplicaLag
from probeowl.engine.expressions import (
    Binary,
    Call,
    ListOf,
    Node,
    Ref,
    Unary,
    Unavailable,
    duplicates,
    evaluate,
    failing_rows,
    locations_used,
    matching_rows,
    parse,
)
from probeowl.engine.locations import (
    Connector,
    LocationRead,
    all_connectors,
    read_locations,
    unreadable,
)
from probeowl.engine.masking import MASKED, NOTHING_MASKED, Masked, mask_text, masked_fields
from probeowl.errors import ConfigError
from probeowl.model.entity import Entity
from probeowl.model.probe import Probe
from probeowl.model.run import (
    ExpectationEvaluation,
    ExpectationResult,
    ExpectationRow,
    LocationResult,
    NotApplicable,
    Outcome,
    RunStatus,
)

# Locations whose data could not be read; an expectation that needs one is skipped.
_UNREADABLE = {Outcome.BLOCKED, Outcome.ERROR, Outcome.STALE, Outcome.NOT_CONFIGURED}
# Locations read but holding no record. Only counting reads them; anything else is skipped,
# so `sum(credit) == sum(debit)` never passes as 0 == 0 on a ledger that is not there.
_EMPTY = {Outcome.MISSING, Outcome.WAITING}


@dataclass(frozen=True)
class ProbeResult:
    """What a probe found: every location, every expectation, and the run's status."""

    status: RunStatus
    locations: list[LocationResult]
    expectations: list[ExpectationEvaluation]
    # Connectors with no binding here, and the checks that left unchecked (#25).
    not_applicable: list[NotApplicable]


@dataclass(frozen=True)
class _Expectation:
    text: str
    node: Node
    # What the rule means in words, when the probe says: results lead with it (#211).
    title: str | None


@dataclass(frozen=True)
class _Step:
    when: tuple[str, Node] | None
    expect: list[_Expectation]


def check_probe(probe: Probe, entity: Entity) -> list[_Step]:
    """Parse every condition and expectation; ConfigError if one cannot run on this entity."""
    if probe.entity != entity.entity:
        raise ConfigError(f"probe {probe.probe} is for entity {probe.entity}, not {entity.entity}")
    steps = []
    for step in probe.steps:
        when = (step.when, _parse(step.when, entity)) if step.when else None
        expect = []
        for item in step.expect:
            text, title = (item, None) if isinstance(item, str) else (item.rule, item.title)
            expect.append(_Expectation(text, _parse(text, entity), title))
        steps.append(_Step(when, expect))
    return steps


def _parse(text: str, entity: Entity) -> Node:
    node = parse(text)
    parents = _fan_out_parents(entity)
    known = [*entity.locations, *parents]
    unknown = locations_used(node) - set(known)
    if unknown:
        raise ConfigError(
            f"{text!r} reads {', '.join(sorted(unknown))}, not a location of {entity.entity}"
            f"{_did_you_mean(sorted(unknown), known)}; its locations are {', '.join(known)}"
        )
    _check_fan_out_reads(text, node, parents, None)
    return node


def _did_you_mean(unknown: list[str], known: list[str]) -> str:
    """' (did you mean card?)' when a misspelt location is close to one that exists."""
    close = [m for name in unknown for m in get_close_matches(name, known, n=1, cutoff=0.6)]
    return f" (did you mean {', '.join(close)}?)" if close else ""


def _fan_out_parents(entity: Entity) -> dict[str, str]:
    return {child: name for name, loc in entity.locations.items() for child in loc.each}


def _check_fan_out_reads(
    text: str, node: Node | None, parents: dict[str, str], row_of: str | None
) -> None:
    # A fan-out location has one lookup per row of its parent, so it is read per row:
    # all(cards, controller.status == status), never controller.status on its own.
    if isinstance(node, Ref) and len(node.parts) > 1 and node.parts[0] in parents:
        parent = parents[node.parts[0]]
        if row_of != parent:
            raise ConfigError(
                f"{text!r} reads {node.parts[0]}, which is looked up per row of {parent}: "
                f"read it inside all({parent}, ...), any(...), none(...) or a where on {parent}"
            )
    elif isinstance(node, Call) and node.rows is not None:
        if node.rows.location in parents:
            raise ConfigError(
                f"{text!r} counts {node.rows.location}, which is looked up per row of "
                f"{parents[node.rows.location]}: use {node.rows.location}.<field> inside "
                f"all({parents[node.rows.location]}, ...) instead"
            )
        _check_fan_out_reads(text, node.rows.where, parents, node.rows.location)
        _check_fan_out_reads(text, node.predicate, parents, node.rows.location)
    elif isinstance(node, Unary):
        _check_fan_out_reads(text, node.operand, parents, row_of)
    elif isinstance(node, Binary):
        _check_fan_out_reads(text, node.left, parents, row_of)
        _check_fan_out_reads(text, node.right, parents, row_of)
    elif isinstance(node, ListOf):
        for item in node.items:
            _check_fan_out_reads(text, item, parents, row_of)


def run_probe(
    probe: Probe,
    entity: Entity,
    subject: str,
    connectors: Mapping[str, Connector | None],
    on_location: Callable[[LocationResult], None] | None = None,
    deadline: float | None = None,
    replica_lag: Mapping[str, ReplicaLag] | None = None,
    caveat_unknown_lag: bool = False,
    *,
    rest_connectors: Collection[str],
) -> ProbeResult:
    """Run a probe on one subject. on_location sees each location as it is read.

    rest_connectors: the names of the REST connectors, whose locations show only what they
    expose. Required: left out, a REST answer would be shown whole.

    deadline: a time.monotonic() value; locations not read by then are Error.
    caveat_unknown_lag: in Production, a Missing record on a replica whose lag is unknown
    carries a caveat, and so does every expectation that reads it.
    """
    steps = check_probe(probe, entity)  # before any lookup: a bad probe never runs
    bound = check_run(probe, entity, connectors)
    reads = read_locations(
        entity,
        subject,
        bound,
        rest_connectors,
        on_location,
        deadline,
        replica_lag,
        caveat_unknown_lag,
    )
    data = _Data(reads)
    masked = {
        name: masked_fields(entity, loc, rest_connectors) for name, loc in _all_locations(entity)
    }
    # A masked key can also be in a field of another name, such as an API's echo of it.
    hidden = frozenset().union(*(read.all_hidden_values() for read in reads.values()))
    expectations: list[ExpectationEvaluation] = []
    # The data skipped expectations could not use: read and absent, or not readable (#81).
    # Data from a connector with no binding here is neither: such a check is not applicable.
    unusable: list[Unavailable] = []
    not_applicable: list[str] = []
    for index, step in enumerate(steps):
        data.read.clear()
        skip_all, cause = _skip_reason(step, data)
        by_condition = list(data.read)
        for expectation in step.expect:
            node = expectation.node
            if skip_all is not None:
                caveat = _caveat(by_condition)
                skipped = _evaluation(index, expectation, ExpectationResult.SKIP, skip_all, caveat)
                expectations.append(_counted_against(skipped, cause, unusable, not_applicable))
                continue
            data.read[:] = by_condition
            try:
                passed = evaluate(node, data) is True
            except Unavailable as err:
                skipped = _evaluation(
                    index, expectation, ExpectationResult.SKIP, str(err), _caveat(data.read)
                )
                expectations.append(_counted_against(skipped, err, unusable, not_applicable))
                continue
            caveat = _caveat(data.read)
            result = ExpectationResult.PASS if passed else ExpectationResult.FAIL
            detail = None if passed else mask_text(_detail(node, data, masked, entity), hidden)
            about = None if passed else _rows_about(node, data, masked, entity, hidden)
            expectations.append(_evaluation(index, expectation, result, detail, caveat, about))
    locations = [result for read in reads.values() for result in read.results()]
    return ProbeResult(
        status=run_status(expectations, locations, unusable),
        locations=locations,
        expectations=expectations,
        not_applicable=_not_applicable(entity, bound, not_applicable),
    )


def _counted_against(
    skipped: ExpectationEvaluation,
    cause: Unavailable | None,
    unusable: list[Unavailable],
    not_applicable: list[str],
) -> ExpectationEvaluation:
    """A skipped expectation, marked not applicable when its cause is a connector not bound."""
    if cause is None:
        return skipped
    if cause.not_configured is None:
        unusable.append(cause)
        return skipped
    not_applicable.append(cause.not_configured)
    return skipped.model_copy(update={"not_applicable": True})


def _not_applicable(
    entity: Entity, connectors: Mapping[str, Connector | None], checks: list[str]
) -> list[NotApplicable]:
    """Per connector with no binding here: its locations, and the checks they left unchecked."""
    unbound = [name for name, connector in connectors.items() if connector is None]
    return [
        NotApplicable(
            connector=name,
            locations=[loc for loc, using in all_connectors(entity) if using == name],
            checks=checks.count(name),
        )
        for name in sorted(unbound)
        if any(using == name for _, using in all_connectors(entity))
    ]


def run_status(
    expectations: list[ExpectationEvaluation],
    locations: list[LocationResult],
    unusable: list[Unavailable],
) -> RunStatus:
    """The run status rule (#81, docs/design.md), in this order: Failed, Not checked, Passed.

    Failed: an expectation was evaluated and did not hold, or a record it needs was read and is
    absent (Missing, an empty link, a count that is not one). Not checked: nothing failed, and an
    expectation could not be evaluated because data could not be read (Error, Stale, a row not
    looked up, or a Blocked chain starting at one of those), or a location is Error even if
    nothing reads it. Passed: everything evaluated held; a false condition counts against nothing.
    """
    if any(e.result is ExpectationResult.FAIL for e in expectations) or any(
        u.absent for u in unusable
    ):
        return RunStatus.FAILED
    if unusable or any(r.outcome is Outcome.ERROR for r in locations):
        return RunStatus.NOT_CHECKED
    return RunStatus.PASSED


def check_run(
    probe: Probe, entity: Entity, connectors: Mapping[str, Connector | None]
) -> dict[str, Connector | None]:
    """Everything that can be checked before a run starts; ConfigError if it cannot run.

    A connector given as None has no binding here: its locations will be Not configured (#25).
    The run service refuses that in Production before it gets here.
    """
    check_probe(probe, entity)
    for name, using in all_connectors(entity):
        if using not in connectors:
            raise ConfigError(f"location {name} uses connector {using}, which is not loaded")
    return dict(connectors)


def _skip_reason(step: _Step, data: "_Data") -> tuple[str | None, Unavailable | None]:
    """Why a step's expectations are skipped, and the data it could not use, if that is why."""
    if step.when is None:
        return None, None
    text, node = step.when
    try:
        holds = evaluate(node, data) is True
    except Unavailable as err:
        return f"its condition {err}", err
    # A condition that does not hold is the probe working as written, not a problem.
    return (None, None) if holds else (f"when {text} is false", None)


def _evaluation(
    step: int,
    expectation: _Expectation,
    result: ExpectationResult,
    detail: str | None,
    caveat: str | None,
    about: tuple[list[ExpectationRow], int] | None = None,
) -> ExpectationEvaluation:
    rows, total = about if about is not None else ([], None)
    return ExpectationEvaluation(
        step=step,
        expectation=expectation.text,
        title=expectation.title,
        result=result,
        detail=detail,
        caveat=caveat,
        rows=rows,
        rows_total=total,
    )


# A pass built on such a record is as unconfirmed as a failure: "no refund" may only be late.
EXPECTATION_CAVEAT = "reads a Missing record that may not have arrived yet: replica lag unknown"


def _caveat(read: list[LocationRead]) -> str | None:
    """The caveat an expectation carries when any record it read carries one."""
    return EXPECTATION_CAVEAT if any(r.caveat is not None for r in read) else None


def _all_locations(entity: Entity) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = list(entity.locations.items())
    for location in entity.locations.values():
        found.extend(location.each.items())
    return found


class _Data:
    def __init__(self, reads: dict[str, LocationRead]):
        self._reads = reads
        # Every read an evaluation looked at, so its expectation can carry their caveats.
        self.read: list[LocationRead] = []
        # Rows are matched to their fan-out lookups by identity: the same dicts the
        # evaluator iterates over.
        self._row_of = {
            id(row): (name, index)
            for name, read in reads.items()
            if read.fanout
            for index, row in enumerate(read.rows)
        }

    def rows(self, location: str, *, counting: bool = False) -> list[dict[str, Any]]:
        read = self._reads[location]
        self.read.append(read)
        if read.outcome in _EMPTY and not counting:
            raise Unavailable(
                location,
                _label(read.outcome),
                f"needs {location}, which is {_label(read.outcome)}: if it may be absent, "
                f"start the step with when: exists({location})",
                absent=not unreadable(read),
                not_configured=read.not_configured,
            )
        return _readable(read, location)

    def index_of(self, location: str, row: dict[str, Any]) -> int:
        """The row's place in its location's rows, which is its place in the evidence."""
        return next(i for i, r in enumerate(self._reads[location].rows) if r is row)

    def fanned_out(self, location: str, row: dict[str, Any]) -> list[dict[str, Any]] | None:
        found = self._row_of.get(id(row))
        if found is None or location not in self._reads[found[0]].fanout:
            return None
        parent, index = found
        read = self._reads[parent].fanout[location][index]
        if read is None:
            # A check that could not see every row is skipped, naming the cause and the limit.
            reads = self._reads[parent].fanout[location]
            unchecked = sum(r is None for r in reads)
            raise Unavailable(
                location,
                "not looked up",
                f"skipped: {_counted(unchecked, parent)} not checked "
                f"(max_fanout {len(reads) - unchecked})",
            )
        self.read.append(read)
        if read.outcome in _EMPTY:
            reads = self._reads[parent].fanout[location]
            empty = sum(r is not None and r.outcome is read.outcome for r in reads)
            raise Unavailable(
                location,
                _label(read.outcome),
                f"needs {location}, which is {_label(read.outcome)} for {_counted(empty, parent)}",
                absent=not unreadable(read),
                not_configured=read.not_configured,
            )
        return _readable(read, location)


def _label(outcome: Outcome) -> str:
    return outcome.value.replace("_", " ").capitalize()


def _counted(n: int, location: str) -> str:
    """'1 card', '2 cards': a many location's name, usually plural, counted."""
    plural = location if location.endswith("s") else f"{location}s"
    return f"{n} {plural[:-1] if n == 1 else plural}"


def _readable(read: LocationRead, location: str) -> list[dict[str, Any]]:
    if read.outcome in _UNREADABLE:
        label = _label(read.outcome)
        text = f"{label} ({read.reason})" if read.reason else label
        raise Unavailable(
            location, text, absent=not unreadable(read), not_configured=read.not_configured
        )
    return read.rows


def _detail(node: Node, data: _Data, masked: dict[str, Masked], entity: Entity) -> str:
    """The values a failed expectation compared, with masked values hidden."""
    if isinstance(node, Call) and node.rows is not None:
        return _set_detail(node, data, masked, entity)
    if not isinstance(node, Binary) or node.op in ("and", "or"):
        return "false"
    sides = [
        MASKED if _reads_masked(side, masked) else _show(evaluate(side, data))
        for side in (node.left, node.right)
    ]
    return f"{sides[0]} {node.op} {sides[1]}"


_SHOWN_ROWS = 5


def _set_detail(node: Call, data: _Data, masked: dict[str, Masked], entity: Entity) -> str:
    """Which rows a failed all(), none() or unique() is about, by their first exposed field."""
    assert node.rows is not None  # only set functions reach here
    location = node.rows.location
    if node.name == "unique":
        assert node.rows.field is not None  # unique takes location.field
        repeated = duplicates(matching_rows(node, data), node.rows.field)
        if node.rows.field.lower() in masked.get(location, NOTHING_MASKED):
            return f"{len(repeated)} masked values repeat"
        shown = [f"{value} ({count} times)" for value, count in repeated.items()]
        return "repeated: " + _listed(shown)
    if node.name not in ("all", "none"):
        return "false"
    rows = failing_rows(node, data)
    exposes = entity.locations[location].exposes
    label = next(
        (f for f in exposes if f.lower() not in masked.get(location, NOTHING_MASKED)), None
    )
    if label is None:
        return f"{len(rows)} rows"
    verb = "fails for" if node.name == "all" else "found"
    return f"{verb} {_listed([_show_plain(row.get(label)) for row in rows])}"


def _rows_about(
    node: Node, data: _Data, masked: dict[str, Masked], entity: Entity, hidden: frozenset[str]
) -> tuple[list[ExpectationRow], int] | None:
    """The rows a failed expectation is about: those all() or none() fails for, with the two
    values compared on each, or the rows a failed count counted. None when it is about no rows.

    Every value goes through the same masking as the detail: a masked field shows [masked],
    and a hidden value is masked wherever it appears (#211).
    """
    counted = _counted_rows(node)
    predicate: Node | None = None
    if counted is not None:
        location, rows = counted[0], matching_rows(counted[1], data)
    elif isinstance(node, Call) and node.rows is not None and node.name in ("all", "none"):
        location, rows, predicate = node.rows.location, failing_rows(node, data), node.predicate
    else:
        return None
    if not rows:
        return None
    hides = masked.get(location, NOTHING_MASKED)
    label = next((f for f in entity.locations[location].exposes if f.lower() not in hides), None)
    compared = (
        predicate if isinstance(predicate, Binary) and predicate.op in _COMPARED_OPS else None
    )

    def side(part: Node, row: dict[str, Any]) -> str:
        if _row_reads_masked(part, location, masked):
            return MASKED
        return mask_text(_show_plain(evaluate(part, data, row)), hidden)

    about = [
        ExpectationRow(
            location=location,
            row=data.index_of(location, row),
            label=None if label is None else mask_text(_show_plain(row.get(label)), hidden),
            left=None if compared is None else side(compared.left, row),
            right=None if compared is None else side(compared.right, row),
        )
        for row in rows[:_SHOWN_ROWS]
    ]
    return about, len(rows)


_COMPARED_OPS = ("==", "!=", "<=", ">=", "<", ">")


def _counted_rows(node: Node) -> tuple[str, Call] | None:
    """The location and the count() a failed comparison is about, when one side is a count."""
    if not isinstance(node, Binary) or node.op not in _COMPARED_OPS:
        return None
    counts = [
        (part.rows.location, part)
        for part in (node.left, node.right)
        if isinstance(part, Call) and part.name == "count" and part.rows is not None
    ]
    return counts[0] if len(counts) == 1 else None


def _row_reads_masked(node: Node, location: str, masked: dict[str, Masked]) -> bool:
    """Whether a value read for one row of location comes from a masked field, anywhere in it."""
    if isinstance(node, Ref):
        if len(node.parts) == 1:  # a bare name is the row's own field
            return node.parts[0].lower() in masked.get(location, NOTHING_MASKED)
        return node.parts[1].lower() in masked.get(node.parts[0], NOTHING_MASKED)
    if isinstance(node, Unary):
        return _row_reads_masked(node.operand, location, masked)
    if isinstance(node, Binary):
        return _row_reads_masked(node.left, location, masked) or _row_reads_masked(
            node.right, location, masked
        )
    if isinstance(node, ListOf):
        return any(_row_reads_masked(item, location, masked) for item in node.items)
    return _reads_masked(node, masked)


def _listed(items: list[str]) -> str:
    more = len(items) - _SHOWN_ROWS
    shown = ", ".join(items[:_SHOWN_ROWS])
    return f"{shown} and {more} more" if more > 0 else shown


def _show_plain(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return str(value)


def _reads_masked(node: Node, masked: dict[str, Masked]) -> bool:
    if isinstance(node, Ref) and len(node.parts) > 1:
        return node.parts[1].lower() in masked.get(node.parts[0], NOTHING_MASKED)
    if isinstance(node, Call) and node.rows is not None and node.rows.field is not None:
        return node.rows.field.lower() in masked.get(node.rows.location, NOTHING_MASKED)
    if isinstance(node, Binary):
        return _reads_masked(node.left, masked) or _reads_masked(node.right, masked)
    return False


def _show(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, str):
        return repr(value)
    return str(value)
