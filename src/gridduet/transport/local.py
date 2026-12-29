"""Let Claude Code use a local model instead of Claude.

Ollama, LM Studio and llama.cpp answer in the format of Claude's API. Anthropic does not
support this, so a new version of Claude Code can break it.
"""

import ipaddress
import json
from collections.abc import Mapping
from urllib.parse import urlsplit

import httpx

SECONDS_TO_LOOK = 4
PLENTY = 64_000
"""Tokens that a model should read at once to have all tools and a conversation."""
ENOUGH = 16_000
"""The same with few tools."""


def is_here(address: str) -> bool:
    host = urlsplit(address).hostname or ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


async def ask(address: str, path: str) -> object:
    # A proxy cannot reach this computer.
    use_proxy = not is_here(address)
    async with httpx.AsyncClient(timeout=SECONDS_TO_LOOK, trust_env=use_proxy) as http:
        response = await http.get(f"{address}{path}")
    response.raise_for_status()
    return response.json()


def texts(answer: object, list_name: str, key: str) -> list[str]:
    found = answer.get(list_name) if isinstance(answer, dict) else None
    return [
        each[key]
        for each in (found if isinstance(found, list) else [])
        if isinstance(each, dict) and isinstance(each.get(key), str)
    ]


async def list_models(address: str) -> tuple[list[str], str | None]:
    """The models of the server, or why there are none."""
    try:
        models = texts(await ask(address, "/v1/models"), "data", "id")
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        return [], f"The server at {address} refuses to list its models ({code})."
    except (httpx.HTTPError, httpx.InvalidURL):
        return [], f"No model server answers at {address}. Is it running?"
    except ValueError:
        return [], f"What answers at {address} is no model server."
    if not models:
        return [], f"The server at {address} has no model yet. Download one there."
    return models, None


def is_same(one: str, other: str) -> bool:
    """Ollama leaves out `latest`."""
    return one.removesuffix(":latest") == other.removesuffix(":latest")


async def read_context(address: str, model: str) -> int | None:
    """How many tokens the model reads at once. Only Ollama says it, once it runs."""
    try:
        answer = await ask(address, "/api/ps")
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None
    running = answer.get("models") if isinstance(answer, dict) else None
    for each in running if isinstance(running, list) else []:
        if isinstance(each, dict) and is_same(str(each.get("name")), model):
            length = each.get("context_length")
            return length if isinstance(length, int) else None
    return None


def without_proxy(address: str, environment: Mapping[str, str]) -> dict[str, str]:
    """What to add to an environment, because a proxy cannot reach this computer."""
    if not is_here(address):
        return {}
    names = ("NO_PROXY", "no_proxy")
    old = next((environment[name] for name in names if environment.get(name)), "")
    here = ",".join(filter(None, [old, "localhost,127.0.0.1,::1"]))
    return dict.fromkeys(names, here)


def local_command(
    address: str, model: str, environment: Mapping[str, str]
) -> tuple[list[str], dict[str, str]]:
    """The options and the environment that Claude Code needs for a local model.

    The sign-in and the keys of the human must not reach that server.
    """
    kept = {
        name: value
        for name, value in environment.items()
        if not name.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_", "CLAUDE_CODE_OAUTH_"))
    }
    changes = {
        "ANTHROPIC_BASE_URL": address,
        "ANTHROPIC_AUTH_TOKEN": "local",
        "ANTHROPIC_API_KEY": "",
        "ANTHROPIC_CUSTOM_HEADERS": "",
        # Claude Code does small tasks with another model, which the server lacks.
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "CLAUDE_CODE_USE_BEDROCK": "",
        "CLAUDE_CODE_USE_VERTEX": "",
        "CLAUDE_CODE_USE_FOUNDRY": "",
        "CLAUDE_CODE_USE_MANTLE": "",
        "CLAUDE_CODE_USE_ANTHROPIC_AWS": "",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    changes |= without_proxy(address, kept)
    options = [
        f"--model={model}",
        # The settings of the human can name another provider, or a program for keys.
        "--setting-sources=",
        # These win over a login shell, and over settings that still apply.
        f"--settings={json.dumps({'env': changes, 'apiKeyHelper': ''})}",
    ]
    return options, kept | changes
