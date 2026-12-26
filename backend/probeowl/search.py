# Author: @SaadZarook
"""Global search (#38): names and titles in the loaded configuration, imported tables and columns,
and runs by id or subject. Read-only, and never anything a run read.

What it matches is fixed here, field by field. It never looks at a lookup's SQL, a runbook step's
text, evidence, location results, expectation values, or a connector's host, URL, login or
keychain name. A run is found by its id, or by its subject or identifier as stored, and nothing
masked is matched or shown: a PII identifier is stored as [masked], which matches nothing, and
the subject of an entity whose root key is PII is neither matched nor shown. Only identifiers
that aren't PII match by a prefix of 4 or more characters; otherwise a run matches exactly.

Names, titles, labels and roles are matched loosely (#286): spacing and punctuation are ignored,
the words may come in any order, and a longer word may be one letter out. Runs never are. A near
match on a stored subject would let someone find a value by guessing around it, so a run is
matched by what was typed, as it was typed.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, Engine, func, or_, select

from probeowl.catalog.review import build_review
from probeowl.engine.masking import MASKED
from probeowl.errors import RequestError, unknown_application
from probeowl.model.check import LoadedApplication
from probeowl.model.schema import SchemaSnapshot
from probeowl.model.search import SearchGroup, SearchItem, SearchKind, SearchResults
from probeowl.store.schemas import latest_snapshots
from probeowl.store.tables import LOCAL_WORKSPACE, runs

MAX_QUERY = 128
MIN_PREFIX = 4  # a run id or an identifier that isn't PII matches from this many characters
MIN_TYPO = 5  # a word this long may be one letter out; a shorter one is too easily another word
ANY_ORDER, TYPO = 5, 6  # ranks after the five a name, a title or a label gives as typed
_WORD = re.compile(r"[^\W_]+")  # letters and digits: spaces, hyphens and underscores part words
RUN_CANDIDATES = 200  # the newest rows the store gives before the PII rules apply
KIND_TITLES = {"inspect": "Inspect", "validate": "Validate", "health": "Health"}


@dataclass(frozen=True)
class _RunRow:
    """The run columns search reads, and no other: never its results or evidence."""

    id: str
    application: str
    entity: str
    identifier: str
    identifier_value: str
    subject: str | None
    status: str
    probe: str
    started_at: datetime


@dataclass(frozen=True)
class _Match:
    rank: int
    key: str
    item: SearchItem


@dataclass(frozen=True)
class _Query:
    """What was typed, as each rule reads it."""

    typed: str  # case-folded and nothing else: all that a run is matched by
    words: tuple[str, ...]
    squeezed: str  # its words run together, so top up, top-up and topup are one


def _query(text: str) -> _Query:
    typed = text.casefold()
    words = tuple(_WORD.findall(typed))
    return _Query(typed, words, "".join(words))


def _squeezed(text: str) -> str:
    return "".join(_WORD.findall(text))


def _starts(text: str, q: _Query) -> bool:
    return text.startswith(q.typed) or (q.squeezed != "" and _squeezed(text).startswith(q.squeezed))


def _holds(text: str, q: _Query) -> bool:
    return q.typed in text or (q.squeezed != "" and q.squeezed in _squeezed(text))


def _one_letter_out(a: str, b: str) -> bool:
    """One letter wrong, missing or extra, or two next to each other swapped."""
    if len(a) == len(b):
        at = [i for i in range(len(a)) if a[i] != b[i]]
        swapped = (
            len(at) == 2 and at[1] == at[0] + 1 and a[at[0]] == b[at[1]] and a[at[1]] == b[at[0]]
        )
        return len(at) == 1 or swapped
    short, long = sorted((a, b), key=len)
    if len(long) - len(short) != 1:
        return False
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _rank(q: _Query, name: str, title: str = "", also: Iterable[str] = ()) -> int | None:
    """Prefix before substring, the name before the title, then words in any order, then a typo.

    None when nothing matches. also: a runbook's symptoms, a table's label, a column's roles.
    """
    name, title = name.casefold(), title.casefold()
    others = [other.casefold() for other in also]
    if _starts(name, q):
        return 0
    if _starts(title, q):
        return 1
    if _holds(name, q):
        return 2
    if _holds(title, q):
        return 3
    if any(_holds(other, q) for other in others):
        return 4
    if not q.words:
        return None
    texts = [name, title, *others]
    squeezed = [_squeezed(text) for text in texts]
    missing = [word for word in q.words if not any(word in text for text in squeezed)]
    if not missing:
        return ANY_ORDER
    words = {word for text in texts for word in _WORD.findall(text)}
    if all(
        len(word) >= MIN_TYPO and any(_one_letter_out(word, other) for other in words)
        for word in missing
    ):
        return TYPO
    return None


def search(
    applications: dict[str, LoadedApplication],
    store: Engine,
    q: str,
    application: str | None = None,
    limit: int = 8,
    workspace_id: str = LOCAL_WORKSPACE,
) -> SearchResults:
    """The groups that match q, each best first and cut at limit, in SearchKind's order."""
    query = q.strip()
    if not 1 <= len(query) <= MAX_QUERY:
        raise RequestError(
            f"give 1 to {MAX_QUERY} characters to search for", {"q": "1 to 128 characters"}
        )
    if application is not None and application not in applications:
        raise unknown_application(application, applications)
    scope = [applications[application]] if application else list(applications.values())
    typed = _query(query)
    found: dict[SearchKind, list[_Match]] = {kind: [] for kind in SearchKind}
    for app in scope:
        for kind, matches in _configuration(app, typed):
            found[kind].extend(matches)
    with store.connect() as conn:
        for app in scope:
            snapshots = latest_snapshots(conn, workspace_id, app.application.application)
            for kind, matches in _tables_and_columns(app, snapshots, typed):
                found[kind].extend(matches)
        groups = [_group(kind, matches, limit) for kind, matches in found.items() if matches]
        run_group = _runs(conn, workspace_id, scope, typed.typed, limit)
    if run_group is not None:
        groups.append(run_group)
    return SearchResults(query=query, groups=groups)


