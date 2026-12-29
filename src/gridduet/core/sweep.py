"""A sensitivity: one optimization for each of several values of one input."""

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, TypedDict

import pandas as pd
import pypsa

from gridduet.core import grid, parts
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError, Change
from gridduet.core.runs import Step

MOST_VALUES = 25
"""All of the results stay in memory."""


class SweepRun(TypedDict):
    name: str
    """The value as text. It says which run to show, see show_cases."""
    value: float
    status: Literal["waiting", "running", "solved", "failed", "cancelled"]
    message: str


class SweepInfo(TypedDict):
    """One optimization for each of several values, see run_sensitivity."""

    id: int
    title: str
    """What was changed, such as the name of a limit."""
    unit: str
    type: ComponentType
    attribute: str
    change: Change
    names: list[str] | None
    scenario: str | None
    runs: list[SweepRun]
    now: str | None
    """The run with the value that the network had when they were started. Its results
    became those of the network."""
    is_apart: bool
    """The network has results of its own, which are those of no run."""
    outdated: bool
    """The network has changed since."""


@dataclass
class Setup:
    """What to change, and to which values."""

    type: ComponentType
    attribute: str
    change: Change
    values: list[float]
    names: list[str] | None = None
    scenario: str | None = None


@dataclass
class OneRun:
    name: str
    value: float
    step: Step
    solved: pypsa.Network | None = None
    solved_at: str | None = None
    carried_state_id: int | None = None
    """The state whose shapes and labels its results have."""


@dataclass
class Sweep:
    id: int
    setup: Setup
    title: str
    unit: str
    now: str | None
    state_id: int
    runs: list[OneRun]
    run_key: str | None = None
    """Of the run `now`, whose results the network got, too."""
    before: "Sweep | None" = None
    """Only while it waits: the one to go back to if it never starts."""

    def follow(self, n: pypsa.Network) -> None:
        """Say what is varied as the network is now, unless a part of that is gone."""
        setup, known = self.setup, set(grid.names(n, self.setup.type))
        is_known = setup.scenario is None or setup.scenario in n.scenarios
        if is_known and known and known.issuperset(names_in(n, setup)):
            self.title, self.unit = title(n, setup), unit(n, setup)
            self.now = run_now(n, setup)

    def rename(self, type_: str, old: str, new: str) -> None:
        if self.setup.type == type_ and self.setup.names is not None:
            names = [new if name == old else name for name in self.setup.names]
            self.setup.names = names

    @property
    def solved(self) -> dict[str, pypsa.Network]:
        return {run.name: run.solved for run in self.runs if run.solved is not None}


def name_of(change: Change, value: float) -> str:
    """Never with an exponent, as the page writes it, too."""
    rounded = Decimal(f"{value:.10g}")
    if change == "multiply":
        return f"× {rounded:,f}"  # noqa: RUF001
    if change == "add":
        return f"{rounded:+,f}"
    return f"{rounded:,f}"


def names_in(n: pypsa.Network, setup: Setup) -> list[str]:
    return list(grid.names(n, setup.type)) if setup.names is None else setup.names


def apply(n: pypsa.Network, setup: Setup, value: float) -> None:
    grid.change_values(
        n,
        setup.type,
        setup.attribute,
        names_in(n, setup),
        setup.change,
        value,
        setup.scenario,
    )


def check(n: pypsa.Network, setup: Setup) -> None:
    """Say what is wrong before anything runs."""
    if setup.scenario is not None and setup.scenario not in n.scenarios:
        raise ActionError(f"There is no scenario '{setup.scenario}'.")
    chosen = names_in(n, setup)
    if not chosen:
        raise ActionError(f"There is no {setup.type}.")
    for name in chosen:
        grid.require(n, setup.type, name)
    attrs = grid.inputs(n, setup.type)
    is_known = setup.attribute in attrs.index
    kind = grid.value_kind(attrs.at[setup.attribute, "dtype"]) if is_known else None
    if kind not in {"number", "integer"}:
        raise ActionError(
            f"{setup.type} has no input number '{setup.attribute}'. See describe_type."
        )
    if not all(math.isfinite(value) for value in setup.values):
        raise ActionError("Give finite numbers.")
    names = [name_of(setup.change, value) for value in setup.values]
    if twice := next((name for name in names if names.count(name) > 1), None):
        raise ActionError(f"The value {twice} is there twice.")
    if not 2 <= len(names) <= MOST_VALUES:
        raise ActionError(f"Give 2 to {MOST_VALUES} values, not {len(names)}.")
    for value in setup.values:
        grid.coerce(setup.attribute, kind, value)
    # All else does not depend on the value. A copy for each takes long if n is large.
    apply(parts.copy_network(n), setup, setup.values[0])


