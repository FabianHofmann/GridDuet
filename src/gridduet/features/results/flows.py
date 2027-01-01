"""The energy flows of a network, from its sources over each carrier to its uses.

There are two kinds of nodes: the energy carriers, and the technologies that give energy
to them or take it. What a technology gives to a carrier and takes from the same one,
such as a battery, cancels out. Its losses are left.
"""

from collections.abc import Sequence
from typing import Literal, TypedDict

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.grid import ActionError
from gridduet.core.refs import Shown
from gridduet.features.results import units
from gridduet.features.results.carriers import OTHER
from gridduet.features.results.cases import DIMENSIONS, Case, Comparison, add_up
from gridduet.features.results.facts import Facts, Rows, component_of
from gridduet.features.results.metrics import METRICS
from gridduet.features.results.painting import (
    NEGLIGIBLE,
    REST,
    GroupKey,
    Painter,
    keep_largest,
)
from gridduet.features.results.picking import (
    COMPOSITES,
    Counted,
    Where,
    by_composite,
    check,
    counted,
    pick,
    require_cases,
)
from gridduet.features.results.tables import Head

MOST_FLOWS = 20
"""More technologies are hard to tell apart."""
LOSSES, GAINS = "\0losses", "\0gains"
BESIDE = {LOSSES: "Losses", GAINS: "From the surroundings"}
METRIC = "energy_balance"

NodeKind = Literal["energy", "technology", "losses", "gains"]


class FlowNode(GroupKey):
    kind: NodeKind
    """An energy carrier, a technology, or what is lost or gained on the way."""
    value: float
    """What flows through it: the larger one of what comes in and what goes out."""
    groups: dict[str, list[str]] | None
    """What finds its components. Null for what is summed up."""


class FlowLink(TypedDict):
    source: str
    """The `key` of a node."""
    target: str
    value: float


class EnergyFlows(Head):
    label: str
    unit: str
    other_units: list[str]
    """What is counted in these is left out, because it cannot be added."""
    cases: list[str]
    notes: list[str]
    nodes: list[FlowNode]
    """The largest first."""
    links: list[FlowLink]
    left_out: int
    """How many technologies `Other` sums up."""


def require_technologies(everywhere: Sequence[Rows], group_by: str) -> None:
    """A place or an energy carrier would be on both sides of a flow."""
    places = {
        "bus",
        "bus_carrier",
        *(key for each in everywhere for key in each.regions),
    }
    if group_by in places or group_by in DIMENSIONS:
        raise ActionError(
            f"The energy flows cannot be grouped by {group_by}. Use carrier, type or "
            "a group of technologies."
        )


