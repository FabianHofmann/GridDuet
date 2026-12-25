import asyncio
import json
import re
import time
from typing import Any

import httpx
import pytest
from fastmcp.exceptions import ToolError
from websockets.exceptions import ConnectionClosed, InvalidStatus

from pypsa_gui.core.registry import ACTIONS

BUS = {"type": "Bus", "name": "Bremen", "values": {"x": 8.8, "y": 53.08}}


def payload(result: Any) -> Any:
    return json.loads(result.content[0].text)


def test_http_and_mcp_offer_the_same_actions(server: Any) -> None:
    async def list_tools() -> list[Any]:
        async with server.agent() as agent:
            return await agent.list_tools()

    tools = asyncio.run(list_tools())
    # Without exception: the agent can do whatever the human can do in the GUI.
    assert {t.name for t in tools} == set(ACTIONS)
    for tool in tools:
        schema = ACTIONS[tool.name].parameters.model_json_schema()
        assert tool.input_schema["properties"].keys() == schema["properties"].keys()
        assert tool.input_schema.get("required") == schema.get("required")


def test_mcp_change_reaches_the_websocket(server: Any) -> None:
    async def create() -> None:
        async with server.agent() as agent:
            await agent.call_tool("create_components", {"components": [BUS]})
            with pytest.raises(ToolError, match="already exists"):
                await agent.call_tool("create_components", {"components": [BUS]})

    with server.websocket("/ws/events") as events:
        before = json.loads(events.recv(10))
        asyncio.run(create())
        after = json.loads(events.recv(10))
    assert after["state_id"] != before["state_id"]
    assert after["network"]["counts"]["Bus"] == before["network"]["counts"]["Bus"] + 1
    assert after["log"][0]["actor"] == "agent"


def test_state_outlives_the_mcp_connection(server: Any) -> None:
    async def select() -> None:
        async with server.agent() as agent:
            ref = {"type": "Bus", "name": "Berlin"}
            await agent.call_tool("select", {"components": [ref]})

    async def read() -> Any:
        async with server.agent() as agent:
            return payload(await agent.call_tool("get_state", {}))

    asyncio.run(select())
    assert asyncio.run(read())["selection"] == [{"type": "Bus", "name": "Berlin"}]


def test_only_the_human_can_confirm(server: Any) -> None:
    async def delete() -> Any:
        async with server.agent() as agent:
            items = [{"type": "Load", "name": "Berlin load"}]
            result = await agent.call_tool("delete_components", {"components": items})
            return payload(result)

    pending = asyncio.run(delete())
    path = f"/api/confirmations/{pending['confirmation_id']}"
    agent_auth = {"Authorization": f"Bearer {server.access.agent_token}"}
    assert server.post(path, {"approve": True}, **agent_auth).status_code == 401
    assert "Berlin load" in server.session.network.loads.index
    assert server.post(path, {"approve": True}).status_code == 200
    assert "Berlin load" not in server.session.network.loads.index


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 200),
        ({"Authorization": "Bearer wrong"}, 401),
        ({"Authorization": ""}, 401),
        ({"Origin": "https://evil.example"}, 403),
        ({"Origin": "null"}, 403),
        ({"Host": "evil.example"}, 403),
    ],
)
def test_http_access(server: Any, headers: dict[str, str], status: int) -> None:
    assert server.post("/api/actions/get_state", {}, **headers).status_code == status


@pytest.mark.parametrize(
    ("headers", "status"),
    [({}, 401), ({"Origin": "https://evil.example"}, 403)],
)
def test_mcp_access(server: Any, headers: dict[str, str], status: int) -> None:
    response = httpx.post(f"{server.url}/mcp/", json={}, headers=headers)
    assert response.status_code == status
    human = {"Authorization": f"Bearer {server.access.human_token}"}
    assert httpx.post(f"{server.url}/mcp/", json={}, headers=human).status_code == 401


@pytest.mark.parametrize("path", ["/ws/events", "/ws/terminal"])
@pytest.mark.parametrize(
    "changes",
    [
        {"origin": "https://evil.example"},
        {"origin": None},
        {"subprotocols": ["pypsa-gui", "wrong"]},
        {"subprotocols": None},
    ],
)
def test_websocket_access(server: Any, path: str, changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidStatus), server.websocket(path, **changes):
        pass


def read_until(terminal: Any, text: str) -> str:
    output = ""
    deadline = time.monotonic() + 10
    while text not in output:
        assert time.monotonic() < deadline, output
        output += terminal.recv(10).decode()
    return output


def test_terminal_is_a_real_tty_without_the_human_token(server: Any) -> None:
    with server.websocket("/ws/terminal") as terminal:
        terminal.send(json.dumps({"resize": [33, 101]}))
        terminal.send(json.dumps({"input": "tty; stty size; env; echo do''ne\n"}))
        output = read_until(terminal, "done")
        assert re.search("/dev/(pts/|ttys)[0-9]", output)
        assert "33 101" in output
        assert server.access.human_token not in output
        terminal.send(json.dumps({"input": "exit\n"}))
        with pytest.raises(ConnectionClosed):
            while True:
                terminal.recv(10)
