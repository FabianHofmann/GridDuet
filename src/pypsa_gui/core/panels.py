"""The panels of the GUI that the agent can open. The names are their ids there."""

from typing import TYPE_CHECKING, Literal

PANELS: dict[str, str] = {
    "schematic": "single-line diagram of buses and branches",
    "map": "buses and branches at their coordinates",
    "table": "all components of one `type`, like a spreadsheet",
    "analysis": "charts and maps of any statistic of the results, chosen by the human",
    "results": "energy, capacity, cost and revenue of each carrier",
    "dispatch": "chart of supply, demand and price over time, optionally at one `bus`",
    "details": "result numbers of each component",
    "solver": "log of the solver",
    "log": "what the human and the agent did",
}

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
