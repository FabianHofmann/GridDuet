"""One window that talks with the agent: sound in, sound out, and the chat between."""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Iterator
from typing import Any, TypedDict

import numpy as np
from starlette.websockets import WebSocket, WebSocketDisconnect

from pypsa_gui.transport.chat import Chat
from pypsa_gui.transport.voice.speech import (
    MODELS,
    SPEAKS_AT,
    VOICES,
    Samples,
    Speech,
    Status,
)
from pypsa_gui.transport.voice.spoken import Reader, guess_language

HEARD = """\
The human said this by voice. Speech recognition may have misheard: match names to \
those in the network, and if a number or a name seems odd, ask before you change \
something. """
SPOKEN = """\
The human hears your answer. Answer in one to three short sentences, without lists, \
tables or headings, and with numbers as the language writes them. Show more in the \
views of the GUI. """
TAKEN_OVER = 4001
"""Closes the connection of a window when another one starts to talk."""
FILLERS = {"", "mm", "hm", "hmm", "mhm", "mmhmm", "uh", "um", "ah", "äh", "ähm", "öh"}
STOP = {"stop", "stopp", "halt"}
SPEEDS = (0.7, 1.6)

log = logging.getLogger(__name__)


class VoiceUpdate(TypedDict):
    status: Status
    problem: str | None
    progress: float
    """Of the download, from 0 to 1."""
    megabytes: int
    """What the download has."""
    sample_rate: int
    """Of the sound that follows in binary messages."""
    hearing: bool
    """Someone talks."""
    hushed: int
    """Rises when all sound that was sent before should stop."""
    recognizing: bool
    held: str | None
    """What was said while the agent worked. It gets it afterwards."""


