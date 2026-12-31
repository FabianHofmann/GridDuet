"""Choose the model that answers in the chat."""

from dataclasses import replace
from typing import Annotated, Any

from pydantic import Field

from gridduet.core.grid import ActionError
from gridduet.core.model import Agent, Choice, ModelInfo, clean_address, is_cloud
from gridduet.core.registry import action
from gridduet.core.session import Session


def name_clearing(s: Session, keep_summary: bool) -> str:
    return "Shorten the conversation" if keep_summary else "Start a new conversation"


def ask_to_forget(s: Session, keep_summary: bool) -> str | None:
    if s.actor != "agent" or keep_summary:
        return None
    return "Start a new conversation. What was said in the chat is gone."


@action(summary=name_clearing, confirm=ask_to_forget, any_network=True)
def clear_chat(
    s: Session,
    keep_summary: Annotated[
        bool, Field(description="Go on with a summary, to save tokens")
    ] = False,
) -> str:
    """Start a new conversation in the chat, or only shorten this one. It happens once
    your turn has ended."""
    s.clearing = "keep summary" if keep_summary else "all", s.actor
    return "It happens once the turn of the agent has ended."


def chosen(
    s: Session,
    agent: Agent | None = None,
    local: bool | None = None,
    address: str | None = None,
    model: str | None = None,
    few_tools: bool | None = None,
) -> Choice:
    """What is left out stays. Another server has other models."""
    old = s.model.choice
    new = replace(
        old,
        agent=old.agent if agent is None else agent,
        local=old.local if local is None else local,
        address=old.address if address is None else clean_address(address),
        few_tools=old.few_tools if few_tools is None else few_tools,
    )
    if new.address != old.address:
        new = replace(new, model="")
    if model is None:
        return new
    if new.agent == "pi" and not new.local:
        name = model.strip()
        # Pi takes a name that it does not know for one of another provider, and the
        # human would read the wrong one.
        provider = s.model.providers.get(name)
        if provider is None and name == old.pi_model:
            provider = old.pi_provider
        if name and not provider:
            raise ActionError(
                f"Pi has not listed a model '{name}'. First choose agent `pi` "
                "without `local`. A few seconds later, a call without arguments "
                "returns the `available` models."
            )
        return replace(new, pi_model=name, pi_provider=provider or "")
    return replace(new, model=model.strip())


def name_answering(choice: Choice) -> str:
    if choice.local:
        name = f"'{choice.model}'" if choice.model else "a local model"
        return f"{name} at {choice.address}"
    if choice.agent == "pi":
        return f"'{choice.pi_model}' through Pi" if choice.pi_model else "Pi"
    return "Claude"


def name_receiver(choice: Choice) -> str:
    """Who gets the conversation."""
    if choice.local and is_cloud(choice.model):
        return f"'{choice.model}' through {choice.address}, which runs in the cloud"
    if choice.local:
        return f"the model server at {choice.address}"
    if choice.agent == "pi":
        provider = choice.pi_provider or "the provider that you use in Pi"
        return f"{provider}, through Pi"
    return "Claude"


def name_choice(s: Session, **arguments: Any) -> str:
    old, new = s.model.choice, chosen(s, **arguments)
    summary = f"Let {name_answering(new)} answer in the chat"
    if new.address != old.address and not new.local:
        summary += f", and local models from {new.address} later"
    return summary


def ask_for_receiver(s: Session, **arguments: Any) -> str | None:
    """Who gets the conversation and the network is for the human to decide."""
    old, new = s.model.choice, chosen(s, **arguments)
    if s.actor != "agent":
        return None
    receiver, later = name_receiver(new), name_receiver(replace(new, local=True))
    hidden = not new.local and (
        new.address != old.address or (is_cloud(new.model) and new.model != old.model)
    )
    if receiver == name_receiver(old) and not hidden:
        return None
    sent = f"Send the chat, and what the agent reads of your networks, to {receiver}"
    return (
        f"{sent}. Once you choose a local model: to {later}." if hidden else f"{sent}."
    )


@action(summary=name_choice, confirm=ask_for_receiver, any_network=True)
def set_chat_model(
    s: Session,
    agent: Annotated[
        Agent | None,
        Field(
            description="The program that runs the chat. Without `local`, claude_code "
            "stands for Claude, and pi for the providers that the human uses in Pi, "
            "such as ChatGPT"
        ),
    ] = None,
    local: Annotated[
        bool | None,
        Field(description="true for a local model, which both programs can use"),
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
            description="One of `available`: a local model, or `provider/model` of Pi. "
            "Empty for the usual one",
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
    """Choose who answers in the chat: Claude, a local model, or another provider
    through Pi. It counts from the next message on, and the new model does not know
    what was said before.

    What you leave out stays. `chat_model` in get_state is how it is now. A few seconds
    after a choice, a call without arguments returns the `available` models.
    The human confirms each choice that sends the conversation to someone else.
    """
    s.model.choose(chosen(s, agent, local, address, model, few_tools))
    return s.model.info()
