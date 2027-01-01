"""Offer every action as an MCP tool, all at once or most of them on request."""

import json
import math
from difflib import get_close_matches
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import Tool, ToolResult
from mcp.types import TextContent, ToolAnnotations
from pydantic import PrivateAttr
from starlette.concurrency import run_in_threadpool

from gridduet.core import registry
from gridduet.core.grid import ActionError, Json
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
list. Never do the same for one component after another. Answers leave out what is
empty or null. Units: MW, MWh, kV, Ohm;
currency per MWh. At a bus with another `unit`, such as t_co2, it is t, t/h and currency
per t instead.
"""

FEW = """\

You have only the tools for everyday work at once. find_tools lists the others: get the
arguments of one there first, then call it with use_tool. Never say that you cannot do
something before you have looked at that list.
"""
EVERYDAY = (
    "get_state",
    "get_components",
    "create_components",
    "update_components",
    "select",
    "show_overview",
    "open_panel",
    "optimize",
    "get_statistics",
    "explain_result",
    "propose_changes",
)
"""What a local model gets at once. Each one costs memory in every turn."""
AT_ONCE = {*EVERYDAY, "change_many", "get_analysis", "show_statistics"}
"""What Claude Code gives to Claude at once. Of the others, Claude sees only the names
until it needs one, because all of them together are longer than most conversations."""
FIND, USE = "find_tools", "use_tool"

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
            meta={"anthropic/alwaysLoad": True} if action.name in AT_ONCE else None,
            description=action.description,
            parameters=parameters_of(action),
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
        return await run_action(self._session, self._action, arguments)


async def run_action(
    session: Session, action: registry.Action, arguments: Json
) -> ToolResult:
    try:
        result = await run_in_threadpool(
            registry.call, session, action.name, arguments, "agent"
        )
    except ActionError as error:
        raise ToolError(str(error)) from error
    if action.tell and not is_waiting(result):
        with session.lock:
            result = action.tell(session, result)
    texts = [write(result)]
    if action.edits_network and session.proposal is not None:
        texts.append(PROPOSED)
    return ToolResult(content=[TextContent(type="text", text=t) for t in texts])


def is_waiting(result: Any) -> bool:
    return isinstance(result, dict) and "confirmation_id" in result


EXACT = {"values", "before", "after", "stages", "key", "kind"}
"""Here, null is an input that is not set, a constraint that is taken away, or all kinds
of a view, and an empty name is one, too."""
DIGITS = 12
"""More of them are only noise, such as 0.30000000000000004."""


def write(answer: Any) -> str:
    """As JSON with as few tokens as possible. What is empty is left out."""
    return json.dumps(lean(answer), ensure_ascii=False, separators=(",", ":"))


def lean(answer: Any) -> Any:
    if isinstance(answer, dict):
        return {
            key: exact(value) if key in EXACT else lean(value)
            for key, value in answer.items()
            if key in EXACT or not (value is None or value in ("", [], {}))
        }
    if isinstance(answer, list):
        return [lean(each) for each in answer]
    return round_off(answer)


def exact(answer: Any) -> Any:
    if isinstance(answer, dict):
        return {key: exact(value) for key, value in answer.items()}
    if isinstance(answer, list):
        return [exact(each) for each in answer]
    return round_off(answer)


def round_off(value: Any) -> Any:
    if not isinstance(value, float) or not math.isfinite(value):
        return value
    value = float(f"{value:.{DIGITS}g}")
    return int(value) if value.is_integer() and abs(value) < 1e15 else value


def is_choice(schema: Json) -> bool:
    return schema.keys() in ({"type", "enum"}, {"type", "const"})


LONG_LIST = 100
"""Characters. A shorter list of choices stays where it is, which is easier to read."""


def shorten(schema: Any, is_names: bool = False) -> Any:
    """Leave out of a JSON schema what a model does not need to write arguments."""
    if isinstance(schema, list):
        return [shorten(each) for each in schema]
    if not isinstance(schema, dict):
        return schema
    if is_names:
        return {name: shorten(each) for name, each in schema.items()}
    short = {
        key: value
        if key in {"default", "enum", "const"}
        else shorten(value, key in {"properties", "$defs"})
        for key, value in schema.items()
        if key != "title"
        and (key, value) != ("default", None)
        and not (key == "additionalProperties" and isinstance(value, bool))
    }
    null = {"type": "null"}
    # Where null is not the default, it says something, such as "show everything".
    if null in short.get("anyOf", []) and schema.get("default", null) is None:
        others = [each for each in short.pop("anyOf") if each != null]
        short = (others[0] if len(others) == 1 else {"anyOf": others}) | short
    options = short.get("anyOf", [])
    if options and all(o.get("type") == "string" and is_choice(o) for o in options):
        del short["anyOf"]
        names = [name for o in options for name in o.get("enum", [o.get("const")])]
        short = {"type": "string", "enum": names} | short
    return short


def share_choices(schema: Json) -> Json:
    """Write long lists of choices only once, such as the metrics of a map with two."""
    lists: dict[str, int] = {}

    def count(part: Any) -> None:
        if isinstance(part, dict):
            if is_list(part):
                text = json.dumps(part["enum"])
                lists[text] = lists.get(text, 0) + 1
            part = list(part.values())
        if isinstance(part, list):
            for each in part:
                count(each)

    count(schema)
    often = [text for text, n in lists.items() if n > 1 and len(text) > LONG_LIST]
    names = {text: f"Choice{i}" for i, text in enumerate(often, 1)}

    def refer(part: Any) -> Any:
        if isinstance(part, list):
            return [refer(each) for each in part]
        if not isinstance(part, dict):
            return part
        name = names.get(json.dumps(part["enum"])) if is_list(part) else None
        if name is None:
            return {key: refer(each) for key, each in part.items()}
        others = {k: v for k, v in part.items() if k not in {"enum", "type"}}
        return {"$ref": f"#/$defs/{name}"} | others

    if not names:
        return schema
    shared = {
        name: {"type": "string", "enum": json.loads(text)}
        for text, name in names.items()
    }
    return refer(schema) | {"$defs": refer(schema.get("$defs", {})) | shared}


def is_list(part: Json) -> bool:
    return isinstance(part.get("enum"), list) and part.get("type") == "string"


def parameters_of(action: registry.Action) -> Json:
    return share_choices(shorten(action.parameters.model_json_schema()))


def first_line(action: registry.Action) -> str:
    return action.description.partition("\n\n")[0].replace("\n", " ")


def find_action(name: str) -> registry.Action:
    action = registry.ACTIONS.get(name.removeprefix("mcp__pypsa__"))
    if action is None:
        close = get_close_matches(name, registry.ACTIONS, 3, 0.4)
        hint = f" Do you mean {' or '.join(close)}?" if close else ""
        raise ToolError(f"There is no tool '{name}'.{hint}")
    return action


def read_arguments(arguments: Json | str) -> Json:
    """Small models often write the arguments as a text."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError as error:
            raise ToolError(f"`arguments` is no valid JSON: {error}") from error
    if not isinstance(arguments, dict):
        raise ToolError("`arguments` must be an object with the arguments by name.")
    return arguments


