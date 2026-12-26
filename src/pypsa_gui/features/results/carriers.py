"""Names and colours of carriers in charts and tables."""

import re

import pypsa

OTHER = "#a39689"
IS_COLOR = re.compile(
    r"#[0-9a-f]{3,8}|[a-z]+|(rgb|hsl)a?\([\d\s.,%/]+\)", re.IGNORECASE
)
"""A file from someone else could have an address there, which a page would load."""
STYLES = [
    (r"shedding", "#1f1a17"),
    (r"offshore|offwind", "#2b5c9e"),
    (r"wind", "#5b93d1"),
    (r"solar|pv", "#f2b632"),
    (r"nuclear|uranium", "#b3629a"),
    (r"lignite|brown", "#7a4a2e"),
    (r"coal", "#4a3c35"),
    (r"hydrogen|electrolysis|\bh2\b", "#cf6fa8"),
    (r"biomass|biogas", "#6b8f2a"),
    (r"gas|ccgt|ocgt|methane", "#e07b39"),
    (r"oil|diesel", "#8a2f1f"),
    (r"pumped|\bphs\b", "#1d6b74"),
    (r"river|\bror\b", "#74c0b6"),
    (r"hydro|reservoir", "#2e8b84"),
    (r"battery", "#8cb84a"),
    (r"geothermal", "#b5473c"),
    (r"waste", "#a8993f"),
    (r"heat", "#d1453b"),
]
"""Colours for carriers that have none in the network. The first match counts."""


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
    for pattern, value in STYLES:
        if re.search(pattern, carrier, re.IGNORECASE):
            return value
    return OTHER


def label(n: pypsa.Network, type_: str, carrier: str) -> str:
    if carrier in n.carriers.index and n.carriers.at[carrier, "nice_name"]:
        return str(n.carriers.at[carrier, "nice_name"])
    if type_ == "Load" and not carrier:
        return "Demand"
    return carrier or type_
