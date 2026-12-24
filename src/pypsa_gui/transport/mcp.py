"""Offer every action as an MCP tool. No logic of its own."""

import json
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import Tool, ToolResult
from mcp.types import ToolAnnotations
from pydantic import PrivateAttr
from starlette.concurrency import run_in_threadpool

from pypsa_gui.core import registry
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

INSTRUCTIONS = """\
You and a human work on the same PyPSA network at the same time. The human sees each
of your changes in a GUI at once. Call get_state first: it shows the network, what is
selected, and what the human did. Deleting and overwriting wait until the human
confirms them in the GUI. Units: MW, MWh, kV, Ohm; currency per MWh.
"""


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
                open_world_hint=False,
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
        return ToolResult(content=json.dumps(result))


def build_mcp(session: Session) -> FastMCP:
    mcp: FastMCP = FastMCP("PyPSA GUI", instructions=INSTRUCTIONS)
    for action in registry.ACTIONS.values():
        mcp.add_tool(ActionTool.build(session, action))
    return mcp