def value_now(n: pypsa.Network, setup: Setup) -> float | None:
    """The value that leaves the network as it is, if there is one."""
    if setup.change != "set":
        return 1.0 if setup.change == "multiply" else 0.0
    c, chosen = grid.components(n, setup.type), names_in(n, setup)
    values, series = c.static[setup.attribute], c.dynamic.get(setup.attribute)
    if n.has_scenarios:
        if setup.scenario is not None:
            values = values.xs(setup.scenario, level="scenario")
        values = values[values.index.get_level_values("name").isin(chosen)]
    else:
        values = values[chosen]
    if series is not None:
        # The other scenarios have a column as well, see `complete`.
        varying = series.columns.get_level_values("name")
        if varying.isin(chosen).any():
            return None
    found = values.astype(float).unique()
    return float(found[0]) if len(found) == 1 else None


def run_now(n: pypsa.Network, setup: Setup) -> str | None:
    now = value_now(n, setup)
    if now is None:
        return None
    same = (v for v in setup.values if math.isclose(v, now, rel_tol=1e-12))
    return next((name_of(setup.change, value) for value in same), None)


def table_of(n: pypsa.Network, type_: ComponentType) -> pd.DataFrame:
    """The constant values, in the first of several scenarios."""
    table = grid.components(n, type_).static
    return table.xs(n.scenarios[0], level="scenario") if n.has_scenarios else table


def title(n: pypsa.Network, setup: Setup) -> str:
    chosen, everything = names_in(n, setup), list(grid.names(n, setup.type))
    is_limit = setup.type == "GlobalConstraint" and setup.attribute == "constant"
    if is_limit and len(chosen) == 1:
        return chosen[0]
    many = CATALOGUE[setup.type].plural.replace("_", " ")
    if len(chosen) == 1:
        what = chosen[0]
    elif carrier := technology(n, setup):
        what = carrier
    elif len(chosen) == len(everything):
        what = f"all {many}"
    else:
        what = f"{len(chosen)} {many}"
    where = "" if setup.scenario is None else f" in {setup.scenario}"
    return f"{setup.attribute} of {what}{where}"


def technology(n: pypsa.Network, setup: Setup) -> str | None:
    """The carrier of the components, if they are all that have it."""
    table = table_of(n, setup.type)
    if "carrier" not in table:
        return None
    chosen = names_in(n, setup)
    found = table.carrier[chosen].unique()
    if len(found) != 1 or not found[0]:
        return None
    is_whole = set(table.index[table.carrier == found[0]]) == set(chosen)
    return str(found[0]) if is_whole else None


def unit(n: pypsa.Network, setup: Setup) -> str:
    if setup.change == "multiply":
        return ""
    if setup.type == "GlobalConstraint":
        table = table_of(n, setup.type)
        kinds = set(table.carrier_attribute[names_in(n, setup)])
        # All types of limits have the same carrier_attribute by default.
        is_known = (
            setup.attribute == "constant"
            and len(kinds) == 1
            and set(table.type[names_in(n, setup)]) == {"primary_energy"}
        )
        return unit_of_emissions(n, kinds.pop()) if is_known else ""
    known = grid.inputs(n, setup.type).unit[setup.attribute]
    return "" if pd.isna(known) else str(known)


def unit_of_emissions(n: pypsa.Network, attribute: str) -> str:
    """What an attribute of the carriers counts for each MWh, such as t.

    Only PyPSA says so. An attribute that the author has added has no unit.
    """
    known = grid.inputs(n, "Carrier").unit.get(attribute)
    amount = str(known).removesuffix("/MWh")
    if pd.isna(known) or amount == str(known):
        return ""
    return "t" if amount == "tonnes" else amount
