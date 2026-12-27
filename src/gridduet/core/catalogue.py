"""The component types that the application shows and edits.

To support another type of PyPSA, add an entry. Attributes, units and defaults come
from PyPSA itself.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

Measure = Literal["price", "loading", "level", "energy"]
"""Mean price, highest share of the capacity, highest stored energy, or total energy."""


@dataclass(frozen=True)
class ComponentInfo:
    plural: str
    """Name of the component table in PyPSA."""
    symbol: str
    """Short label on the map and in the schematic."""
    color: str
    """Related types share a colour, because few colours are easy to tell apart. The
    symbol tells them apart."""
    main_attributes: tuple[str, ...]
    """Shown first in the table and for a new component, in this order."""
    result_series: tuple[str, ...]
    """Outputs that the results show over time."""
    capacity: str | None = None
    """The attribute with the size of the component."""
    measure: tuple[Measure, str] | None = None
    """What the result table shows, and the output it comes from."""
    outdated: bool = False
    """PyPSA is going to remove it. Existing ones can be edited, but the GUI does not
    offer new ones."""


GRID = "#8195ab"
CONVERSION = "#2f6db5"
STORAGE = "#0f9a83"
OTHER = "#7a6f66"

CATALOGUE: dict[str, ComponentInfo] = {
    "Bus": ComponentInfo(
        plural="buses",
        symbol="B",
        color="#2f4d6e",
        main_attributes=("x", "y", "v_nom", "carrier"),
        result_series=("marginal_price",),
        measure=("price", "marginal_price"),
    ),
    "Line": ComponentInfo(
        plural="lines",
        symbol="L",
        color=GRID,
        main_attributes=(
            "bus0",
            "bus1",
            "s_nom",
            "x",
            "r",
            "length",
            "s_nom_extendable",
            "capital_cost",
        ),
        result_series=("p0",),
        capacity="s_nom",
        measure=("loading", "p0"),
    ),
    "Transformer": ComponentInfo(
        plural="transformers",
        symbol="T",
        color=GRID,
        main_attributes=(
            "bus0",
            "bus1",
            "s_nom",
            "x",
            "r",
            "tap_ratio",
            "phase_shift",
            "s_nom_extendable",
            "capital_cost",
        ),
        result_series=("p0",),
        capacity="s_nom",
        measure=("loading", "p0"),
    ),
    "Link": ComponentInfo(
        plural="links",
        symbol="⇄",
        color=CONVERSION,
        main_attributes=(
            "bus0",
            "bus1",
            "carrier",
            "p_nom",
            "efficiency",
            "p_min_pu",
            "marginal_cost",
            "p_nom_extendable",
            "capital_cost",
        ),
        result_series=("p0", "p1"),
        capacity="p_nom",
        measure=("loading", "p0"),
    ),
    "Process": ComponentInfo(
        plural="processes",
        symbol="P",
        color=CONVERSION,
        main_attributes=(
            "bus0",
            "bus1",
            "carrier",
            "p_nom",
            "rate0",
            "rate1",
            "marginal_cost",
            "p_nom_extendable",
            "capital_cost",
        ),
        result_series=("p", "p0", "p1"),
        capacity="p_nom",
        measure=("loading", "p"),
    ),
    "Generator": ComponentInfo(
        plural="generators",
        symbol="G",
        color="#d0801a",
        main_attributes=(
            "bus",
            "carrier",
            "p_nom",
            "marginal_cost",
            "p_max_pu",
            "p_nom_extendable",
            "capital_cost",
        ),
        result_series=("p",),
        capacity="p_nom",
        measure=("energy", "p"),
    ),
    "Load": ComponentInfo(
        plural="loads",
        symbol="L",
        color="#84407f",
        main_attributes=("bus", "p_set"),
        result_series=("p",),
    ),
    "Store": ComponentInfo(
        plural="stores",
        symbol="S",
        color=STORAGE,
        main_attributes=(
            "bus",
            "carrier",
            "e_nom",
            "max_hours",
            "e_cyclic",
            "e_initial",
            "efficiency_store",
            "efficiency_dispatch",
            "marginal_cost",
            "e_nom_extendable",
            "capital_cost",
        ),
        result_series=("p", "e"),
        capacity="e_nom",
        measure=("level", "e"),
    ),
    "StorageUnit": ComponentInfo(
        plural="storage_units",
        symbol="U",
        color=STORAGE,
        main_attributes=(
            "bus",
            "carrier",
            "p_nom",
            "max_hours",
            "cyclic_state_of_charge",
            "state_of_charge_initial",
            "efficiency_store",
            "efficiency_dispatch",
            "inflow",
            "marginal_cost",
            "p_nom_extendable",
            "capital_cost",
        ),
        result_series=("p", "state_of_charge"),
        capacity="p_nom",
        measure=("level", "state_of_charge"),
        outdated=True,
    ),
    "ShuntImpedance": ComponentInfo(
        plural="shunt_impedances",
        symbol="Z",
        color=GRID,
        main_attributes=("bus", "g", "b"),
        result_series=(),
    ),
    "Carrier": ComponentInfo(
        plural="carriers",
        symbol="C",
        color=OTHER,
        main_attributes=("nice_name", "color", "co2_emissions", "max_growth"),
        result_series=(),
    ),
    "GlobalConstraint": ComponentInfo(
        plural="global_constraints",
        symbol="≤",
        color=OTHER,
        main_attributes=("type", "carrier_attribute", "sense", "constant"),
        result_series=(),
    ),
}

if TYPE_CHECKING:
    ComponentType = str
else:
    ComponentType = Literal[tuple(CATALOGUE)]
