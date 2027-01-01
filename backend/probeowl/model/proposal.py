# Author: @SaadZarook
"""Probe by example: the checks proposed from a few healthy records (docs/v0.4.md)."""

from enum import StrEnum

from pydantic import Field

from probeowl.model.common import Name, ProbeOwlModel
from probeowl.model.rule import RuleNode

MIN_EXAMPLES = 2
MAX_EXAMPLES = 3


class ProposeChecks(ProbeOwlModel):
    """The finished runs of healthy records to propose checks from."""

    entity: Name
    runs: list[str] = Field(
        min_length=MIN_EXAMPLES,
        max_length=MAX_EXAMPLES,
        description="2 or 3 finished runs of this entity, in one environment.",
    )


class ProposalKind(StrEnum):
    """What a proposal says, in order of preference."""

    SAME_ACROSS_SYSTEMS = "same_across_systems"
    COUNT = "count"
    ONE_OF = "one_of"


class NotProposedReason(StrEnum):
    """Why nothing is proposed about a location or a field."""

    PII = "pii"
    EXPECTED_TO_VARY = "expected_to_vary"
    NOT_FOUND_IN_EVERY_EXAMPLE = "not_found_in_every_example"
    ONE_RECORD_ONLY = "one_record_only"


class ExampleNotRead(ProbeOwlModel):
    """Why an example was not read: the lookup that failed, as its run stored it."""

    location: Name
    title: str = Field(description="That location's title.")
    reason: str = Field(description="The fixed reason the run stored, never a value it read.")


class ExampleRead(ProbeOwlModel):
    """One example as its run read it."""

    run: str
    subject: str | None = Field(description="As the run has it: [masked] when the key is PII.")
    found: int = Field(ge=0, description="Locations Found.")
    locations: int = Field(ge=0, description="Locations the run read.")
    not_read: ExampleNotRead | None = Field(
        default=None,
        description=(
            "Set when a lookup of this example failed: nothing is proposed from it. "
            "Null when it was read."
        ),
    )


class ProposalValue(ProbeOwlModel):
    """What a proposal read in one example. Never a masked value: a masked field makes none."""

    run: str
    value: str


class Proposal(ProbeOwlModel):
    """One check that holds for the examples, with what it read in each."""

    kind: ProposalKind
    rule: str = Field(description="As format writes it.")
    tree: RuleNode
    sentence: str | None = Field(description="Null when no sentence covers the rule.")
    held_for: list[str] = Field(description="The runs it held for.")
    holds_for_all: bool = Field(description="Only these are pre-ticked.")
    values: list[ProposalValue] = Field(description="What it read in each example.")


class NotProposed(ProbeOwlModel):
    """A location or field nothing is proposed about. A field is named, never its value."""

    location: Name
    field: str | None = Field(description="Null when it is about the whole location.")
    reason: NotProposedReason


class Proposals(ProbeOwlModel):
    """The checks proposed from the examples, and what was left out."""

    examples: list[ExampleRead]
    proposals: list[Proposal] = Field(
        description="In order of preference: across systems, counts, one of a few values."
    )
    not_proposed: list[NotProposed]
