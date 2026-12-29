"""Names and colours of carriers in charts and tables."""

import re
from typing import cast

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


def color(n: pypsa.Network, carrier: str) -> str:
    """The colour from the network, or else one that fits the name."""
    if carrier in n.carriers.index:
        own = str(n.carriers.at[carrier, "color"])
        if IS_COLOR.fullmatch(own):
            return own
    return cast(str, find(carrier, "color") or OTHER)


def label(n: pypsa.Network, type_: str, carrier: str) -> str:
    if carrier in n.carriers.index and n.carriers.at[carrier, "nice_name"]:
        return str(n.carriers.at[carrier, "nice_name"])
    if type_ == "Load" and not carrier:
        return "Demand"
    return carrier or type_