def _group(kind: SearchKind, matches: list[_Match], limit: int) -> SearchGroup:
    best = sorted((m for m in matches if m.rank < TYPO), key=lambda m: (m.rank, m.key))
    if len(best) < limit:
        # A match that needed a typo is given only when the others leave room.
        best += sorted((m for m in matches if m.rank == TYPO), key=lambda m: m.key)
    return SearchGroup(
        kind=kind, items=[m.item for m in best[:limit]], more=max(0, len(best) - limit)
    )


def _configuration(app: LoadedApplication, q: _Query) -> Iterable[tuple[SearchKind, list[_Match]]]:
    name = app.application.application
    title = app.application.title
    yield (
        SearchKind.APPLICATION,
        _one(
            _rank(q, name, title),
            SearchItem(
                kind=SearchKind.APPLICATION,
                application=None,
                id=name,
                title=title,
                detail=app.application.owner,
            ),
        ),
    )
    entities, locations = [], []
    for entity in app.entities.values():
        entities += _one(
            _rank(q, entity.entity, entity.title),
            SearchItem(
                kind=SearchKind.ENTITY,
                application=name,
                id=entity.entity,
                title=entity.title or entity.entity,
                detail=entity.root_key,
            ),
        )
        for location_name, location in entity.locations.items():
            locations += _one(
                _rank(q, location_name, location.title),
                SearchItem(
                    kind=SearchKind.LOCATION,
                    application=name,
                    id=f"{entity.entity}.{location_name}",
                    title=location.title or location_name,
                    detail=f"{entity.entity} · {location.using}",
                ),
            )
    yield SearchKind.ENTITY, entities
    yield SearchKind.LOCATION, locations
    yield (
        SearchKind.PROBE,
        [
            match
            for probe in app.probes.values()
            for match in _one(
                _rank(q, probe.probe, probe.title),
                SearchItem(
                    kind=SearchKind.PROBE,
                    application=name,
                    id=probe.probe,
                    title=probe.title or probe.probe,
                    detail=f"{KIND_TITLES.get(probe.kind, probe.kind)} · {probe.entity}",
                ),
            )
        ],
    )
    yield (
        SearchKind.CONNECTOR,
        [
            match
            for connector in app.connectors.values()
            for match in _one(
                _rank(q, connector.connector),
                SearchItem(
                    kind=SearchKind.CONNECTOR,
                    application=name,
                    id=connector.connector,
                    title=connector.connector,
                    detail=f"{connector.type} · {', '.join(connector.environments)}",
                ),
            )
        ],
    )
    yield (
        SearchKind.RUNBOOK,
        [
            match
            for runbook in app.runbooks.values()
            for match in _one(
                # Its symptoms too: ledger.missing is found by "ledger missing" or "missing".
                _rank(q, runbook.runbook, runbook.title, _symptoms(runbook.applies_to.when)),
                SearchItem(
                    kind=SearchKind.RUNBOOK,
                    application=name,
                    id=runbook.runbook,
                    title=runbook.title,
                    detail=runbook.applies_to.entity,
                ),
            )
        ],
    )


def _symptoms(when: list[str]) -> list[str]:
    return [
        f"{location} {outcome.replace('_', ' ')}"
        for location, _, outcome in (w.partition(".") for w in when)
    ]


