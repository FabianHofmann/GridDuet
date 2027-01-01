"""What a block of a report shows. Each kind has only some of the fields."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from gridduet.core.parts import Cases
from gridduet.core.refs import GroupRef, Shown
from gridduet.features.results.actions import Lines, LinesBy, Most, RelativeTo, Second
from gridduet.features.results.changes.actions import OneCase
from gridduet.features.results.metrics import Metric

MOST_TEXT = 50_000
ID = r"^[A-Za-z0-9_-]{1,40}$"

Kind = Literal[
    "section", "text", "setup", "numbers", "chart", "explanation", "comparison"
]
KINDS = {
    "section": "a numbered heading, only with `title` and `level`. What follows "
    "belongs to it, up to the next one",
    "text": "Markdown in `text`. A `title` of its own has no number, for example "
    "Abstract",
    "setup": "the inputs: time, demand, technologies and limits",
    "numbers": "costs, prices and demand of the results",
    "chart": "a numbered figure or table of a statistic, with the arguments of "
    "show_statistics. `title` and `text` are its caption",
    "explanation": "what drives a result, as explain_result says it",
    "comparison": "what differs between two scenarios, periods, runs or open networks, "
    "and why, as explain_changes says it. With another network or a run it stays as it "
    "is now, until you `renew` it",
}
ReportChart = Literal[
    "bars", "runs", "years", "time", "duration", "days", "map", "sankey", "table"
]


class BlockContent(BaseModel):
    """What a block shows. Each kind has only some of these."""

    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(max_length=300)] = ""
    level: Annotated[
        Literal[1, 2] | None,
        Field(description="Only for a section: 2 for a part of the one above it"),
    ] = None
    text: Annotated[
        str,
        Field(
            max_length=MOST_TEXT,
            description="Of another kind: a note below it. `[@id]` becomes the number "
            "of a figure, table or section, such as Figure 3",
        ),
    ] = ""
    components: Annotated[
        list[Shown] | None,
        Field(
            description="For numbers, chart and explanation: only these, by default "
            "the whole network"
        ),
    ] = None
    snapshot: Annotated[
        Annotated[int, Field(ge=0)] | Literal["highest_price"] | None,
        Field(
            description="For explanation: number of a snapshot, or highest_price for "
            "the one where each run has it. By default the whole period"
        ),
    ] = None
    metric: Annotated[
        Metric | None, Field(description="For chart, and needed there")
    ] = None
    chart: ReportChart = "bars"
    group_by: str | None = None
    split_by: Annotated[
        str | None, Field(description="Only for bars, table and map")
    ] = None
    where: Annotated[
        dict[str, list[str]] | None,
        Field(
            description="As in get_analysis. Name one `bus_carrier` for energy, "
            "because different ones are added up"
        ),
    ] = None
    cases: Annotated[
        Cases | None,
        Field(
            description="For chart. By default the scenario and period shown now. With "
            "`networks`, also a single other one, or `runs` it keeps its numbers, "
            "because these may be gone later, until you `renew` it. The chart `runs` "
            "takes all of them by default, and `years` all networks with a year"
        ),
    ] = None
    in_groups: Annotated[
        list[GroupRef] | None,
        Field(description="For chart, as in get_analysis with several networks"),
    ] = None
    per: RelativeTo = None
    most: Most = None
    lines: Lines = None
    lines_by: LinesBy = None
    second: Second = None
    part: Annotated[
        str | None, Field(description="Only for days, as in show_statistics")
    ] = None
    width: Annotated[
        Literal["half"] | None,
        Field(
            description="half: two that follow each other stand side by side. Maps "
            "of the same metric that do so have the same scales and area"
        ),
    ] = None
    before: Annotated[
        OneCase | None,
        Field(description="For comparison. The defaults are those of explain_changes"),
    ] = None
    after: OneCase | None = None


class NewBlock(BlockContent):
    id: Annotated[
        str | None,
        Field(
            pattern=ID,
            description="A short name of your choice, to refer to it in a text",
        ),
    ] = None
    kind: Kind = Field(
        description="; ".join(f"{kind}: {text}" for kind, text in KINDS.items())
    )


class BlockChange(BlockContent):
    """What is not given stays."""

    id: str
