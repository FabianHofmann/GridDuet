"""Offer every action as an MCP tool. No logic of its own."""

import json
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import Tool, ToolResult
from mcp.types import TextContent, ToolAnnotations
from pydantic import PrivateAttr
from starlette.concurrency import run_in_threadpool

from gridduet.core import registry
from gridduet.core.grid import ActionError
from gridduet.core.session import Session

INSTRUCTIONS = """\
You and a human work on the same PyPSA network at the same time. The human sees each
of your changes in a GUI. Call get_state first: it shows the network, what is
selected, and what the human did. With `preview` there, your changes are made on a copy
until the human applies them: when they are complete, call propose_changes and end your
turn. Without it, deleting waits until the human confirms it in the GUI, and overwriting
a file always does. You can do everything that the human can do in the GUI: select,
look_at, open_panel, show_overview, show_shapes, show_statistics and show_table control
what they see. One call can change, add, group or delete thousands of components: say
what they have in common with `where`, `all_of` or `for_each_bus`, or give all in one
list. Never do the same for one component after another. Units: MW, MWh, kV, Ohm;
currency per MWh. At a bus with another `unit`, such as t_co2, it is t, t/h and currency
per t instead.
"""


PROPOSED = (
    "Only proposed so far. Call propose_changes when all changes are complete, so that "
    "the human can apply them."
)


class ActionTool(Tool):
    _session: Session = PrivateAttr()
    _action: registry.Action = PrivateAttr()

    @classmethod
    def build(cls, session: Session, action: registry.Action) -> "ActionTool":
        tool = cls(
            name=action.name,
            description=action.description,
            parameters=action.parameters.model_json_schema(),
            annotations=ToolAnnotations(
                read_only_hint=action.read_only,
                destructive_hint=action.confirm is not None,
                open_world_hint=action.uses_web,
            ),
        )
        tool._session = session
        tool._action = action
        return tool

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        try:
            result = await run_in_threadpool(
                registry.call, self._session, self._action.name, arguments, "agent"
            )
        except ActionError as error:
            raise ToolError(str(error)) from error
        texts = [json.dumps(result)]
        if self._action.edits_network and self._session.proposal is not None:
            texts.append(PROPOSED)
        return ToolResult(content=[TextContent(type="text", text=t) for t in texts])


def build_mcp(session: Session) -> FastMCP:
    mcp: FastMCP = FastMCP("GridDuet", instructions=INSTRUCTIONS)
    for action in registry.ACTIONS.values():
        mcp.add_tool(ActionTool.build(session, action))
    return mcp
