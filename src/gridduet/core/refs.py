"""How actions name components."""

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gridduet.core.catalogue import ComponentType


class Ref(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: ComponentType
    name: str


class GroupRef(BaseModel):
    """All of a group, or a composite with all of its parts."""

    model_config = ConfigDict(extra="forbid")
    group: str = Field(
        description="`bus_carrier` for an energy carrier with its buses and all at "
        "them, `carrier` for a technology, `bus` for all at a bus, an added group, "
        "`composite`, or `composite_type` for all composites of a type"
    )
    label: str = Field(description="For example the name of a carrier")


class Shown(BaseModel):
    """What results are about: a component, or a composite as one element."""

    model_config = ConfigDict(extra="forbid")
    type: ComponentType | Literal["Composite"]
    name: str


def label(items: Sequence[Ref | Shown]) -> str:
    names = ", ".join(f"{i.type} '{i.name}'" for i in items[:5])
    return names + (f" and {len(items) - 5} more" if len(items) > 5 else "")
