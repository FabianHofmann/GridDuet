"""Recognize and speak with local models. They are downloaded once, when asked for."""

import hashlib
import importlib.util
import os
import shutil
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Literal, cast

import numpy as np
from numpy.typing import NDArray

Samples = NDArray[np.float32]
Status = Literal["no_package", "no_models", "downloading", "loading", "ready", "failed"]

HEARS_AT = 16000
"""Samples per second that the models expect."""
SPEAKS_AT = 44100
PAUSE = 0.8
"""Seconds of silence that end what someone says."""
LONGEST = 60
ONE_DAY = 24 * 60 * 60
VOICES = ("F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5")
"""In the order of the model."""

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"


@dataclass(frozen=True)
class Model:
    name: str
    url: str
    sha256: str
    size: int
    files: tuple[str, ...]


PAUSES = Model(
    "silero-vad",
    f"{RELEASES}/asr-models/silero_vad.onnx",
    "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
    643854,
    ("silero_vad.onnx",),
)
"""MIT licence."""
RECOGNIZER = Model(
    "parakeet-tdt-0.6b-v3",
    f"{RELEASES}/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
    "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d",
    488140948,
    (
        "encoder.int8.onnx",
        "encoder.int8.weights",
        "decoder.int8.onnx",
        "joiner.int8.onnx",
        "tokens.txt",
    ),
)
"""By NVIDIA, CC-BY-4.0."""
SPEAKER = Model(
    "supertonic-3",
    f"{RELEASES}/tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2",
    "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427",
    128774318,
    (
        "duration_predictor.int8.onnx",
        "text_encoder.int8.onnx",
        "vector_estimator.int8.onnx",
        "vocoder.int8.onnx",
        "tts.json",
        "unicode_indexer.bin",
        "voice.bin",
    ),
)
"""By Supertone, OpenRAIL-M."""
MODELS = (PAUSES, SPEAKER, RECOGNIZER)


def default_folder() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(cache) / "pypsa-gui" / "speech"


class Incoming:
    """A download as a file to read, which counts and hashes what goes through."""

    def __init__(self, parts: Iterator[bytes], count: Callable[[int], None]) -> None:
        self.parts = parts
        self.count = count
        self.hash = hashlib.sha256()
        self.rest = b""

    def read(self, size: int = -1) -> bytes:
        while size < 0 or len(self.rest) < size:
            part = next(self.parts, None)
            if part is None:
                break
            self.hash.update(part)
            self.count(len(part))
            self.rest += part
        end = len(self.rest) if size < 0 else size
        found, self.rest = self.rest[:end], self.rest[end:]
        return found


def save(model: Model, incoming: Incoming, folder: Path) -> None:
    """Keep only the files that are needed, if the download is the known one."""
    folder.mkdir(parents=True, exist_ok=True)
    # Another server may download the same. What a killed one has left is of no use.
    for old in folder.glob(".*"):
        if time.time() - old.stat().st_mtime > ONE_DAY:
            shutil.rmtree(old, ignore_errors=True)
    partial = Path(tempfile.mkdtemp(prefix=".", dir=folder))
    try:
        if model.url.endswith(".tar.bz2"):
            with tarfile.open(
                fileobj=cast(IO[bytes], incoming), mode="r|bz2"
            ) as archive:
                for member in archive:
                    name = Path(member.name).name
                    source = archive.extractfile(member) if member.isfile() else None
                    if source is not None and name in model.files:
                        with (partial / name).open("wb") as target:
                            shutil.copyfileobj(source, target)
        else:
            (partial / model.files[0]).write_bytes(incoming.read())
        while incoming.read(1 << 20):
            pass
        if incoming.hash.hexdigest() != model.sha256:
            raise ValueError(f"The download of {model.name} is not the expected file.")
        missing = [name for name in model.files if not (partial / name).is_file()]
        if missing:
            raise ValueError(f"The download of {model.name} has no {missing[0]}.")
        shutil.rmtree(folder / model.name, ignore_errors=True)
        partial.rename(folder / model.name)
    finally:
        shutil.rmtree(partial, ignore_errors=True)


class Detector:
    """Finds where someone starts and ends to talk."""

    def __init__(self, path: Path) -> None:
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(path)
        config.silero_vad.min_silence_duration = PAUSE
        config.silero_vad.max_speech_duration = LONGEST
        config.sample_rate = HEARS_AT
        self.window = config.silero_vad.window_size
        self.vad = sherpa_onnx.VoiceActivityDetector(
            config, buffer_size_in_seconds=LONGEST * 2
        )
        self.rest: Samples = np.zeros(0, np.float32)

    def feed(self, samples: Samples) -> None:
        self.rest = np.concatenate([self.rest, samples])
        while len(self.rest) >= self.window:
            self.vad.accept_waveform(self.rest[: self.window])
            self.rest = self.rest[self.window :]

    @property
    def talking(self) -> bool:
        return bool(self.vad.is_speech_detected())

    def take(self) -> list[Samples]:
        """What was said since the last call, each until a pause."""
        said = []
        while not self.vad.empty():
            said.append(np.array(self.vad.front.samples, np.float32))
            self.vad.pop()
        return said