def build_mcp(session: Session) -> FastMCP:
    mcp: FastMCP = FastMCP("GridDuet", instructions=INSTRUCTIONS)
    for action in registry.ACTIONS.values():
        mcp.add_tool(ActionTool.build(session, action))
    return mcp


def build_small_mcp(session: Session) -> FastMCP:
    """The same actions for a model with little memory: all of them, but most only once
    it looks for them."""
    mcp: FastMCP = FastMCP("GridDuet", instructions=INSTRUCTIONS + FEW)
    for name in EVERYDAY:
        tool = ActionTool.build(session, registry.ACTIONS[name])
        mcp.add_tool(tool)

    async def find_tools(names: list[str]) -> str:
        found = [find_action(name) for name in names]
        return write(
            [
                {
                    "name": each.name,
                    "description": each.description,
                    "arguments": parameters_of(each),
                }
                for each in found
            ]
        )

    async def use_tool(name: str, arguments: Json | str | None = None) -> ToolResult:
        action = find_action(name)
        try:
            return await run_action(session, action, read_arguments(arguments or {}))
        except ToolError as error:
            hint = f"The arguments of {action.name} are in {FIND}."
            raise ToolError(f"{error} {hint}") from error

    others = [a for a in registry.ACTIONS.values() if a.name not in EVERYDAY]
    listed = "\n".join(f"- {each.name}: {first_line(each)}" for each in others)
    mcp.tool(
        find_tools,
        name=FIND,
        description="Get the description and the arguments of more tools, by their "
        f"names. Then call them with {USE}. These are all of them:\n{listed}",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    mcp.tool(
        use_tool,
        name=USE,
        description=f"Call a tool that {FIND} lists, with its `name` and `arguments`.",
    )
    return mcp
