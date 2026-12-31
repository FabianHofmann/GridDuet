"""Let Pi (https://pi.dev) run the chat instead of Claude Code.

Pi uses local models, and those of the providers that the human has signed in to there.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from gridduet.core.grid import Json
from gridduet.transport.local import without_proxy

EXTENSION = Path(__file__).with_name("pi_extension.js")
PROVIDER = "gridduet-local"
SHORTEN = "/gridduet-shorten"
"""As a message, it makes Pi sum up the conversation, see `pi_extension.js`."""
WINDOW = "gridduet-window"
"""How `pi_extension.js` tells what the model can read at once."""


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


def read_models(output: str) -> dict[str, str]:
    """`provider/model` of each that has a sign-in or a key, and its provider."""
    rows = [line.split() for line in output.splitlines()]
    heads = [i for i, row in enumerate(rows) if row[:2] == ["provider", "model"]]
    if not heads:
        return {}
    return {
        f"{row[0]}/{row[1]}": row[0] for row in rows[heads[0] + 1 :] if len(row) > 2
    }


def pi_command(
    pi: Pi,
    prompt: str,
    session: str,
    provider: str = "",
    model: str = "",
    local: bool = False,
) -> list[str]:
    """Pi with only the PyPSA tools, and without files of the workspace.

    The message comes through the standard input, where `@path` does not put a file into
    it.
    """
    # With the provider apart, Pi does not look for the model at another one.
    name = model.removeprefix(f"{provider}/")
    return [
        *pi.command,
        # Of its own, so that no sign-in of the human can reach a local server.
        *(["--agent-dir", str(pi.folder)] if local else []),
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
        *(["--provider", provider, "--model", name] if model else []),
    ]


def pi_environment(
    pi: Pi, few_tools: bool, environment: Mapping[str, str]
) -> dict[str, str]:
    setup = {"mcp": str(pi.small_config if few_tools else pi.config)}
    return {
        **environment,
        **without_proxy(environment),
        "GRIDDUET_PI": json.dumps(setup),
    }


def for_local_model(
    pi: Pi, address: str, model: str, window: int, environment: dict[str, str]
) -> dict[str, str]:
    """`window` is how many tokens the model reads at once."""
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
    compaction = {"reserveTokens": window // 8, "keepRecentTokens": window // 8}
    (pi.folder / "settings.json").write_text(json.dumps({"compaction": compaction}))
    return environment | {"GRIDDUET_PI": json.dumps(setup)}


class Translator:
    """Turns the events of Pi into those of Claude Code, which the chat reads."""

    def __init__(self, session: str) -> None:
        self.session = session
        self.problem: str | None = None
        self.text: tuple[int, str] | None = None
        """The part of the message that is being written, with its number."""

    def read(self, event: Json) -> Iterator[Json]:
        kind = event.get("type")
        if kind == "message_update":
            yield from self._read_part(event["assistantMessageEvent"])
        elif kind == "message_end" and event["message"].get("role") == "assistant":
            message = event["message"]
            reason = message.get("stopReason")
            self.problem = None
            if reason == "error":
                self.problem = message.get("errorMessage") or "The model has failed."
            elif reason == "length":
                self.problem = "The answer is cut off, because the model has no room."
            # Pi may try again, and then this part stands above the whole answer.
            is_whole = self.problem is None and reason != "aborted"
            yield from self._close("" if is_whole else " …")
            if usage := message.get("usage"):
                yield from self._count(usage)
        elif kind == "entry_appended" and event["entry"].get("customType") == WINDOW:
            yield {"type": "window", "tokens": event["entry"]["data"]["tokens"]}
        elif kind == "compaction_start":
            yield {"type": "system", "subtype": "status", "status": "compacting"}
        elif kind == "compaction_end":
            yield from self._shorten(event)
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

    def _count(self, usage: Json) -> Iterator[Json]:
        names = {
            "input": "input_tokens",
            "cacheRead": "cache_read_input_tokens",
            "cacheWrite": "cache_creation_input_tokens",
        }
        counted = {name: usage.get(each) for each, name in names.items()}
        event = {"type": "message_start", "message": {"usage": counted}}
        yield {"type": "stream_event", "event": event}

    def _shorten(self, event: Json) -> Iterator[Json]:
        by_hand = event.get("reason") == "manual"
        told: Json = {"type": "system"}
        if event.get("result"):
            trigger = {"trigger": "manual" if by_hand else "auto"}
            yield told | {"subtype": "compact_boundary", "compact_metadata": trigger}
        elif not event.get("aborted"):
            problem = str(event.get("errorMessage") or "")
            yield told | {
                "subtype": "status",
                "compact_result": "failed",
                "compact_error": problem.removeprefix("Compaction failed: "),
            }
        if by_hand:
            # Nothing else comes after it.
            yield {"type": "result", "is_error": False}

    def _read_part(self, part: Json) -> Iterator[Json]:
        kind, number = part["type"], part.get("contentIndex", 0)
        start = {"type": "stream_event", "event": {"type": "content_block_start"}}
        if kind == "text_start":
            yield from self._close()
            self.text = number, ""
            yield start
        elif kind.endswith("_start") and self.text is None:
            yield start
        elif kind == "text_delta" and self.text and self.text[0] == number:
            self.text = number, self.text[1] + part["delta"]
            delta = {"type": "text_delta", "text": part["delta"]}
            event = {"type": "content_block_delta", "delta": delta}
            yield {"type": "stream_event", "event": event}
        # It also comes for text that broke off, which only the end of the message says.
        elif kind == "text_end" and self.text and self.text[0] == number:
            self.text = number, part["content"]

    def _close(self, mark: str = "") -> Iterator[Json]:
        if self.text is not None and self.text[1]:
            yield self._say({"type": "text", "text": self.text[1] + mark})
        self.text = None

    def _say(self, block: Json) -> Json:
        return {
            "type": "assistant",
            "session_id": self.session,
            "message": {"content": [block]},
        }
