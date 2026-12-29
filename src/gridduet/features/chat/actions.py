"""Choose the model that answers in the chat."""

from dataclasses import replace
from typing import Annotated

from pydantic import Field

from gridduet.core.model import Choice, ModelInfo, clean_address, is_cloud
from gridduet.core.registry import action
from gridduet.core.session import Session


def chosen(
    s: Session,
    local: bool | None = None,
    address: str | None = None,
    model: str | None = None,
    few_tools: bool | None = None,
) -> Choice:
    """What is left out stays. Another server has other models."""
    old = s.model.choice
    new = replace(
        old,
        local=old.local if local is None else local,
        address=old.address if address is None else clean_address(address),
        few_tools=old.few_tools if few_tools is None else few_tools,
    )
    if model is not None:
        return replace(new, model=model.strip())
    return new if new.address == old.address else replace(new, model="")


def name_choice(
    s: Session,
    local: bool | None = None,
    address: str | None = None,
    model: str | None = None,
    few_tools: bool | None = None,
) -> str:
    new = chosen(s, local, address, model, few_tools)
    if not new.local:
        later = f", and local models from {new.address} later" if address else ""
        return f"Let Claude answer in the chat{later}"
    name = f"'{new.model}'" if new.model else "a local model"
    return f"Let {name} at {new.address} answer in the chat"


def ask_for_server(
    s: Session,
    local: bool | None = None,
    address: str | None = None,
    model: str | None = None,
    few_tools: bool | None = None,
) -> str | None:
    """Who gets the conversation and the network is for the human to decide."""
    old, new = s.model.choice, chosen(s, local, address, model, few_tools)
    if s.actor != "agent":
        return None
    sent = "Send the chat, and what the agent reads of your networks, to"
    if is_cloud(new.model) and (new.local, new.model) != (old.local, old.model):
        return f"{sent} '{new.model}' through {new.address}. It runs in the cloud."
    if new.address != old.address and not new.local:
        return f"{sent} Claude now, and to {new.address} once you choose a local model."
    if (new.local, new.address) == (old.local, old.address):
        return None
    receiver = f"the model server at {new.address}" if new.local else "Claude"
    return f"{sent} {receiver}."


@action(summary=name_choice, confirm=ask_for_server, any_network=True)
def set_chat_model(
    s: Session,
    local: Annotated[
        bool | None,
        Field(description="true for a local model, false for Claude"),
    ] = None,
    address: Annotated[
        str | None,
        Field(
            max_length=300,
            description="Of the server with the local models, such as Ollama, LM "
            "Studio or llama.cpp. By default that of Ollama on this computer",
        ),
    ] = None,
    model: Annotated[
        str | None,
        Field(
            max_length=200,
            pattern=r"^\s*([^\s\x00-\x1f-][^\x00-\x1f]*)?$",
            description="Name of a local model, one of `available`",
        ),
    ] = None,
    few_tools: Annotated[
        bool | None,
        Field(
            description="Give a local model only the tools for everyday work at once. "
            "It has to look up the others, but needs far less memory"
        ),
    ] = None,
) -> ModelInfo:
    """Choose who answers in the chat: Claude or a local model. It counts from the next
    message on, and the new model does not know what was said before.

    What you leave out stays. `chat_model` in get_state is how it is now, with the
    models that the server has. The human confirms another server
    and a model in the cloud.
    """
    s.model.choose(chosen(s, local, address, model, few_tools))
    return s.model.info()
