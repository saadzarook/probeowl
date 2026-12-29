# Author: @SaadZarook
"""The sample picker: an entity's newest root keys, to choose a sample from (docs/v0.4.md)."""

from pydantic import Field

from probeowl.model.common import FieldName, Name, ProbeOwlModel
from probeowl.model.run import Evidence, InvestigationRecord

MAX_RECENT = 10


class ListRecentSubjects(ProbeOwlModel):
    """Ask for an entity's newest root keys in one environment."""

    environment: Name
    investigation: InvestigationRecord = Field(
        description="Reason always; reference too when the environment is Production."
    )
    draft: str | None = Field(
        default=None,
        min_length=1,
        description="The entity's YAML as edited in the graph, when it is not saved yet.",
    )


class RecentSubjects(ProbeOwlModel):
    """Recent root keys: candidates to choose from, never shown to be healthy."""

    subjects: list[str] = Field(
        max_length=MAX_RECENT,
        description="At most 10 root keys, newest first. No other column is read.",
    )
    ordered_by: FieldName = Field(
        description="The column it ordered by: the root table's time column, else the root key."
    )
    window: str | None = Field(
        default=None,
        description=(
            "How far back it looked, such as 7d, when the root table is a Transaction, Log or "
            "Audit table. None: the whole table, by its index."
        ),
    )
    evidence: Evidence = Field(
        description="The exact query sent, its parameters, its guards and its row cap."
    )
