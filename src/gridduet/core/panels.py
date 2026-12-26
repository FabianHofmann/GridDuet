"""The panels of the GUI that the agent can open. The names are their ids there."""

from typing import TYPE_CHECKING, Literal

PANELS: dict[str, str] = {
    "schematic": "single-line diagram of buses and branches, without results",
    "map": "buses and branches at their coordinates, without results",
    "table": "the inputs of all components of one type. See show_table",
    "input_statistics": "charts and maps of the inputs, such as demand and capacities, "
    "as the human left them. See show_statistics",
    "composites": "the composite types with their parts and math, and a table of the "
    "composites with their parameters. See get_groups, edit_composite",
    "constraints": "custom constraints, and the formulation that PyPSA optimizes. See "
    "show_constraints",
    "overview": "the network with its flows and prices, above totals, supply and "
    "demand over time and tables of what is selected, as the human left it. See "
    "show_overview",
    "statistics": "charts and maps of the results, as the human left them. See "
    "show_statistics",
    "report": "the report about the network and its results. See get_report",
    "changes": "what differs between two networks, scenarios or periods, from the "
    "inputs to their effects, below the network in the colours of the change. See "
    "explain_changes, show_changes",
    "inspector": "Properties: inputs of what is selected, above the chat",
    "explain": "Results: those of the selection and what drives them, at the time "
    "that the overview shows, above the chat. See explain_result",
    "agent": "the chat with you, which is always visible. This gives it more room if "
    "the pane above is tall",
    "log": "what the human and the agent did",
    "solver": "log of the solver",
    "terminal": "Claude Code in a terminal, for the human only",
    "proposal": "details of your proposed changes, value by value",
}
#: They are empty until there are results.
RESULTS = {"overview", "statistics", "explain"}
#: Panels at the bottom, and in the pane above the chat. Both places have a size.
SIZED = {"log", "solver", "terminal", "inspector", "explain"}

Drawing = Literal["map", "schematic"]

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
