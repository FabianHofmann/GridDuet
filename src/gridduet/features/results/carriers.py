"""Names and colours of carriers in charts and tables."""

import re
from typing import cast
from zlib import crc32

import pypsa

from gridduet.core.technology import find

OTHER = "#a39689"
IS_COLOR = re.compile(
    r"#[0-9a-f]{3,8}|[a-z]+|(rgb|hsl)a?\([\d\s.,%/]+\)", re.IGNORECASE
)
"""A file from someone else could have an address there, which a page would load."""

PALETTE = (
    "#257de0",
    "#f47230",
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
)
"""For groups without a colour of their own, such as countries. Neighbours in this
order stay apart also for people who are colour-blind."""


UNKNOWN = (
    "#5b7fa6",
    "#b0683f",
    "#5f9470",
    "#8d6aa8",
    "#b5607f",
    "#3f8f96",
    "#94873a",
    "#6f6fc0",
    "#a8554c",
    "#6d8a35",
    "#c08a4a",
    "#4d7d8c",
)
"""For technologies whose name says nothing. Muted, so that the known ones stand out."""


def own_color(n: pypsa.Network, carrier: str) -> str | None:
    if carrier in n.carriers.index:
        own = str(n.carriers.at[carrier, "color"])
        if IS_COLOR.fullmatch(own):
            return own
    return None


def color(n: pypsa.Network, carrier: str) -> str:
    """The colour from the network, or else one that fits the name."""
    if own := own_color(n, carrier):
        return own
    known = cast(str | None, find(carrier, "color"))
    if known or not carrier:
        return known or OTHER
    # Not the grey of the rest, and the same in all charts and networks.
    return UNKNOWN[crc32(carrier.encode()) % len(UNKNOWN)]


def own_label(n: pypsa.Network, carrier: str) -> str | None:
    if carrier in n.carriers.index and n.carriers.at[carrier, "nice_name"]:
        return str(n.carriers.at[carrier, "nice_name"])
    return None


def label(n: pypsa.Network, type_: str, carrier: str) -> str:
    if own := own_label(n, carrier):
        return own
    if type_ == "Load" and not carrier:
        return "Demand"
    return carrier or type_
