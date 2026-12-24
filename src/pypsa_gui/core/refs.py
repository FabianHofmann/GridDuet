"""How actions name components."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from pypsa_gui.core.catalogue import ComponentType


class Ref(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: ComponentType
    name: str


def label(items: Sequence[Ref]) -> str:
    names = ", ".join(f"{i.type} '{i.name}'" for i in items[:5])
    return names + (f" and {len(items) - 5} more" if len(items) > 5 else "")
