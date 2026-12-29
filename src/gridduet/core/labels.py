"""What the attributes of PyPSA are called in plain words.

The views show these beside the names of PyPSA, so that nobody has to know those, and
everybody can still look them up. An attribute without an entry keeps its name alone.
"""

import re

BY_TYPE: dict[tuple[str, str], str] = {
    ("Bus", "x"): "Longitude",
    ("Bus", "y"): "Latitude",
    ("Bus", "carrier"): "Energy carrier",
    ("Line", "x"): "Reactance",
    ("Transformer", "x"): "Reactance",
    ("Line", "type"): "Line type",
    ("Transformer", "type"): "Transformer type",
    ("Transformer", "num_parallel"): "Parallel transformers",
    ("Line", "carrier"): "Type of current",
    ("Load", "p_set"): "Demand",
    ("GlobalConstraint", "type"): "Kind of limit",
    ("GlobalConstraint", "constant"): "Limit",
    ("GlobalConstraint", "sense"): "At most, at least or equal",
    ("GlobalConstraint", "carrier_attribute"): "Counts",
    ("Process", "bus0"): "Bus 0",
    ("Process", "bus1"): "Bus 1",
}
LABELS = {
    "name": "Name",
    "bus": "Bus",
    "bus0": "From bus",
    "bus1": "To bus",
    "carrier": "Technology",
    "unit": "Unit",
    "location": "Place",
    "v_nom": "Voltage",
    "r": "Resistance",
    "g": "Shunt conductance",
    "b": "Shunt susceptance",
    "length": "Length",
    "num_parallel": "Parallel circuits",
    "terrain_factor": "Terrain factor",
    "tap_ratio": "Tap ratio",
    "phase_shift": "Phase shift",
    "efficiency": "Efficiency",
    "efficiency_store": "Efficiency of charging",
    "efficiency_dispatch": "Efficiency of discharging",
    "standing_loss": "Loss per hour",
    "marginal_cost": "Running cost",
    "marginal_cost_quadratic": "Quadratic running cost",
    "marginal_cost_dispatch": "Cost of discharging",
    "marginal_cost_store": "Cost of charging",
    "marginal_cost_storage": "Cost of storing",
    "capital_cost": "Yearly investment cost",
    "overnight_cost": "Upfront investment",
    "fom_cost": "Fixed yearly cost",
    "discount_rate": "Interest rate",
    "build_year": "Year built",
    "lifetime": "Lifetime",
    "active": "In use",
    "max_hours": "Hours of storage",
    "inflow": "Inflow",
    "p_set": "Fixed power",
    "e_set": "Fixed energy",
    "e_initial": "Energy at the start",
    "e_cyclic": "Ends as it starts",
    "state_of_charge_initial": "Energy at the start",
    "cyclic_state_of_charge": "Ends as it starts",
    "e_sum_min": "Least energy in total",
    "e_sum_max": "Most energy in total",
    "committable": "Can be switched off",
    "start_up_cost": "Cost of a start",
    "shut_down_cost": "Cost of a stop",
    "stand_by_cost": "Cost of standing by",
    "min_up_time": "Shortest time on",
    "min_down_time": "Shortest time off",
    "ramp_limit_up": "Fastest rise",
    "ramp_limit_down": "Fastest fall",
    "co2_emissions": "CO₂ per MWh of fuel",
    "color": "Colour",
    "nice_name": "Shown name",
    "max_growth": "Most new capacity",
    "investment_period": "Investment period",
}
PATTERNS: tuple[tuple[str, str], ...] = (
    (r"[ps]_nom", "Capacity"),
    (r"e_nom", "Energy capacity"),
    (r"[pse]_nom_extendable", "Can expand"),
    (r"[pse]_nom_min", "Smallest capacity"),
    (r"[pse]_nom_max", "Largest capacity"),
    (r"[pse]_nom_mod", "Size of one unit"),
    (r"s_max_pu", "Highest loading"),
    (r"p_max_pu", "Availability"),
    (r"p_min_pu", "Lowest output"),
    (r"e_max_pu", "Highest level"),
    (r"e_min_pu", "Lowest level"),
    (r"bus(\d+)", r"Bus \1"),
    (r"efficiency(\d+)", r"Efficiency to bus \1"),
    (r"rate(\d+)", r"Rate at bus \1"),
)


def of(type_: str, attribute: str) -> str | None:
    """In plain words, or None if there are none."""
    found = BY_TYPE.get((type_, attribute)) or LABELS.get(attribute)
    if found:
        return found
    for pattern, label in PATTERNS:
        if match := re.fullmatch(pattern, attribute):
            return match.expand(label)
    return None
