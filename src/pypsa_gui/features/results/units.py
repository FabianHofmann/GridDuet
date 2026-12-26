"""What the numbers of a bus count. PyPSA assumes MW, but a bus can say otherwise.

A network with carbon has buses in tonnes, where a flow is in t/h and not in MW. The
column `unit` of the buses says so, such as `t_co2` or `MWh_LHV`.
"""

import re

import pandas as pd
import pypsa

ENERGY = "MWh"
ENERGIES = ("kWh", "MWh", "GWh", "TWh")


def amount(unit: object) -> str:
    """What adds up over time at a bus, such as MWh or t, without what it is of."""
    text = re.split(r"[_\s/-]", unit.strip())[0] if isinstance(unit, str) else ""
    if text in {"", "None", "nan"}:
        return ENERGY
    # Also `mwh`, `MWhel` or `GWth`.
    energy = re.fullmatch(r"([kmgt])wh?(el|th|lhv|hhv)?", text, re.IGNORECASE)
    if energy:
        prefix = energy[1].lower()
        return f"{prefix if prefix == 'k' else prefix.upper()}Wh"
    return text


def factor(old: str, new: str) -> float | None:
    """How much of one unit is one of another, such as 1000 kWh for a MWh."""
    if old == new:
        return 1.0
    if old not in ENERGIES or new not in ENERGIES:
        return None
    return float(1000.0 ** (ENERGIES.index(old) - ENERGIES.index(new)))


def rate(amount: str) -> str:
    """The unit of a flow, such as MW or t/h."""
    return amount.removesuffix("h") if amount.endswith("Wh") else f"{amount}/h"


def adapt(unit: str, amount: str) -> str:
    """Another unit for what is in MW, in MWh or per MWh by default."""
    return re.sub(
        r"\bMWh?\b",
        lambda found: amount if found[0] == ENERGY else rate(amount),
        unit,
    )


def common(amounts: pd.Series) -> str:
    """The unit of most, and MWh if there are as many of these."""
    counts = amounts.value_counts()
    if counts.empty or counts.get(ENERGY, 0) == counts.max():
        return ENERGY
    return str(counts.index[0])


def preferred(amounts: pd.Series) -> str:
    """MWh if there is any, and else the unit of most.

    So a chart keeps its unit when a filter leaves a part of what it shows.
    """
    return ENERGY if (amounts == ENERGY).any() else common(amounts)


def of_buses(n: pypsa.Network, buses: pd.Series) -> pd.Series:
    """The unit at each of these buses."""
    if "unit" not in n.buses:
        return pd.Series(ENERGY, index=buses.index, dtype=object)
    known = {unit: amount(unit) for unit in n.buses.unit.unique()}
    return buses.map(n.buses.unit.map(known)).fillna(ENERGY).astype(object)