def energy_flows(
    compared: Comparison,
    colors: pypsa.Network,
    group_by: str,
    where: Where | None,
    chosen: list[Shown] | None,
    most: int = MOST_FLOWS,
) -> dict[str, object]:
    info = METRICS[METRIC]
    everywhere = compared.each_network
    require_technologies(everywhere, group_by)
    compared = require_cases(info, compared, group_by)
    if len(compared.cases) > 1:
        raise ActionError("The energy flows have room for one case.")
    case = compared.cases[0]
    check(everywhere, group_by, *(where or {}))

    def picked(where: Where | None, only: bool) -> Counted:
        found = []
        for source in case.sources:
            refs = compared.chosen_in(source.known, chosen) if only else None
            rows = pick(source.known, info, where, refs, group_by)
            found.append((source.known, by_composite(METRIC, rows, group_by)))
        return counted(info, found)

    shown, everything = picked(where, only=True), picked(None, only=False)
    nets = summed(case, shown.rows, group_by)
    # What goes on beyond a filter is no loss.
    all_ends = [
        same_parts(rows, seen, group_by)
        for rows, seen in zip(everything.rows, shown.rows, strict=True)
    ]
    is_alike = everything.amount == shown.amount
    whole: dict[tuple[str, str], float] = {}
    for (_, *key), value in summed(
        case, all_ends if is_alike else shown.rows, group_by
    ).items():
        whole[key[0], key[1]] = whole.get((key[0], key[1]), 0.0) + value
    largest = max((abs(value) for value in nets.values()), default=0.0)
    nets = {k: v for k, v in nets.items() if abs(v) > NEGLIGIBLE * largest}

    # A generator and a power plant can have the same carrier, and are not the same.
    by_type: dict[str, set[str]] = {}
    technologies: dict[tuple[str, str], dict[str, float]] = {}
    for (energy, name, type_), value in nets.items():
        by_type.setdefault(name, set()).add(type_)
        technologies.setdefault((name, type_), {})[energy] = value
    sizes = {
        node_of(*pair): sum(map(abs, one.values()))
        for pair, one in technologies.items()
    }
    kept = keep_largest(pd.Series(sizes, dtype=float), most + 1)

    links: dict[tuple[str, str], float] = {}
    """From the first to the second, or back if it is negative."""
    groups: dict[str, tuple[str, str]] = {}
    for pair, one in technologies.items():
        node = kept[node_of(*pair)]
        groups[node] = pair
        ends = {energy_node(energy): -value for energy, value in one.items()}
        lost = -whole.get(pair, 0.0)
        # What only gives or only takes is where energy comes from, or where it ends.
        is_between = min(one.values()) < 0 < max(one.values())
        if is_between and abs(lost) > NEGLIGIBLE * largest:
            ends[LOSSES if lost > 0 else GAINS] = -lost
        for other, value in ends.items():
            links[other, node] = links.get((other, node), 0.0) + value
    flows = [
        (other, node, value) if value > 0 else (node, other, -value)
        for (other, node), value in links.items()
        if value
    ]
    flows.sort(key=lambda flow: -flow[2])
    energies = {energy_node(name): name for name, *_ in nets}

    def through(node: str) -> float:
        into = sum(value for _, target, value in flows if target == node)
        return max(into, sum(value for source, _, value in flows if source == node))

    paint = {key: Painter(everywhere, colors, key) for key in ("bus_carrier", group_by)}

    def describe(node: str) -> FlowNode:
        kind: NodeKind = "technology"
        label, color, about = BESIDE.get(node, "Other"), OTHER, None
        if node in BESIDE:
            kind = "losses" if node == LOSSES else "gains"
        elif node in energies:
            kind, about = "energy", {"bus_carrier": [energies[node]]}
            look = paint["bus_carrier"]([energies[node]])[0]
            label, color = look["label"], look["color"]
        elif node != REST:
            name, type_ = groups[node]
            look = paint[group_by]([name])[0]
            label, color = look["label"], look["color"]
            about = {group_by: [name], **({"type": [type_]} if type_ else {})}
            if len(by_type[name]) > 1:
                label = f"{label} ({type_})"
        return {
            "key": node,
            "label": label,
            "color": color,
            "kind": kind,
            "value": through(node),
            "groups": about,
        }

    used = dict.fromkeys(node for flow in flows for node in flow[:2])
    nodes = sorted(map(describe, used), key=lambda node: -node["value"])
    return {
        "label": "Energy flows",
        "unit": units.adapt(info.unit, shown.amount),
        "other_units": shown.others,
        "cases": compared.names(),
        "notes": [*compared.notes, *compared.lent_notes(group_by, *(where or {}))],
        "nodes": nodes,
        "links": [
            {"source": source, "target": target, "value": value}
            for source, target, value in flows
        ],
        "left_out": sum(node == REST for node in kept.values()),
    }


def energy_node(name: str) -> str:
    return f"energy:{name}"


def node_of(name: str, type_: str) -> str:
    return f"{type_}:{name}"


def same_parts(rows: pd.DataFrame, seen: pd.DataFrame, key: str) -> pd.DataFrame:
    """All ends of what is seen."""
    if key in COMPOSITES:
        return rows[rows.composite.isin(seen.composite)]
    return rows[component_of(rows).isin(component_of(seen))]


def summed(
    case: Case, tables: Sequence[pd.DataFrame], key: str
) -> dict[tuple[str, str, str], float]:
    """What comes out minus what goes in, as energy in all parts of a case: for each
    energy carrier, technology and type of component."""
    found = []
    for source, rows in zip(case.sources, tables, strict=True):
        known = source.known
        assert isinstance(known, Facts)
        data = pd.DataFrame(
            {
                "energy": rows.bus_carrier.fillna("").astype(str),
                "group": rows[key].fillna("").astype(str),
                "kind": rows.type.astype(str) if key == "carrier" else "",
                "value": known.balance.reindex(rows.index),
            },
            index=rows.index,
        )
        data = data[np.isfinite(data.value)]
        found.append(data.groupby(["energy", "group", "kind"])[["value"]].sum())
    sums = add_up(found, [source.weight("years") for source in case.sources])
    return {
        (str(energy), str(name), str(kind)): float(value)
        for (energy, name, kind), value in zip(
            sums.index.to_flat_index(), sums.value, strict=True
        )
    }
