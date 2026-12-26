import bz2
import hashlib
import io
import json
import tarfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fake_speech import LOUD, QUIET, FakeSpeech
from websockets.exceptions import ConnectionClosed

from pypsa_gui.transport.voice.speech import Incoming, Model, Speech, save
from pypsa_gui.transport.voice.spoken import Reader, guess_language


@pytest.fixture
def speech(monkeypatch: Any) -> FakeSpeech:
    speech = FakeSpeech()
    monkeypatch.setattr("pypsa_gui.transport.server.Speech", lambda: speech)
    return speech


@pytest.fixture
def talking_server(speech: FakeSpeech, request: Any) -> Any:
    return request.getfixturevalue("server")


class Window:
    def __init__(self, socket: Any) -> None:
        self.socket = socket
        self.state: Any = {}
        self.sounds = 0

    def tell(self, **message: Any) -> None:
        self.socket.send(json.dumps(message))

    def until(self, reached: Callable[[], Any]) -> None:
        deadline = time.monotonic() + 30
        while not reached():
            assert time.monotonic() < deadline, self.state
            try:
                message = self.socket.recv(0.1)
            except TimeoutError:
                continue
            if isinstance(message, bytes):
                self.sounds += 1
            else:
                self.state = json.loads(message)

    def talk(self) -> None:
        self.socket.send(LOUD)
        self.until(lambda: self.state["hearing"])
        self.socket.send(QUIET)


@contextmanager
def window(server: Any) -> Iterator[Window]:
    with server.websocket("/ws/voice") as socket:
        yield Window(socket)


@contextmanager
def chat(server: Any) -> Iterator[Callable[[], Any]]:
    """Reads the conversation as another window sees it."""
    with server.websocket("/ws/chat") as socket:
        entries: dict[int, Any] = {}
        working = False

        def read() -> tuple[bool, list[tuple[str, str]]]:
            nonlocal working
            while True:
                try:
                    update = json.loads(socket.recv(0.01))
                except TimeoutError:
                    break
                working = update["working"]
                entries.update({entry["id"]: entry for entry in update["entries"]})
            return working, [(e["kind"], e["text"]) for e in entries.values()]

        yield read


