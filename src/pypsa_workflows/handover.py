"""Carry results of one optimisation into the inputs of the next one."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

import pandas as pd
import pypsa
from pypsa.components.types import all_components

Destination = Literal["set", "min", "max", "ref"]

#: All types of components. A network lists only those that it has some of.
KINDS = tuple(kind.name for kind in all_components.values())
CAPACITIES = ("p_nom", "s_nom", "e_nom")
#: Which destinations each variable has. The data model says how strong each one is.
DESTINATIONS: Mapping[str, tuple[Destination, ...]] = {
    **dict.fromkeys(CAPACITIES, ("set", "min", "max")),
    "p": ("set", "ref"),
    "e": ("set",),
    "state_of_charge": ("set",),
    "p_dispatch": ("set",),
    "p_store": ("set",),
}
#: Links and processes have their dispatch at the first port.
AT_FIRST_PORT = ("Link", "Process")
#: Its `p` is no variable, so its demand is never overwritten.
NOT_OPTIMISED = ("Load",)


@dataclass(frozen=True, init=False)
class Handover:
    """Rules that say which results become which inputs.

    Each keyword names a variable, and each value where its result goes: ``"set"`` fixes
    it, ``"min"`` and ``"max"`` bound it, and ``"ref"`` penalises deviations from it.

    Examples
    --------
    >>> Handover(p_nom="set", s_nom="min")
    Handover(p_nom='set', s_nom='min')
    """

    rules: Mapping[str, Destination]
    components: tuple[str, ...] | None

    def __init__(
        self, *, components: Sequence[str] | None = None, **rules: Destination
    ) -> None:
        for variable, destination in rules.items():
            if variable not in DESTINATIONS:
                known = ", ".join(DESTINATIONS)
                msg = f"'{variable}' cannot be handed over, only {known}."
                raise ValueError(msg)
            if destination not in DESTINATIONS[variable]:
                known = ", ".join(DESTINATIONS[variable])
                msg = f"'{variable}' can be handed over to {known}, not {destination}."
                raise ValueError(msg)
        if isinstance(components, str):
            components = [components]
        object.__setattr__(self, "rules", MappingProxyType(dict(rules)))
        object.__setattr__(
            self, "components", None if components is None else tuple(components)
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Handover:
        """Read the rules as they are in a recipe, such as ``{p_nom: set}``."""
        return cls(**data)

    def to_dict(self) -> dict[str, Any]:
        """Return the rules as plain data."""
        only = {} if self.components is None else {"components": list(self.components)}
        return {**self.rules, **only}

    def __bool__(self) -> bool:
        return bool(self.rules)

    def __hash__(self) -> int:
        return hash((tuple(sorted(self.rules.items())), self.components))

    def __repr__(self) -> str:
        given = [f"{name}={value!r}" for name, value in self.to_dict().items()]
        return f"Handover({', '.join(given)})"

    def destinations(self, n: pypsa.Network) -> list[tuple[str, str, str]]:
        """List the component, the variable and the input of all that is written.

        Raises
        ------
        ValueError
            If a rule matches no type of component.
        """
        names = KINDS if self.components is None else self.components
        if unknown := sorted(set(names).difference(KINDS)):
            msg = f"PyPSA has no component {', '.join(map(repr, unknown))}."
            raise ValueError(msg)
        chosen = [n.components[name] for name in names]
        found = []
        for variable, destination in self.rules.items():
            attribute = f"{variable}_{destination}"
            matching = [
                (c.name, variable, attribute)
                for c in chosen
                if c.name not in NOT_OPTIMISED
                and result_of(c.name, variable) in c.defaults.index
                and attribute in c.defaults.index
                and c.defaults.status[attribute].startswith("Input")
            ]
            if not matching:
                only = f" of {', '.join(self.components)}" if self.components else ""
                msg = f"PyPSA has no input '{attribute}'{only} to hand over to."
                raise ValueError(msg)
            found += matching
        return found


def result_of(component: str, variable: str) -> str:
    """Return the output that has the result of a variable."""
    if variable in CAPACITIES:
        return f"{variable}_opt"
    return "p0" if variable == "p" and component in AT_FIRST_PORT else variable


def solved_snapshots(n: pypsa.Network) -> pd.Index:
    """Return the snapshots of the last optimisation, or all if it is not known."""
    model = getattr(n, "_model", None)
    if model is None or "snapshots" not in model.parameters:
        return n.snapshots
    chosen = model.parameters.snapshots.to_index()
    return n.snapshots[n.snapshots.isin(chosen)]


def apply_handover(
    n: pypsa.Network,
    handover: Handover,
    source: pypsa.Network | None = None,
    snapshots: pd.Index | None = None,
) -> None:
    """Write results into the inputs of a network, in place.

    In PyPSA, this would be ``n.optimize.apply_handover(handover, source, snapshots)``.

    Capacities are written for assets that were extendable and active in the solved
    network, and series for active assets in solved snapshots. All else stays.

    Parameters
    ----------
    n
        The network that receives the values.
    handover
        The rules.
    source
        The solved network, by default `n` itself. Assets are aligned by their name.
    snapshots
        The snapshots that were solved, by default those of the model of `source`.
    """
    source = n if source is None else source
    if list(source.scenarios) != list(n.scenarios):
        msg = "Both networks need the same scenarios to hand over results."
        raise ValueError(msg)
    if snapshots is None:
        snapshots = solved_snapshots(source)
    if len(snapshots.difference(n.snapshots)):
        msg = "The network has not all of the snapshots that were solved."
        raise ValueError(msg)
    for component, variable, attribute in handover.destinations(n):
        if source.components[component].static.empty:
            continue
        if variable in CAPACITIES:
            _write_capacities(n, source, component, variable, attribute)
        else:
            _write_series(n, source, component, variable, attribute, snapshots)


def _write_capacities(
    n: pypsa.Network,
    source: pypsa.Network,
    component: str,
    variable: str,
    attribute: str,
) -> None:
    c, solved = n.components[component], source.components[component]
    chosen = solved.extendables.intersection(solved.active_assets)
    if missing := list(chosen.difference(c.extendables)):
        msg = f"{component} {missing} must be extendable to receive '{attribute}'."
        raise ValueError(msg)
    rows = solved.static.index[_names(solved.static.index).isin(chosen)]
    values = solved.static.loc[rows, f"{variable}_opt"]
    c.static.loc[rows, attribute] = values.astype(float)


def _write_series(
    n: pypsa.Network,
    source: pypsa.Network,
    component: str,
    variable: str,
    attribute: str,
    snapshots: pd.Index,
) -> None:
    c, solved = n.components[component], source.components[component]
    result = solved.dynamic[result_of(component, variable)]
    columns = result.columns[_names(result.columns).isin(solved.active_assets)]
    if missing := list(columns.difference(c.static.index)):
        msg = f"The network has no {component} {missing} to receive '{attribute}'."
        raise ValueError(msg)
    if columns.empty:
        return
    before = c.dynamic[attribute]
    # Cells outside of the solved snapshots keep what they had, also a constant.
    constant = c.static.loc[columns, attribute]
    written = pd.DataFrame(
        {column: constant[column] for column in columns}, index=n.snapshots, dtype=float
    )
    written.columns = columns
    varying = before.columns.intersection(columns)
    written[varying] = before[varying]
    written.loc[snapshots] = result.loc[snapshots, columns].to_numpy(copy=True)
    others = before[before.columns.difference(columns, sort=False)]
    joined = pd.concat([others, written], axis=1) if len(others.columns) else written
    joined.columns.name, joined.index.name = before.columns.name, before.index.name
    if isinstance(before.columns, pd.MultiIndex):
        joined.columns = joined.columns.set_names(before.columns.names)
    c.dynamic[attribute] = joined


def _names(index: pd.Index) -> pd.Index:
    """Return the names of the assets, also if there are scenarios."""
    return index.get_level_values("name")
