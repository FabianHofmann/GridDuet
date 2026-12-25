"""The panels of the GUI that the agent can open. The names are their ids there."""

from typing import TYPE_CHECKING, Literal

PANELS: dict[str, str] = {
    "schematic": "single-line diagram of buses and branches, without results",
    "map": "buses and branches at their coordinates, without results",
    "table": "the inputs of all components of one type. See show_table",
    "composites": "the composite types with their parts and math, and a table of the "
    "composites with their parameters. See get_groups, edit_composite",
    "constraints": "custom constraints, and the formulation that PyPSA optimizes. See "
    "show_constraints",
    "overview": "totals and the results of each carrier, or of each component if you "
    "give a `type` that has some, such as Bus, Line or Generator",
    "dispatch": "the network with its flows and prices, above a chart of supply, "
    "demand and price over time, as the human left it. See show_dispatch",
    "statistics": "charts and maps, as the human left them. See show_statistics",
    "inspector": "Properties: inputs and results of the selected component. It covers "
    "the chat",
    "agent": "the chat with you",
    "log": "what the human and the agent did",
    "solver": "log of the solver",
    "terminal": "Claude Code in a terminal, for the human only",
    "proposal": "details of your proposed changes, value by value",
}
#: They are empty until there are results.
RESULTS = {"overview", "dispatch", "statistics"}
#: Panels at the bottom, which have a size.
BOTTOM = {"log", "solver", "terminal"}

Drawing = Literal["map", "schematic"]

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