class Speech:
    """The models, shared by all windows. In memory only while someone uses them."""

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or default_folder()
        self.listeners: list[Callable[[], None]] = []
        self.lock = threading.Lock()
        self.busy: Literal["downloading", "loading"] | None = None
        self.problem: str | None = None
        self.received = 0
        self.users = 0
        self.recognizer: Any = None
        self.speaker: Any = None

    @property
    def status(self) -> Status:
        if not self.installed():
            return "no_package"
        if self.busy:
            return self.busy
        if self.problem:
            return "failed"
        if not self.complete():
            return "no_models"
        return "ready" if self.speaker is not None else "loading"

    @property
    def progress(self) -> float:
        return min(1.0, self.received / sum(model.size for model in MODELS))

    def installed(self) -> bool:
        return importlib.util.find_spec("sherpa_onnx") is not None

    def complete(self) -> bool:
        return all((self.folder / model.name).is_dir() for model in MODELS)

    def tell(self) -> None:
        for listener in list(self.listeners):
            listener()

    def enter(self) -> None:
        """Use the models, once they are there."""
        with self.lock:
            self.users += 1
        if self.installed() and self.complete():
            self.prepare()

    def leave(self) -> None:
        with self.lock:
            self.users -= 1
            self._unload_if_unused()

    def _unload_if_unused(self) -> None:
        if self.users == 0:
            self.recognizer = self.speaker = None

    def prepare(self) -> None:
        """Download what is missing and load it, without waiting for it."""
        with self.lock:
            if self.busy or not self.installed() or self.speaker is not None:
                return
            self.busy = "loading" if self.complete() else "downloading"
            self.problem = None
        threading.Thread(target=self._prepare, daemon=True).start()
        self.tell()

    def _prepare(self) -> None:
        try:
            if self.busy == "downloading":
                self._download()
                self.busy = "loading"
                self.tell()
            self._load()
        except Exception as error:
            self.problem = str(error) or type(error).__name__
        finally:
            with self.lock:
                self.busy = None
                self._unload_if_unused()
            self.tell()

    def _download(self) -> None:
        import httpx

        self.received = 0
        shown = 0.0

        def count(size: int) -> None:
            nonlocal shown
            self.received += size
            if self.progress - shown >= 0.01:
                shown = self.progress
                self.tell()

        for model in MODELS:
            if (self.folder / model.name).is_dir():
                self.received += model.size
                continue
            with httpx.stream(
                "GET", model.url, follow_redirects=True, timeout=30
            ) as response:
                response.raise_for_status()
                save(model, Incoming(response.iter_raw(1 << 18), count), self.folder)

    def _load(self) -> None:
        import sherpa_onnx

        threads = min(4, os.cpu_count() or 1)

        def file(model: Model, name: str) -> str:
            return str(self.folder / model.name / name)

        recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=file(RECOGNIZER, "encoder.int8.onnx"),
            decoder=file(RECOGNIZER, "decoder.int8.onnx"),
            joiner=file(RECOGNIZER, "joiner.int8.onnx"),
            tokens=file(RECOGNIZER, "tokens.txt"),
            num_threads=threads,
            model_type="nemo_transducer",
        )
        config = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(
                    duration_predictor=file(SPEAKER, "duration_predictor.int8.onnx"),
                    text_encoder=file(SPEAKER, "text_encoder.int8.onnx"),
                    vector_estimator=file(SPEAKER, "vector_estimator.int8.onnx"),
                    vocoder=file(SPEAKER, "vocoder.int8.onnx"),
                    tts_json=file(SPEAKER, "tts.json"),
                    unicode_indexer=file(SPEAKER, "unicode_indexer.bin"),
                    voice_style=file(SPEAKER, "voice.bin"),
                ),
                num_threads=threads,
            )
        )
        speaker = sherpa_onnx.OfflineTts(config)
        self.recognizer, self.speaker = recognizer, speaker

    def detector(self) -> Detector:
        return Detector(self.folder / PAUSES.name / PAUSES.files[0])

    def recognize(self, samples: Samples) -> str:
        recognizer = self.recognizer
        if recognizer is None:
            return ""
        stream = recognizer.create_stream()
        stream.accept_waveform(HEARS_AT, samples)
        recognizer.decode_stream(stream)
        return str(stream.result.text).strip()

    def say(self, text: str, language: str, voice: str, speed: float) -> bytes:
        """The spoken text as 16-bit samples."""
        import sherpa_onnx

        speaker = self.speaker
        if speaker is None:
            return b""
        config = sherpa_onnx.GenerationConfig()
        config.sid = VOICES.index(voice)
        config.speed = speed
        config.num_steps = 8
        config.extra["lang"] = language
        samples = np.array(speaker.generate(text, config).samples, np.float32)
        return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
