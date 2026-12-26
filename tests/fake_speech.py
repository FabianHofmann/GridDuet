"""Plays the speech models for the tests: loud sound is speech."""

from typing import Any

import numpy as np

from pypsa_gui.transport.voice.speech import HEARS_AT, Speech


class FakeDetector:
    def __init__(self) -> None:
        self.talking = False
        self.said: list[Any] = []

    def feed(self, samples: Any) -> None:
        was, self.talking = self.talking, bool(np.abs(samples).max() > 0.1)
        if was and not self.talking:
            self.said.append(samples)

    def take(self) -> list[Any]:
        said, self.said = self.said, []
        return said


class FakeSpeech(Speech):
    """Hears the next of `texts`, and keeps what it says."""

    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []
        self.spoken: list[tuple[str, str, str, float]] = []
        self.has_models = True
        self.failures = 0
        """How many of the next sentences it cannot say."""

    def installed(self) -> bool:
        return True

    def complete(self) -> bool:
        return self.has_models

    def _download(self) -> None:
        self.has_models = True

    def _load(self) -> None:
        self.recognizer = self.speaker = object()

    def detector(self) -> Any:
        return FakeDetector()

    def recognize(self, samples: Any) -> str:
        return self.texts.pop(0) if self.texts else ""

    def say(self, text: str, language: str, voice: str, speed: float) -> bytes:
        if self.failures:
            self.failures -= 1
            raise RuntimeError("Cannot say this")
        self.spoken.append((text, language, voice, speed))
        return b"\1\0" * 4410


LOUD = np.full(HEARS_AT // 10, 9000, "<i2").tobytes()
QUIET = bytes(len(LOUD))
