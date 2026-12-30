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
    "optimization": "the settings of the optimization and its solver, the "
    "sensitivity to one input, the workflow of several stages, custom "
    "constraints, and the formulation that PyPSA optimizes. See show_optimization",
    "input_statistics": "charts and maps of the inputs, such as demand and capacities, "
    "as the human left them. See show_statistics",
    "overview": "the Overview of Output: the network with its flows and prices, above "
    "totals, supply and demand over time and tables of what is selected, as the human "
    "left it. It can also explain them, and show what changes between two cases. See "
    "show_overview, show_changes",
    "statistics": "charts and maps of the results, as the human left them. See "
    "show_statistics",
    "report": "the report about the network and its results. See get_report",
    "cases": "the panel on the left with the open networks, the runs of a "
    "sensitivity or workflow, scenarios and periods. "
    "They are always at its top. See show_cases",
    "groups": "the same panel, with the energy carriers, technologies and other groups "
    "below the cases. See get_groups, select",
    "component_lists": "the same panel, with the components by type and the composites "
    "below the cases. For their values, see components",
    "agent": "the panel on the right with the chat with you, which goes on while it is "
    "folded",
    "help": "a window with a short guide for the human and all keys. For what you can "
    "do yourself, see your tools",
    "log": "what the human and the agent did",
    "solver": "log of the solver",
    "terminal": "Claude Code in a terminal, for the human only",
    "proposal": "details of your proposed changes, value by value",
}
#: They are empty until there are results.
RESULTS = {"overview", "statistics"}
#: Panels at the bottom.
BOTTOM = {"log", "solver", "terminal"}
#: They draw the network above the numbers.
DRAWN = {"map", "schematic", "overview"}
#: What the numbers in a panel come from, see `Content` in `registry.py`.
CONTENT: dict[str, Literal["inputs", "compared inputs", "results", "compared results"]]
CONTENT = {
    "schematic": "inputs",
    "map": "inputs",
    "components": "inputs",
    "input_statistics": "compared inputs",
    "overview": "results",
    "statistics": "compared results",
}
#: What the panel on the left shows.
LEFT = {"cases", "groups", "component_lists"}

#: The panel on the right.
RIGHT = {"agent"}
#: Panels that can be folded.
FOLDED = BOTTOM | LEFT | RIGHT

Drawing = Literal["map", "schematic"]

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
