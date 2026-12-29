"""Let Pi (https://pi.dev) run the chat instead of Claude Code.

Pi uses local models, and those of the providers that the human has signed in to there.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from gridduet.core.grid import Json

EXTENSION = Path(__file__).with_name("pi_extension.js")
PROVIDER = "gridduet-local"
USUAL_CONTEXT = 32_000
"""Of a local model, as long as its server does not say it."""


@dataclass(frozen=True)
class Pi:
    command: Sequence[str]
    config: Path
    """The MCP configuration with all tools."""
    small_config: Path
    folder: Path
    """Where Pi keeps what belongs to local models."""


def list_command(pi: Pi) -> list[str]:
    """Without the extensions of the human, which could do anything."""
    return [*pi.command, "--list-models", "--no-extensions", "--offline"]


def read_models(output: str) -> list[str]:
    """`provider/model` of each that has a sign-in or a key, from a table."""
    rows = [line.split() for line in output.splitlines()]
    heads = [i for i, row in enumerate(rows) if row[:2] == ["provider", "model"]]
    if not heads:
        return []
    return [f"{row[0]}/{row[1]}" for row in rows[heads[0] + 1 :] if len(row) > 2]


def pi_command(pi: Pi, prompt: str, session: str, model: str) -> list[str]:
    """Pi with only the PyPSA tools, and without files of the workspace.

    The message comes through the standard input, where `@path` does not put a file into
    it.
    """
    return [
        *pi.command,
        "--print",
        *("--mode", "json"),
        "--no-extensions",
        *("--extension", str(EXTENSION)),
        "--no-builtin-tools",
        *("--tools", "mcp__pypsa__*"),
        "--no-skills",
        "--no-prompt-templates",
        "--no-context-files",
        "--no-approve",
        "--offline",
        *("--session-id", session),
        *("--system-prompt", prompt),
        *(["--model", model] if model else []),
    ]


def pi_environment(
    pi: Pi, few_tools: bool, environment: Mapping[str, str]
) -> dict[str, str]:
    setup = {"mcp": str(pi.small_config if few_tools else pi.config)}
    return {**environment, "GRIDDUET_PI": json.dumps(setup)}


def for_local_model(
    pi: Pi, address: str, model: str, context: int | None, environment: dict[str, str]
) -> dict[str, str]:
    """With a folder of its own, Pi has no sign-ins that could reach the server."""
    window = context or USUAL_CONTEXT
    setup = json.loads(environment["GRIDDUET_PI"])
    setup["local"] = {
        "name": PROVIDER,
        "config": {
            "baseUrl": f"{address}/v1",
            "api": "openai-completions",
            "apiKey": "local",
            "models": [
                {
                    "id": model,
                    "name": model,
                    "reasoning": False,
                    "input": ["text"],
                    "cost": dict.fromkeys(
                        ("input", "output", "cacheRead", "cacheWrite"), 0
                    ),
                    "contextWindow": window,
                    "maxTokens": window // 4,
                }
            ],
        },
    }
    pi.folder.mkdir(mode=0o700, exist_ok=True)
    # Pi sums up what was said before the model forgets it. Its usual numbers are for
    # models that read much more at once.
    compaction = {"reserveTokens": window // 4, "keepRecentTokens": window // 4}
    (pi.folder / "settings.json").write_text(json.dumps({"compaction": compaction}))
    return environment | {
        "GRIDDUET_PI": json.dumps(setup),
        "PI_CODING_AGENT_DIR": str(pi.folder),
    }


class Translator:
    """Turns the events of Pi into those of Claude Code, which the chat reads."""

    def __init__(self, session: str) -> None:
        self.session = session
        self.problem: str | None = None

    def read(self, event: Json) -> Iterator[Json]:
        kind = event.get("type")
        if kind == "message_update":
            yield from self._read_part(event["assistantMessageEvent"])
        elif kind == "message_end" and event["message"].get("role") == "assistant":
            message = event["message"]
            has_failed = message.get("stopReason") == "error"
            self.problem = (
                message.get("errorMessage") or "The model could not answer."
                if has_failed
                else None
            )
        elif kind == "auto_retry_start":
            yield {"type": "system", "subtype": "api_retry"}
        elif kind == "tool_execution_start":
            block = {
                "type": "tool_use",
                "id": event["toolCallId"],
                "name": event["toolName"],
                "input": event.get("args"),
            }
            yield self._say(block)
        elif kind == "tool_execution_end":
            result = {
                "type": "tool_result",
                "tool_use_id": event["toolCallId"],
                "is_error": event.get("isError", False),
            }
            yield {"type": "user", "message": {"content": [result]}}
        elif kind == "agent_settled":
            # Pi tries again by itself, so only the last failure counts.
            failed = self.problem is not None
            yield {"type": "result", "is_error": failed, "result": self.problem}

    def _read_part(self, part: Json) -> Iterator[Json]:
        kind = part["type"]
        if kind.endswith("_start"):
            yield {"type": "stream_event", "event": {"type": "content_block_start"}}
        elif kind == "text_delta":
            delta = {"type": "text_delta", "text": part["delta"]}
            event = {"type": "content_block_delta", "delta": delta}
            yield {"type": "stream_event", "event": event}
        elif kind == "text_end":
            yield self._say({"type": "text", "text": part["content"]})

    def _say(self, block: Json) -> Json:
        return {
            "type": "assistant",
            "session_id": self.session,
            "message": {"content": [block]},
        }
