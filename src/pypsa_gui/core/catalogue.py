"""The component types that the application shows and edits.

To support another type of PyPSA, add an entry. Attributes, units and defaults come
from PyPSA itself.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal


@dataclass(frozen=True)
class ComponentInfo:
    plural: str
    """Name of the component table in PyPSA."""
    symbol: str
    """Short label on the map and in the schematic."""
    color: str
    main_attributes: tuple[str, ...]
    """Shown first in the inspector, in this order."""
    result_series: tuple[str, ...]
    """Outputs that the results show over time."""


CATALOGUE: dict[str, ComponentInfo] = {
    "Bus": ComponentInfo(
        plural="buses",
        symbol="B",
        color="#1f2937",
        main_attributes=("x", "y", "v_nom", "carrier"),
        result_series=("marginal_price",),
    ),
    "Line": ComponentInfo(
        plural="lines",
        symbol="L",
        color="#64748b",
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
    ),
    "Generator": ComponentInfo(
        plural="generators",
        symbol="G",
        color="#257de0",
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
    ),
    "Load": ComponentInfo(
        plural="loads",
        symbol="L",
        color="#f47230",
        main_attributes=("bus", "p_set"),
        result_series=("p",),
    ),
    "Store": ComponentInfo(
        plural="stores",
        symbol="S",
        color="#00b894",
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
    ),
}

if TYPE_CHECKING:
    ComponentType = str
else:
    ComponentType = Literal[tuple(CATALOGUE)]