class Voice:
    def __init__(self, websocket: WebSocket, chat: Chat, speech: Speech) -> None:
        self.websocket = websocket
        self.chat = chat
        self.speech = speech
        self.read_aloud = True
        self.voice = VOICES[0]
        self.speed = 1.0
        self.language = "na"
        self.hearing = False
        self.hushed = 0
        self.sent: VoiceUpdate | None = None
        self.sending = asyncio.Lock()
        self.recognizing = False
        self.held: list[str] = []
        self.sound: asyncio.Queue[bytes] = asyncio.Queue()
        self.said: asyncio.Queue[Samples] = asyncio.Queue()
        self.changed = asyncio.Event()
        self.chat_changed = asyncio.Event()
        self.conversation = 0
        self.stopped = False
        self.readers: dict[int, Reader] = {}
        self.silent: set[int] = set()
        """Entries of the chat that are not spoken, or not any more."""

    def state(self) -> VoiceUpdate:
        return {
            "status": self.speech.status,
            "problem": self.speech.problem,
            "progress": self.speech.progress,
            "megabytes": round(sum(model.size for model in MODELS) / 1e6),
            "sample_rate": SPEAKS_AT,
            "hearing": self.hearing,
            "hushed": self.hushed,
            "recognizing": self.recognizing,
            "held": " ".join(self.held) or None,
        }

    async def send_state(self) -> None:
        async with self.sending:
            state = self.state()
            if state != self.sent:
                self.sent = state
                await self.websocket.send_json(state)

    async def push(self) -> None:
        while True:
            self.changed.clear()
            await self.send_state()
            await self.changed.wait()

    async def listen(self) -> None:
        while True:
            message = await self.websocket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            if message.get("bytes"):
                self.sound.put_nowait(message["bytes"])
            elif message.get("text"):
                self.take(json.loads(message["text"]))

    def take(self, message: Any) -> None:
        if "download" in message:
            self.speech.prepare()
        if "read_aloud" in message:
            self.read_aloud = bool(message["read_aloud"])
            if not self.read_aloud:
                self.hush()
        if message.get("voice") in VOICES:
            self.voice = message["voice"]
        if "speed" in message:
            self.speed = min(max(float(message["speed"]), SPEEDS[0]), SPEEDS[1])

    async def hear(self) -> None:
        """Find out when someone talks, and what belongs together."""
        detector = None
        while True:
            sound = await self.sound.get()
            if self.speech.status != "ready":
                continue
            detector = detector or self.speech.detector()
            # An odd byte cannot belong to a sample.
            samples = np.frombuffer(sound[: len(sound) // 2 * 2], "<i2") / 32768
            detector.feed(samples.astype(np.float32))
            if detector.talking != self.hearing:
                self.hearing = detector.talking
                if self.hearing:
                    self.hush()
                else:
                    self.chat_changed.set()
                self.changed.set()
            for said in detector.take():
                self.said.put_nowait(said)

    async def understand(self) -> None:
        while True:
            said = await self.said.get()
            self.recognizing = True
            self.changed.set()
            try:
                text = await asyncio.to_thread(self.speech.recognize, said)
            except Exception:
                log.exception("Cannot recognize what was said")
                continue
            finally:
                self.recognizing = False
                self.changed.set()
            self.answer(text)

    def answer(self, text: str) -> None:
        word = re.sub(r"[\W_]", "", text.lower())
        if word in FILLERS:
            return
        if word in STOP:
            self.held = []
            self.hush()
            self.chat.stop()
            return
        self.language = guess_language(text)
        self.held.append(text)
        self.pass_on()

    def pass_on(self) -> None:
        if self.held and not self.chat.working:
            text, self.held = " ".join(self.held), []
            self.chat.send(text, HEARD + (SPOKEN if self.read_aloud else ""))
        self.changed.set()

    def hush(self) -> None:
        """Speak nothing more of what the agent has written so far."""
        self.silent |= {entry["id"] for entry in self.chat.entries}
        self.hushed += 1
        self.changed.set()

    def follow_chat(self) -> None:
        """Notice a new conversation, or that the human has stopped the agent."""
        if self.chat.conversation != self.conversation:
            self.conversation = self.chat.conversation
            self.readers, self.silent = {}, set()
            self.held = []
            self.hush()
        if self.chat.stopping and not self.stopped:
            self.hush()
        self.stopped = self.chat.stopping

    def next_sentence(self) -> tuple[int, str, str] | None:
        if self.hearing:
            return None
        for entry in self.chat.entries:
            id_ = entry["id"]
            if entry["kind"] not in {"agent", "error"} or id_ in self.silent:
                continue
            if not self.read_aloud:
                self.silent.add(id_)
                continue
            reader = self.readers.setdefault(id_, Reader(self.language))
            ended = not self.chat.is_writing(entry)
            found = next(self.read(reader, entry["text"], ended), None)
            if found:
                return id_, *found
            if ended:
                self.silent.add(id_)
        return None

    def read(self, reader: Reader, text: str, ended: bool) -> Iterator[tuple[str, str]]:
        try:
            yield from reader.sentences(text, ended)
        except Exception:
            log.exception("Cannot read a sentence")
            reader.read = len(text)

    async def speak(self) -> None:
        """Speak the answers sentence by sentence, while the rest is being written."""
        while True:
            self.chat_changed.clear()
            self.follow_chat()
            self.pass_on()
            while self.speech.status == "ready" and (found := self.next_sentence()):
                _, text, language = found
                before = self.hushed
                try:
                    sound = await asyncio.to_thread(
                        self.speech.say, text, language, self.voice, self.speed
                    )
                except Exception:
                    log.exception("Cannot speak a sentence")
                    continue
                self.follow_chat()
                self.pass_on()
                # Someone may have started to talk meanwhile.
                if sound and self.hushed == before:
                    # The page must hear of an older hush before this sound.
                    await self.send_state()
                    await self.websocket.send_bytes(sound)
            await self.chat_changed.wait()


talking: dict[int, Voice] = {}
"""The one window that talks, for each chat. Two would hear the same words twice."""


async def serve_voice(websocket: WebSocket, chat: Chat, speech: Speech) -> None:
    loop = asyncio.get_running_loop()
    voice = Voice(websocket, chat, speech)
    voice.conversation = chat.conversation
    voice.hush()
    before, talking[id(chat)] = talking.get(id(chat)), voice
    if before is not None:
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await before.websocket.close(TAKEN_OVER)

    def notify() -> None:
        voice.changed.set()
        voice.chat_changed.set()

    def follow_speech() -> None:
        # The loop may have ended while a download goes on.
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(notify)

    speech.listeners.append(follow_speech)
    chat.listeners.append(voice.chat_changed.set)
    speech.enter()
    try:
        async with asyncio.TaskGroup() as group:
            tasks = (voice.push, voice.listen, voice.hear, voice.understand)
            for task in (*tasks, voice.speak):
                group.create_task(task())
    except* WebSocketDisconnect:
        pass
    finally:
        chat.listeners.remove(voice.chat_changed.set)
        speech.listeners.remove(follow_speech)
        speech.leave()
        if talking.get(id(chat)) is voice:
            del talking[id(chat)]
