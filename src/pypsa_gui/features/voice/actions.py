"""Let the agent change how it talks with the human. The page does the rest."""

from typing import Annotated, Literal

from pydantic import Field

from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, ViewRequest

VoiceName = Literal["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"]


def name_change(
    s: Session,
    listening: bool | None = None,
    download: bool | None = None,
    **_: object,
) -> str:
    if download:
        return "Download the speech models and talk by voice"
    if listening is None:
        return "Change how the agent speaks"
    return "Talk by voice" if listening else "Stop talking by voice"


def ask_for_microphone(
    s: Session,
    listening: bool | None = None,
    download: bool | None = None,
    **_: object,
) -> str | None:
    if download and s.actor == "agent":
        return "Download the speech models (618 MB), then turn on your microphone."
    if listening and s.actor == "agent":
        return "Turn on your microphone, to talk with the agent by voice."
    return None


@action(summary=name_change, confirm=ask_for_microphone)
def set_voice(
    s: Session,
    listening: Annotated[
        bool | None,
        Field(description="Turn the microphone on or off. The human confirms `true`"),
    ] = None,
    download: Annotated[
        bool | None,
        Field(
            description="Download the speech models, then turn the microphone on. Only "
            "if `status` in the view is no_models or failed. The human confirms it"
        ),
    ] = None,
    read_aloud: Annotated[
        bool | None, Field(description="Speak your answers, while the microphone is on")
    ] = None,
    voice: Annotated[
        VoiceName | None, Field(description="F are higher voices, M are lower ones")
    ] = None,
    speed: Annotated[
        float | None, Field(ge=0.7, le=1.6, description="1 is normal")
    ] = None,
    interrupt: Annotated[
        bool | None,
        Field(
            description="Whether the human can interrupt your voice by talking. "
            "Without it, the microphone pauses while you speak, which helps if the "
            "loudspeaker is heard as the human"
        ),
    ] = None,
) -> ViewRequest:
    """Change how the human and you talk by voice. What you leave out stays as it is.

    `voice` in the view of get_state is how it is now.
    """
    return s.show(
        "set_voice",
        listening=listening,
        download=download,
        read_aloud=read_aloud,
        voice=voice,
        speed=speed,
        interrupt=interrupt,
    )
