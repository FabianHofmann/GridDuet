"""The panels of the GUI that the agent can open. The names are their ids there."""

from typing import TYPE_CHECKING, Literal

PANELS: dict[str, str] = {
    "schematic": "single-line diagram of buses and branches, without results",
    "map": "buses and branches at their coordinates, without results",
    "table": "the inputs of all components of one `type`, like a spreadsheet",
    "overview": "totals and the results of each carrier, or of each component if you "
    "give a `type` that has some, such as Bus, Line or Generator",
    "dispatch": "the network with its flows and prices, above a chart of supply, "
    "demand and price over time, optionally at one `bus`",
    "statistics": "charts and maps of any statistic, chosen by the human",
    "solver": "log of the solver",
    "log": "what the human and the agent did",
}
#: They are empty until there are results.
RESULTS = {"overview", "dispatch", "statistics"}

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
