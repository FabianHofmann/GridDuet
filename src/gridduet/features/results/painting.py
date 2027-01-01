"""The parts and groups of a chart: which are shown, their labels and colours."""

from collections.abc import Sequence
from typing import Any, TypedDict

import pandas as pd
import pypsa

from gridduet.core import groups
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.parts import Dimension
from gridduet.features.results import carriers
from gridduet.features.results.cases import Comparison
from gridduet.features.results.facts import ORIGIN, Rows
from gridduet.features.results.metrics import Side

MOST_PARTS = 8
"""More colours than this are hard to tell apart, so the smallest are summed up."""
REST = "\0other"
"""The key of what is summed up."""
NEGLIGIBLE = 1e-6
"""Smaller shares of the largest value come from the tolerance of the solver."""
ACCENT = "#c2491d"
PLAIN = {"Demand": "#7d7168", "Line": "#d8cbbb", "Transformer": "#c7b8a5"}
"""Colours for what has no carrier of its own, apart from the grey of the rest."""


DRAWING = {"color", "is_sum"}


def without_drawing(s: Any, answer: Any) -> Any:
    """What an agent needs of an answer that the page draws: no colours, and no label
    that only repeats the name. The numbers stay exact: without a digit of an optimal
    capacity, a network that has it fixed may have no solution."""
    if isinstance(answer, dict):
        names = [answer.get(key) for key in ("key", "carrier", "name")]
        return {
            key: without_drawing(s, value)
            for key, value in answer.items()
            if key not in DRAWING
            and not (key == "label" and value in names)
            # The coordinates on the map. The place of a price has a name.
            and not (key == "place" and isinstance(value, list))
        }
    if isinstance(answer, list):
        return [without_drawing(s, each) for each in answer]
    return answer


ORIGINS = {
    "new": ("New", "#f47230"),
    "expanded": ("Expanded", "#f2a600"),
    "existing": ("Existing", "#7d7168"),
    "": ("Without a capacity", carriers.OTHER),
}
"""What the run has built, and what was there before."""


class GroupKey(TypedDict):
    key: str
    label: str
    color: str


class Part(GroupKey):
    side: Side | None
    """Of an energy balance: whether it is supplied or withdrawn, which is negative.
    The same part can follow for the other side."""


class Painter:
    """Labels and colours of the groups of one kind."""

    def __init__(
        self, networks: Sequence[Rows], colors: pypsa.Network, key: str
    ) -> None:
        self.networks, self.colors, self.key = networks, colors, key
        # A group of the user can have the same name.
        self.is_built_in = not any(
            key in {*known.regions, *known.labels} for known in networks
        )

    def owner(self, carrier: str, first: Sequence[pypsa.Network] = ()) -> pypsa.Network:
        """The first network that has the carrier."""
        ns = [*first, *(known.n for known in self.networks)]
        return next((n for n in ns if carrier in n.carriers.index), ns[0])

    def __call__(self, names: list[str]) -> list[GroupKey]:
        return [
            {"key": name, "label": self.label(name), "color": color}
            for name, color in zip(names, self.paint(names), strict=True)
        ]

    def label(self, name: str) -> str:
        if name == REST:
            return "Other"
        if self.key in {"carrier", "bus_carrier"}:
            # The shown network first, because the user edits that one.
            shown = [self.colors, *(known.n for known in self.networks)]
            own = (carriers.own_label(n, name) for n in shown)
            return next(filter(None, own), name) or "No carrier"
        if self.key == ORIGIN and self.is_built_in:
            return ORIGINS[name][0]
        return self.given(name, "nice_name") or name or "None"

    def given(self, name: str, column: str) -> str:
        """What the table of an added group says about a label, or an empty text."""
        # The shown network first, because the user edits that one.
        for n in (self.colors, *(known.n for known in self.networks)):
            if self.key in groups.custom(n):
                labels = groups.table(n, self.key)
                if column in labels and name in labels.index:
                    value = labels.at[name, column]
                    if isinstance(value, str) and value:
                        return value
        return ""

    def paint(self, names: list[str]) -> list[str]:
        shown = [self.colors, *(known.n for known in self.networks)]
        if self.key in {"carrier", "bus_carrier"}:
            found = [
                PLAIN.get(name)
                or next(filter(None, (carriers.own_color(n, name) for n in shown)), "")
                or carriers.color(self.colors, name)
                for name in names
            ]
        elif self.key == "type":
            found = [
                CATALOGUE[name].color if name in CATALOGUE else carriers.OTHER
                for name in names
            ]
        elif self.key == ORIGIN and self.is_built_in:
            found = [ORIGINS.get(name, ORIGINS[""])[1] for name in names]
        else:
            # The same group keeps its colour with another filter, if colours suffice.
            everything = sorted(
                {
                    str(name)
                    for known in self.networks
                    for name in known.rows[self.key].dropna().unique()
                }
            )
            palette = carriers.PALETTE
            is_known = len(everything) <= len(palette) and {*names} <= {*everything}
            order = everything if is_known else names
            place = {name: i for i, name in enumerate(order)}
            found = [
                color
                if carriers.IS_COLOR.fullmatch(color := self.given(name, "color"))
                else palette[place.get(name, 0) % len(palette)]
                for name in names
            ]
        return [
            carriers.OTHER if name == REST else color
            for name, color in zip(names, found, strict=True)
        ]


def keep_largest(sizes: pd.Series, most: int) -> dict[str, str]:
    """Names in the order of their size. The smallest ones become the rest."""
    order = [str(name) for name in sizes.sort_values(ascending=False).index]
    if len(order) <= most:
        return {name: name for name in order}
    return {name: name if i < most - 1 else REST for i, name in enumerate(order)}


def paint_case(compared: Comparison, dimension: Dimension, index: int) -> GroupKey:
    """A network, a scenario or a period as a group of a chart."""
    key = compared.cases[index].of(dimension)
    color = compared.paint(dimension, key)
    return {"key": key, "label": compared.title(dimension, key), "color": color}