def _tables_and_columns(
    app: LoadedApplication, snapshots: list[SchemaSnapshot], q: _Query
) -> Iterable[tuple[SearchKind, list[_Match]]]:
    name = app.application.application
    review = build_review(app, snapshots)
    roles = {
        (entry.connector, entry.table.lower(), column.lower()): [str(r) for r in marked.roles]
        for entry in (app.catalog.tables if app.catalog else [])
        for column, marked in entry.columns.items()
    }
    tables = []
    for table in review.tables:
        if table.label is not None:
            labels = [str(table.label)]
        elif table.suggestion is not None:
            labels = [str(table.suggestion.label), "suggested"]
        else:
            labels = []
        tables += _one(
            # By its label too, confirmed or suggested; "suggested" is a mark, not a label.
            _rank(q, table.table, also=labels[:1]),
            SearchItem(
                kind=SearchKind.TABLE,
                application=name,
                id=f"{table.connector}.{table.table}",
                title=table.table,
                detail=table.connector,
                labels=labels,
            ),
        )
    yield SearchKind.TABLE, tables
    seen: set[tuple[str, str, str]] = set()
    columns = []
    for snapshot in snapshots:
        for imported in snapshot.tables:
            for column in imported.columns:
                key = (snapshot.connector, imported.table.lower(), column.name.lower())
                if key in seen:  # the same column imported in another environment
                    continue
                seen.add(key)
                columns += _one(
                    _rank(q, column.name, also=roles.get(key, [])),
                    SearchItem(
                        kind=SearchKind.COLUMN,
                        application=name,
                        id=f"{snapshot.connector}.{imported.table}.{column.name}",
                        title=column.name,
                        detail=f"{imported.table} · {column.type}",
                        labels=roles.get(key, []),
                    ),
                )
    yield SearchKind.COLUMN, columns


def _one(rank: int | None, item: SearchItem) -> list[_Match]:
    return [] if rank is None else [_Match(rank, item.id.casefold(), item)]


def _runs(
    conn: Connection, workspace_id: str, scope: list[LoadedApplication], q: str, limit: int
) -> SearchGroup | None:
    """Runs by id, subject or identifier, newest first, under the PII rules above."""
    r = runs.c
    names = [app.application.application for app in scope]
    exact = [func.lower(r.subject) == q, func.lower(r.identifier_value) == q]
    prefix = []
    if len(q) >= MIN_PREFIX:
        pattern = _escaped(q) + "%"
        prefix = [
            func.lower(column).like(pattern, escape="\\")
            for column in (r.id, r.subject, r.identifier_value)
        ]
    rows = [_RunRow(*row) for row in conn.execute(
        select(
            r.id, r.application, r.entity, r.identifier, r.identifier_value, r.subject,
            r.status, r.probe, r.started_at,
        )
        .where(r.workspace_id == workspace_id, r.application.in_(names))
        .where(or_(*exact, *prefix))
        .order_by(r.started_at.desc(), r.id.desc())
        .limit(RUN_CANDIDATES)
    ).all()]  # fmt: skip
    apps = {app.application.application: app for app in scope}
    matched = [row for row in rows if _run_matches(row, q, apps.get(row.application))]
    if not matched:
        return None
    return SearchGroup(
        kind=SearchKind.RUN,
        items=[_run_item(row, apps.get(row.application)) for row in matched[:limit]],
        more=max(0, len(matched) - limit),
    )


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _root_is_pii(app: LoadedApplication | None, entity: str) -> bool:
    # An entity no longer loaded: its subject is treated as PII, the safe way.
    found = app.entities.get(entity) if app else None
    return found is None or found.identifiers[found.root_key].pii


def _identifier_is_pii(app: LoadedApplication | None, entity: str, identifier: str) -> bool:
    found = app.entities.get(entity) if app else None
    known = found.identifiers.get(identifier) if found else None
    return known is None or known.pii


def _run_matches(row: _RunRow, q: str, app: LoadedApplication | None) -> bool:
    run_id, subject, value = row.id, row.subject, row.identifier_value
    entity, identifier = row.entity, row.identifier
    if len(q) >= MIN_PREFIX and run_id.casefold().startswith(q):
        return True
    shown: list[tuple[str, Callable[[], bool]]] = []
    if subject:
        shown.append((subject, lambda: _root_is_pii(app, entity)))
    if value and value != MASKED:
        shown.append((value, lambda: _identifier_is_pii(app, entity, identifier)))
    for text, is_pii in shown:
        if is_pii():
            continue  # never matched: neither whole nor by part
        folded = text.casefold()
        if folded == q or (len(q) >= MIN_PREFIX and folded.startswith(q)):
            return True
    return False


def _run_item(row: _RunRow, app: LoadedApplication | None) -> SearchItem:
    subject = row.subject
    if subject and _root_is_pii(app, row.entity):
        subject = MASKED
    probe = app.probes.get(row.probe) if app else None
    return SearchItem(
        kind=SearchKind.RUN,
        application=row.application,
        id=row.id,
        title=subject or row.identifier_value,
        detail=" · ".join(
            [
                str(row.status).capitalize(),
                row.started_at.strftime("%d %b %H:%M"),
                probe.probe if probe else row.probe,
            ]
        ),
    )