def test_a_spoken_question_gets_a_spoken_answer(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.texts = ["Look at a wrong bus."]
    with window(talking_server) as w, chat(talking_server) as read:
        w.until(lambda: w.state.get("status") == "ready")
        w.tell(voice="M3", speed=1.3)
        w.talk()
        w.until(lambda: w.sounds == 1)
        _, texts = read()
        assert texts[0] == ("human", "Look at a wrong bus.")
        assert speech.spoken == [("There is no such bus.", "en", "M3", 1.3)]


def test_only_the_agent_gets_the_note_about_speech(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.texts = ["Hello there."]
    with window(talking_server) as w, chat(talking_server) as read:
        w.until(lambda: w.state.get("status") == "ready")
        w.tell(read_aloud=False)
        w.talk()
        w.until(lambda: len(read()[1]) == 2 and not read()[0])
        [(_, question), (_, answer)] = read()[1]
        assert question == "Hello there."
        assert "by voice" in answer
        assert "hears your answer" not in answer
        assert speech.spoken == []


def test_what_is_said_while_the_agent_works_waits(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.texts = ["Do it slowly.", "Hello.", "Hm.", "Stop!", "Hello again."]
    with window(talking_server) as w, chat(talking_server) as read:
        w.until(lambda: w.state.get("status") == "ready")
        w.talk()
        w.until(lambda: read()[0])
        w.talk()
        w.until(lambda: w.state["held"] == "Hello.")
        w.talk()
        w.until(lambda: len(speech.texts) == 2)
        assert w.state["held"] == "Hello."
        w.talk()
        w.until(lambda: not read()[0] and w.state["held"] is None)
        w.talk()
        w.until(lambda: ("human", "Hello again.") in read()[1])
        assert ("human", "Hello.") not in read()[1]


def test_talking_silences_the_agent(talking_server: Any, speech: FakeSpeech) -> None:
    with window(talking_server) as w, chat(talking_server) as read:
        w.until(lambda: w.state.get("status") == "ready")
        speech.texts = ["Do it slowly.", ""]
        w.talk()
        w.until(lambda: w.sounds == 1)
        w.talk()
        w.until(lambda: not speech.texts)
        assert read()[0], "Only the voice stops, not the work."


def test_the_agent_is_silent_while_someone_talks(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.texts = ["Look at a wrong bus.", ""]
    with window(talking_server) as w, chat(talking_server) as read:
        w.until(lambda: w.state.get("status") == "ready")
        w.talk()
        w.until(lambda: not w.state["hearing"])
        w.socket.send(LOUD)
        w.until(lambda: w.state["hearing"])
        sounds = w.sounds
        w.until(lambda: len(read()[1]) > 1 and not read()[0])
        assert w.sounds == sounds
        w.socket.send(QUIET)
        w.until(lambda: not w.state["hearing"] and not speech.texts)


def test_stop_and_a_new_conversation_silence_the_agent(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.texts = ["Do it slowly.", "Hello."]
    with (
        window(talking_server) as w,
        talking_server.websocket("/ws/chat") as buttons,
        chat(talking_server) as read,
    ):
        w.until(lambda: w.state.get("status") == "ready")
        w.talk()
        w.until(lambda: w.sounds == 1)
        w.talk()
        w.until(lambda: w.state["held"] == "Hello.")
        before = w.state["hushed"]
        buttons.send(json.dumps({"restart": True}))
        w.until(lambda: w.state["hushed"] > before and w.state["held"] is None)
        w.until(lambda: not read()[0])
        assert ("human", "Hello.") not in read()[1]
        speech.texts = ["Do it slowly."]
        w.talk()
        w.until(lambda: w.sounds == 2)
        before = w.state["hushed"]
        buttons.send(json.dumps({"stop": True}))
        w.until(lambda: w.state["hushed"] > before)


def test_a_sentence_that_fails_does_not_end_the_conversation(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.failures = 1
    speech.texts = ["Look at a wrong bus.", "Look at a wrong bus."]
    with window(talking_server) as w, chat(talking_server) as read:
        w.until(lambda: w.state.get("status") == "ready")
        w.talk()
        w.until(lambda: not speech.failures and not read()[0])
        w.talk()
        w.until(lambda: w.sounds == 1)


def test_only_one_window_talks(talking_server: Any, speech: FakeSpeech) -> None:
    with window(talking_server) as first:
        first.until(lambda: first.state.get("status") == "ready")
        with window(talking_server) as second:
            with pytest.raises(ConnectionClosed) as closed:
                first.until(lambda: False)
            assert closed.value.rcvd is not None
            assert closed.value.rcvd.code == 4001
            speech.texts = ["Look at a wrong bus."]
            second.until(lambda: second.state.get("status") == "ready")
            second.talk()
            second.until(lambda: second.sounds == 1)


def test_an_old_conversation_is_not_read_out(
    talking_server: Any, speech: FakeSpeech
) -> None:
    with window(talking_server) as w:
        w.until(lambda: w.state.get("status") == "ready")
        speech.texts = ["Look at a wrong bus."]
        w.talk()
        w.until(lambda: w.sounds == 1)
    with window(talking_server) as w:
        w.until(lambda: w.state.get("status") == "ready")
        speech.texts = ["Look at a wrong bus."]
        w.talk()
        w.until(lambda: w.sounds == 1)
    assert len(speech.spoken) == 2


def test_the_models_are_downloaded_only_when_asked_for(
    talking_server: Any, speech: FakeSpeech
) -> None:
    speech.has_models = False
    with window(talking_server) as w:
        w.until(lambda: w.state.get("status") == "no_models")
        w.tell(download=True)
        w.until(lambda: w.state["status"] == "ready")
    deadline = time.monotonic() + 5
    while speech.speaker is not None:
        assert time.monotonic() < deadline, "They stay in memory without a user."
        time.sleep(0.02)


def test_a_failed_download_can_be_repeated(
    talking_server: Any, speech: FakeSpeech, monkeypatch: Any
) -> None:
    def fail() -> None:
        raise OSError("No space left on device")

    speech.has_models = False
    monkeypatch.setattr(speech, "_download", fail)
    with window(talking_server) as w:
        w.until(lambda: w.state.get("status") == "no_models")
        w.tell(download=True)
        w.until(lambda: w.state["status"] == "failed")
        assert "No space" in w.state["problem"]
        monkeypatch.undo()
        w.tell(download=True)
        w.until(lambda: w.state["status"] == "ready")


def test_without_the_package_it_says_so(tmp_path: Path, monkeypatch: Any) -> None:
    speech = Speech(tmp_path)
    monkeypatch.setattr(speech, "installed", lambda: False)
    speech.enter()
    speech.prepare()
    assert speech.status == "no_package"
    assert speech.busy is None


def archive(**files: bytes) -> bytes:
    target = io.BytesIO()
    with tarfile.open(fileobj=target, mode="w") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(f"../models/{name}")
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return bz2.compress(target.getvalue())


def test_a_download_is_checked(tmp_path: Path) -> None:
    data = archive(wanted=b"model", other=b"test sound")
    counted: list[int] = []

    def fetch(sha256: str, *files: str) -> None:
        parts = iter([data[:50], data[50:]])
        model = Model("m", "https://x.org/m.tar.bz2", sha256, len(data), files)
        save(model, Incoming(parts, counted.append), tmp_path)

    with pytest.raises(ValueError, match="not the expected file"):
        fetch("0" * 64, "wanted")
    with pytest.raises(ValueError, match="has no missing"):
        fetch(hashlib.sha256(data).hexdigest(), "wanted", "missing")
    assert list(tmp_path.iterdir()) == []
    counted.clear()
    fetch(hashlib.sha256(data).hexdigest(), "wanted")
    assert [p.name for p in tmp_path.rglob("*")] == ["m", "wanted"]
    assert sum(counted) == len(data)


def read(text: str, language: str = "na") -> list[str]:
    """Read it as it is being written, which must not change what is said."""
    reader = Reader(language)
    spoken = []
    for end in [*range(0, len(text), 7), len(text)]:
        # One sentence at a time, because more may be written while it is spoken.
        while found := next(reader.sentences(text[:end], ended=False), None):
            spoken.append(found[0])
    while found := next(reader.sentences(text, ended=True), None):
        spoken.append(found[0])
    return spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        (
            "The price rises to **85.4 €/MWh** at 18:00, as 1,250 MW are missing.",
            "The price rises to eighty-five point four euros per megawatt hour at "
            "eighteen o'clock, as one thousand two hundred and fifty megawatts are "
            "missing.",
        ),
        (
            "Der Preis steigt um 18:30 Uhr auf 85,4 €/MWh, weil 1.250 MW fehlen.",
            "Der Preis steigt um achtzehn Uhr dreißig auf fünfundachtzig Komma vier "
            "Euro pro Megawattstunde, weil eintausendzweihundertfünfzig Megawatt "
            "fehlen.",
        ),
        (
            "It is the €1.2 bn from 2030-01-05, and -3% of `p_nom` in Line3.",
            "It is the one point two billion euros from January fifth two thousand "
            "and thirty, and minus three percent of p nom in Line three.",
        ),
        (
            "Das sind 3,4 Mio. € für die Leitung.",
            "Das sind drei Komma vier Millionen Euro für die Leitung.",
        ),
    ],
)
def test_numbers_are_spoken_in_words(text: str, spoken: str) -> None:
    assert read(text, guess_language(text)) == [spoken]


@pytest.mark.parametrize(
    ("language", "text", "spoken"),
    [
        (
            "de",
            "0.125 und 1.250",
            "null Komma eins zwei fünf und eintausendzweihundertfünfzig",
        ),
        ("de", "Am 24.12.2030.", "Am vierundzwanzigsten Dezember zweitausenddreißig."),
        ("de", "Am 15. Januar.", "Am fünfzehnten Januar."),
        ("de", "1 250 MW", "eintausendzweihundertfünfzig Megawatt"),
        ("de", "1 MWh für 1 Mio. €", "eine Megawattstunde für eine Million Euro"),
        ("en", "€1.2 billion", "one point two billion euros"),
        ("en", "The 3rd of 1,2,3", "The third of one, two, three"),
        ("en", "1e6 at 50 Hz", "one million at fifty hertz"),
        (
            "en",
            "2030-01-05T18:00",
            "January fifth two thousand and thirty eighteen o'clock",
        ),
        ("en", "PyPSA 1.35.2", "PyPSA one point thirty-five point two"),
    ],
)
def test_numbers_that_are_easy_to_misread(
    language: str, text: str, spoken: str
) -> None:
    assert read(text, language) == [spoken]


def test_only_what_can_be_heard_is_spoken() -> None:
    text = (
        "Here is the [list](https://x.org/a):\n\n- Hamburg\n- Berlin\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nn.optimize()\n```\nThat is all"
    )
    assert read(text, "en") == [
        "Here is the list:",
        "Hamburg",
        "Berlin",
        "The table is in the chat.",
        "That is all",
    ]


def test_the_language_is_only_told_if_it_is_clear() -> None:
    assert guess_language("Why does the price rise in the evening?") == "en"
    assert guess_language("Warum steigt der Preis am Abend, und was ist das?") == "de"
    assert guess_language("Le prix du vent augmente le soir.") == "na"
    assert guess_language("Hamburg") == "na"
