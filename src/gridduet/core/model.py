"""Which model answers in the chat: the one of Claude Code, or a local one."""

import contextlib
import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

from gridduet.core.grid import ActionError

OLLAMA = "http://localhost:11434"


@dataclass(frozen=True)
class Choice:
    """What the human has chosen. It outlives the app, see `save`."""

    local: bool = False
    address: str = OLLAMA
    model: str = ""
    """Of the local ones. Empty takes the first of the server that can chat."""
    few_tools: bool = True
    """Give a local model a few tools, and the others only when it looks for them."""


class ModelInfo(TypedDict):
    local: bool
    """Whether a local model answers in the chat, instead of Claude."""
    address: str
    model: str
    few_tools: bool
    available: list[str]
    """The models that the server at `address` has, as long as `local` is true."""
    problem: str | None
    """Why the local model cannot answer."""


@dataclass
class ChatModel:
    choice: Choice = field(default_factory=Choice)
    available: list[str] = field(default_factory=list)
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
        return self.choice.model or self.picked

    def choose(self, choice: Choice) -> None:
        if (choice.address, choice.local) != (self.choice.address, self.choice.local):
            self.available, self.picked = [], ""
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

    def info(self) -> ModelInfo:
        return {
            "local": self.choice.local,
            "address": self.choice.address,
            "model": self.name,
            "few_tools": self.choice.few_tools,
            "available": self.available,
            "problem": self.problem,
        }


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
        if types == [type(value) for value in asdict(Choice()).values()]:
            model.choice = replace(kept, address=clean_address(kept.address))
    return model
