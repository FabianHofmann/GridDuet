"""One window that talks with the agent: sound in, sound out, and the chat between."""

import asyncio
import contextlib
import json
import re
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

NOTE = """\
The human said this by voice, and hears your answer. Answer in one to three short \
sentences, without lists, tables or headings. Show more in the views of the GUI. \
Speech recognition may have misheard: match names to those in the network, and if a \
number or a name seems odd, ask before you change something. """
FILLERS = {"", "mm", "hm", "hmm", "mhm", "mmhmm", "uh", "um", "ah", "äh", "ähm", "öh"}
STOP = {"stop", "stopp", "halt"}
SPEEDS = (0.7, 1.6)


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
    """Someone talks. What is being spoken should stop."""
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
        self.recognizing = False
        self.held: list[str] = []
        self.sound: asyncio.Queue[bytes] = asyncio.Queue()
        self.said: asyncio.Queue[Samples] = asyncio.Queue()
        self.changed = asyncio.Event()
        self.chat_changed = asyncio.Event()
        self.conversation = 0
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
            "recognizing": self.recognizing,
            "held": " ".join(self.held) or None,
        }

    async def push(self) -> None:
        sent = None
        while True:
            self.changed.clear()
            state = self.state()
            if state != sent:
                await self.websocket.send_json(state)
                sent = state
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
            self.changed.set()
            self.chat.stop()
            return
        self.language = guess_language(text)
        self.held.append(text)
        self.pass_on()

    def pass_on(self) -> None:
        if self.held and not self.chat.working:
            text, self.held = " ".join(self.held), []
            self.chat.send(text, NOTE)
        self.changed.set()

    def hush(self) -> None:
        """Speak nothing more of what the agent has written so far."""
        self.silent |= {entry["id"] for entry in self.chat.entries}

    def next_sentence(self) -> tuple[int, str, str] | None:
        if self.chat.conversation != self.conversation:
            self.conversation = self.chat.conversation
            self.readers, self.silent = {}, set()
            self.held = []
        for entry in self.chat.entries:
            id_ = entry["id"]
            if entry["kind"] not in {"agent", "error"} or id_ in self.silent:
                continue
            if not self.read_aloud:
                self.silent.add(id_)
                continue
            reader = self.readers.setdefault(id_, Reader(self.language))
            ended = not self.chat.is_writing(entry)
            for text, language in reader.sentences(entry["text"], ended):
                return id_, text, language
            if ended:
                self.silent.add(id_)
        return None

    async def speak(self) -> None:
        """Speak the answers sentence by sentence, while the rest is being written."""
        while True:
            self.chat_changed.clear()
            self.pass_on()
            while self.speech.status == "ready" and (found := self.next_sentence()):
                id_, text, language = found
                sound = await asyncio.to_thread(
                    self.speech.say, text, language, self.voice, self.speed
                )
                # Someone may have started to talk meanwhile.
                if id_ not in self.silent and sound:
                    await self.websocket.send_bytes(sound)
            await self.chat_changed.wait()


async def serve_voice(websocket: WebSocket, chat: Chat, speech: Speech) -> None:
    loop = asyncio.get_running_loop()
    voice = Voice(websocket, chat, speech)
    voice.conversation = chat.conversation
    voice.hush()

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
