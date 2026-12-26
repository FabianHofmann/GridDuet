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
    "constraints": "custom constraints, and the formulation that PyPSA optimizes. See "
    "show_constraints",
    "input_statistics": "charts and maps of the inputs, such as demand and capacities, "
    "as the human left them. See show_statistics",
    "overview": "the Overview of Output: the network with its flows and prices, above "
    "totals, supply and demand over time and tables of what is selected, as the human "
    "left it. See show_overview",
    "statistics": "charts and maps of the results, as the human left them. See "
    "show_statistics",
    "changes": "what differs between two networks, scenarios or periods, from the "
    "inputs to their effects, below the network in the colours of the change. See "
    "explain_changes, show_changes",
    "report": "the report about the network and its results. See get_report",
    "inspector": "Properties: inputs of what is selected, below the chat",
    "explain": "Results: those of the selection and what drives them, at the time "
    "that the overview shows, below the chat. See explain_result",
    "agent": "the chat with you, which is always visible. This gives it more room if "
    "the pane below is tall",
    "log": "what the human and the agent did",
    "solver": "log of the solver",
    "terminal": "Claude Code in a terminal, for the human only",
    "proposal": "details of your proposed changes, value by value",
}
#: They are empty until there are results.
RESULTS = {"overview", "statistics", "explain"}
#: Panels at the bottom, and in the pane below the chat. Both places have a size.
SIZED = {"log", "solver", "terminal", "inspector", "explain"}

Drawing = Literal["map", "schematic"]

if TYPE_CHECKING:
    PanelName = str
else:
    PanelName = Literal[tuple(PANELS)]
