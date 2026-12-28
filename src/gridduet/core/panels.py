"""The panels of the GUI that the agent can open. The names are their ids there."""

from typing import TYPE_CHECKING, Literal

PANELS: dict[str, str] = {
    "schematic": "the Overview of Input: single-line diagram of buses and branches, "
    "above key numbers of the inputs. See get_statistics with the source inputs",
    "map": "the same Overview of Input, with the network at its coordinates",
    "components": "a table of all components of one type with their inputs. See "
    "show_table",
    "composites": "the composite types with their parts and math, and a table of the "
    "composites with their parameters. See get_groups, edit_composite",
    "optimization": "the settings of the optimization and its solver, custom "
    "constraints, and the formulation that PyPSA optimizes. See show_optimization",
    "input_statistics": "charts and maps of the inputs, such as demand and capacities, "
    "as the human left them. See show_statistics",
    "overview": "the Overview of Output: the network with its flows and prices, above "
    "totals, supply and demand over time and tables of what is selected, as the human "
    "left it. It can also explain them. See show_overview",
    "statistics": "charts and maps of the results, as the human left them. See "
    "show_statistics",
    "compare": "what differs between two open networks, from the inputs to their "
    "effects, below the network in the colours of the change. There only with two or "
    "more networks. See explain_changes, show_changes",
    "pathway": "how the network develops over its investment periods: capacity, supply "
    "and costs in each, and what changes from one to another and why, below the "
    "network in the colours of the change. There only with two or more periods. See "
    "explain_changes, show_changes",
    "report": "the report about the network and its results. See get_report",
    "agent": "the chat with you, which is always visible",
    "log": "what the human and the agent did",
    "solver": "log of the solver",
    "terminal": "Claude Code in a terminal, for the human only",
    "proposal": "details of your proposed changes, value by value",
}
#: They are empty until there are results.
RESULTS = {"overview", "statistics"}
#: Panels at the bottom.
BOTTOM = {"log", "solver", "terminal"}

Drawing = Literal["map", "schematic"]

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
