"""Which model answers in the chat: the one of Claude Code, or a local one."""

import contextlib
import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal, TypedDict, get_args
from urllib.parse import urlsplit

from gridduet.core.grid import ActionError

Agent = Literal["claude_code", "pi"]
OLLAMA = "http://localhost:11434"


@dataclass(frozen=True)
class Choice:
    """What the human has chosen. It outlives the app, see `save`."""

    agent: Agent = "claude_code"
    """The program that runs the chat. Claude Code has Claude, and Pi the models of many
    providers. Both can use a local model."""
    local: bool = False
    address: str = OLLAMA
    model: str = ""
    """Of the local ones. Empty takes the first of the server that can chat."""
    pi_model: str = ""
    """`provider/model` of Pi without `local`. Empty takes the usual one of Pi."""
    pi_provider: str = ""
    """That of `pi_model`. Both names may have slashes, so nobody can split them."""
    few_tools: bool = True
    """Give a local model a few tools, and the others only when it looks for them."""


class ModelState(TypedDict):
    agent: Agent
    """The program that runs the chat."""
    local: bool
    """Whether a local model answers in the chat, instead of one of a provider."""
    address: str
    model: str
    few_tools: bool
    problem: str | None
    """Why the local model cannot answer."""


class ModelInfo(ModelState):
    available: list[str]
    """The models to choose from: those of the local server, or of Pi. Empty for Claude,
    and until the chat has looked, a few seconds after a choice. Can be long."""


class ChatContext(TypedDict):
    """How much the model has to read for each of its steps in the chat: the
    instructions, the tools and the conversation."""

    tokens: int | None
    """Of the last step, as the model has counted them. None if it did not, or not yet
    since the conversation was shortened."""
    limit: int | None
    """What it can read at once. None if nobody has said it."""
    shortened: bool
    """No step has counted them since then."""


Clearing = Literal["all", "keep summary"]


@dataclass
class ChatModel:
    choice: Choice = field(default_factory=Choice)
    available: list[str] = field(default_factory=list)
    providers: dict[str, str] = field(default_factory=dict)
    """Of each model that Pi has listed."""
    picked: str = ""
    """The one that answers if nobody has chosen one. It stays while the server has it,
    also if there are newer ones."""
    problem: str | None = None
    version: int = 0
    """Rises with each choice, also with the same one, to look at the server again."""
    file: Path | None = None

    @property
    def name(self) -> str:
        """Empty if nobody has chosen one and none was found."""
        if not self.choice.local and self.choice.agent == "pi":
            return self.choice.pi_model
        return self.choice.model or self.picked

    def choose(self, choice: Choice) -> None:
        if source(choice) != source(self.choice):
            self.available, self.providers, self.picked = [], {}, ""
        self.choice = choice
        self.problem = None
        self.version += 1
        if self.file is not None:
            save(choice, self.file)

    def found(self, available: list[str]) -> None:
        self.available = available
        # A server that is down for a moment still has it later.
        if available and self.picked not in available:
            can_chat = (
                a for a in available if not is_cloud(a) and "embed" not in a.lower()
            )
            self.picked = next(can_chat, "")

    def state(self) -> ModelState:
        """Without the models, because the agent reads this again and again."""
        return {
            "agent": self.choice.agent,
            "local": self.choice.local,
            "address": self.choice.address,
            "model": self.name,
            "few_tools": self.choice.few_tools,
            "problem": self.problem,
        }

    def info(self) -> ModelInfo:
        return {**self.state(), "available": self.available}


def source(choice: Choice) -> str:
    """Where the models come from."""
    return choice.address if choice.local else choice.agent


def is_cloud(model: str) -> bool:
    """Ollama lists these beside the local ones, but runs them on its own servers."""
    return re.search(r"[:-]\s*cloud\s*$", model, re.IGNORECASE) is not None


def clean_address(text: str) -> str:
    """The base of the address, as Claude Code wants it."""
    address = text.strip().rstrip("/").removesuffix("/v1").rstrip("/")
    try:
        parts = urlsplit(address)
        is_valid = parts.scheme in {"http", "https"} and bool(parts.hostname)
        _ = parts.port
    except ValueError:
        is_valid = False
    if not is_valid or parts.username or parts.query or parts.fragment:
        raise ActionError(
            f"'{text}' is not the address of a server. Write it like {OLLAMA}."
        )
    return address


def default_file() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "gridduet" / "model.json"


def save(choice: Choice, file: Path) -> None:
    # Without it, the choice only ends with the app.
    with contextlib.suppress(OSError):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(asdict(choice), indent=2))


def load(file: Path) -> ChatModel:
    """The last choice. A file that nobody can read counts as none."""
    model = ChatModel(file=file)
    with contextlib.suppress(OSError, ValueError, TypeError, ActionError):
        kept = replace(Choice(), **json.loads(file.read_text()))
        types = [type(value) for value in asdict(kept).values()]
        usual = [type(value) for value in asdict(Choice()).values()]
        if types == usual and kept.agent in get_args(Agent):
            model.choice = replace(kept, address=clean_address(kept.address))
    return model
