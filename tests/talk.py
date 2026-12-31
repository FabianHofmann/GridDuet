"""Talk with the agent in the tests, as the page does."""

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any


class Talk:
    def __init__(self, socket: Any) -> None:
        self.socket = socket
        self.entries: dict[int, Any] = {}
        self.working = False
        self.conversation = 0
        self.can_retry = False
        self.readiness: str | None = None
        self.models: list[str] = []
        self.context: Any = None

    def tell(self, **message: Any) -> None:
        self.socket.send(json.dumps(message))

    def until(self, reached: Callable[["Talk"], Any]) -> None:
        deadline = time.monotonic() + 40
        while not reached(self):
            assert time.monotonic() < deadline, self.entries
            update = json.loads(self.socket.recv(40))
            if update["conversation"] != self.conversation:
                self.entries = {}
            self.conversation = update["conversation"]
            self.working = update["working"]
            self.can_retry = update["can_retry"]
            self.readiness = update["readiness"]
            self.models = update["models"]
            self.context = update["context"]
            self.entries |= {entry["id"]: entry for entry in update["entries"]}

    def ask(self, text: str) -> list[tuple[str, str]]:
        known = len(self.entries)
        self.tell(send=text)
        self.until(lambda talk: len(talk.entries) > known + 1 and not talk.working)
        return self.texts()[known + 1 :]

    def texts(self) -> list[tuple[str, str]]:
        return [(e["kind"], e["text"]) for e in self.entries.values()]


@contextmanager
def talking(server: Any) -> Iterator[Talk]:
    with server.websocket("/ws/chat") as socket:
        talk = Talk(socket)
        talk.until(lambda talk: talk.conversation)
        yield talk
