"""What the name of a carrier says about it. This is the only place that guesses.

PyPSA knows no technologies, only names that the author of a network has chosen. So
this serves colours, pictures and hints, but no result of a run may depend on it. What
the network says itself, such as the colour of a carrier, always comes first.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

Picture = Literal[
    "wind",
    "sun",
    "atom",
    "leaf",
    "factory",
    "flame",
    "mountain",
    "water",
    "battery",
    "heat",
    "car",
    "ship",
    "plane",
    "cloud",
    "oil",
]


@dataclass(frozen=True)
class Technology:
    words: str
    """A regular expression without regard to case. The page uses it, too, so it must
    mean the same in Python and in JavaScript. `\\b` does not: it takes `ö` for the end
    of a word in one of them, and `_` for a letter in both."""
    color: str | None = None
    picture: Picture | None = None
    emits: float | None = None
    """t of CO2 per MWh of fuel when it is burnt, from the technology data of PyPSA.
    Zero if it is not from fossil fuels, or kept out of the air."""
    weather: Literal["wind or sun", "water"] | None = None
    """Its generators cannot always run."""


def word(*names: str) -> str:
    """Only as a word of its own, so that `error` is no run-of-river plant."""
    return f"(?<![a-z])({'|'.join(names)})(?![a-z])"


TECHNOLOGIES = (
    Technology("shedding", color="#1f1a17"),
    Technology(
        "bio|waste|charcoal|renewable|synthetic|syngas|hydrogen|cc(s|us?)(?![a-z])|"
        "green(?!field|land|wich)|" + word("cc", "h2", "e-?(gas|methane?)", "sng"),
        emits=0.0,
    ),
    # There is gas and oil offshore, too.
    Technology(
        "offwind|^(?!.*((?<!ve)gas|oil)).*offshore",
        "#2b5c9e",
        "wind",
        weather="wind or sun",
    ),
    Technology("wind(?!ow|ing|hoek)", "#5b93d1", "wind", weather="wind or sun"),
    Technology(
        "solar|photovolt|pv(?![a-z])|" + word("csp"),
        "#f2b632",
        "sun",
        weather="wind or sun",
    ),
    Technology("nuclear|uranium|kernkraft", "#b3629a", "atom"),
    # What makes heat from a fuel has the colour of the fuel.
    Technology("heat|boiler|resistive|" + word("chp"), picture="heat"),
    Technology("batter", "#8cb84a", "battery"),
    Technology("bio", "#6b8f2a", "leaf"),
    Technology("waste(?!.?water)", "#a8993f", "leaf"),
    Technology("bev|v2g|transport|" + word("ev"), picture="car"),
    Technology("shipping", picture="ship"),
    Technology("aviation|kerosene", picture="plane"),
    Technology("co2|sequest|emission|" + word("dac"), picture="cloud"),
    Technology("pumped|pumpspeicher|" + word("phs"), "#1d6b74", "mountain"),
    Technology("hydrogen|electrolysis|" + word("h2"), "#cf6fa8"),
    Technology("run.of.river|laufwasser|" + word("ror"), weather="water"),
    Technology("(?<![a-z])river|laufwasser|" + word("ror"), "#74c0b6", "water"),
    Technology(word("wave", "tidal"), picture="water", weather="water"),
    Technology("hydro(?!gen)|reservoir|wasserkraft", "#2e8b84", "water"),
    Technology("lignite|brown.?coal|braunkohle", "#7a4a2e", "factory", 0.407),
    Technology("coal|steinkohle", "#4a3c35", "factory", 0.336),
    # Not a boiler.
    Technology("(?<![a-z])(gas)?oil|diesel|heizöl", "#8a2f1f", "oil", 0.257),
    Technology("naphtha|methanol|fischer", picture="oil"),
    Technology("(?<!ve)gas(?!ol|if)|[oc]cgt|methan(?!ol|ation)", emits=0.198),
    Technology("(?<!ve)gas(?!ol|if)|[oc]cgt|methan(?!ol)", "#e07b39", "flame"),
    Technology("geothermal", "#b5473c"),
    Technology("heat|boiler|resistive", "#d1453b"),
)
"""The first one that fits a name and says what is asked for counts."""

ELECTRICITY = {"ac", "dc", "low voltage", "electricity"}
"""Energy carriers whose prices have a common mean."""


@lru_cache(4096)
def find(
    name: str, what: Literal["color", "picture", "emits", "weather"]
) -> str | float | None:
    for each in TECHNOLOGIES:
        value: str | float | None = getattr(each, what)
        if value is not None and re.search(each.words, name, re.IGNORECASE):
            return value
    return None
