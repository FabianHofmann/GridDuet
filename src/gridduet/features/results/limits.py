"""What the limits of a network cost: the price of carbon, for example."""

import re

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.grid import components
from gridduet.core.groups import first_scenario
from gridduet.core.sweep import unit_of_emissions

UNITS = {
    "transmission_volume_expansion_limit": "MW km",
    "transmission_expansion_cost_limit": "unit",
    "tech_capacity_expansion_limit": "MW",
}
"""Of limits on capacities, also on those of a CO2 pipeline."""


def limits(n: pypsa.Network) -> pd.DataFrame:
    """Those that a run has a shadow price of, one row for each."""
    static = first_scenario(n, components(n, "GlobalConstraint").static)
    return static[static.type != "flow_based"] if len(static) else static


def prices(n: pypsa.Network) -> pd.Series:
    """How much the total cost rises if a limit is tighter by one unit."""
    found = limits(n)
    # PyPSA has a minus where a larger limit makes the network cheaper.
    sign = np.where(found.sense == ">=", 1.0, -1.0)
    return pd.Series(found.mu.to_numpy(float) * sign + 0.0, index=found.index)


def unit_of(n: pypsa.Network, limit: pd.Series) -> str:
    """What a limit counts, such as t of CO2."""
    kind, counts = str(limit.type), str(limit.carrier_attribute)
    if kind == "primary_energy" and (known := unit_of_emissions(n, counts)):
        return known
    if kind in UNITS:
        return UNITS[kind]
    # Other tools have their own kinds, such as `co2_atmosphere`.
    if re.search(r"co2|carbon", f"{kind} {counts} {limit.name}", re.IGNORECASE):
        return "t"
    return "MWh" if kind == "operational_limit" else "unit"
