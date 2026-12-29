"""What a run made of the limits and custom constraints: how much of each it used."""

from typing import Any, TypedDict, cast

import numpy as np
import pypsa

from gridduet.core.grid import snapshot_label, to_json

OUTCOMES = "gridduet_limits"
"""Where the network with the results keeps them."""
SIDES = {"<=": "upper", "<": "upper", ">=": "lower", ">": "lower"}
SIDES |= {"==": "equal", "=": "equal"}
TIGHT = 1e-6


class Outcome(TypedDict):
    """A limit after a run. The numbers are of the place where it is closest."""

    name: str
    key: str | None
    """The constraint of the override `name`. Null for a limit of the whole network."""
    places: int
    """For how many components, snapshots and so on it holds. 0 means no effect."""
    binding: int
    """In how many of them nothing is left."""
    sense: str
    used: float | None
    """Of `allowed`. It can be above or below that, as `sense` says."""
    allowed: float | None
    at: str
    """Which place it is, if there are several."""


def as_number(value: Any) -> float | None:
    found = to_json(float(value))
    return found if isinstance(found, float) else None


def look(
    constraint: Any,
    name: str,
    key: str | None,
    constants: dict[str, float] | None = None,
) -> Outcome:
    """Compare both sides in the solution. A row with the label -1 is not there.

    `constants` are what the limit says in each scenario. In the model, what storage
    holds at the start is on that side, too.
    """
    outcome: Outcome = {
        "name": name,
        "key": key,
        "places": 0,
        "binding": 0,
        "sense": "",
        "used": None,
        "allowed": None,
        "at": "",
    }
    if constraint is None:
        return outcome
    labels = constraint.labels
    there = labels.to_numpy() != -1
    outcome["places"] = int(there.sum())
    if not there.any():
        return outcome
    used = constraint.lhs.solution.transpose(*labels.dims).to_numpy()
    allowed = constraint.rhs.transpose(*labels.dims).to_numpy()
    senses = constraint.sign.transpose(*labels.dims).to_numpy().astype(str)
    left = np.where(np.char.startswith(senses, ">"), used - allowed, allowed - used)
    left = np.where(np.char.startswith(senses, "="), 0.0, left)
    # Compared with what is allowed, because some places are larger than others.
    share = left / np.maximum(np.maximum(np.abs(used), np.abs(allowed)), 1.0)
    share = np.where(there, share, np.inf)
    place = np.unravel_index(int(np.argmin(share)), share.shape)
    coords = [
        snapshot_label(labels.indexes[dim][at])
        for dim, at in zip(labels.dims, place, strict=True)
        if dim != "scenario" or labels.sizes[dim] > 1
    ]
    sense = str(senses[place])
    moved = 0.0
    if constants is not None:
        scenario = str(
            labels.coords["scenario"].to_numpy()[place[labels.dims.index("scenario")]]
        )
        moved = constants.get(scenario, constants[""]) - float(allowed[place])
    outcome |= {
        "binding": int((share < TIGHT).sum()),
        "sense": "==" if sense == "=" else sense,
        "used": as_number(used[place] + moved),
        "allowed": as_number(allowed[place] + moved),
        "at": ", ".join(coords) if outcome["places"] > 1 else "",
    }
    return outcome


def outcomes(n: pypsa.Network) -> list[Outcome]:
    """Needs the network right after its optimization, with the model."""
    model: Any = n.model.constraints
    known: dict[str, Any] = {key: model[key] for key in model}
    found = []
    table: Any = n.c.global_constraints.static
    constants: dict[str, dict[str, float]] = {}
    for label, constant in table["constant"].items():
        scenario, name = label if n.has_scenarios else ("", label)
        constants.setdefault(str(name), {"": float(constant)})[str(scenario)] = float(
            constant
        )
    if n.has_scenarios:
        table = table.xs(n.scenarios[0], level="scenario")
    for name, row in table.iterrows():
        side = SIDES.get(row["sense"], "")
        if row["type"] == "flow_based" or not side:
            continue
        key = f"global_constraints_{side}"
        one = known.get(key)
        if one is not None and name in one.labels.coords["name"].to_numpy():
            outcome = look(one.sel(name=[name]), str(name), None, constants[str(name)])
        else:
            outcome = look(None, str(name), None)
        found.append(outcome)
    overrides: Any = n.optimize.overrides
    for name, entry in overrides._stored().items():
        for path in entry.get("creates", []):
            section, _, key = path.partition(".")
            if section == "constraints" and entry["patch"].get(section, {}).get(key):
                constraint = known.get(key)
                found.append(look(constraint, name, key))
    return found


def read_outcomes(n: pypsa.Network | None) -> list[Outcome]:
    """Those that a network with results has kept."""
    kept = None if n is None else cast(Any, n.meta).get(OUTCOMES)
    return cast(list[Outcome], kept) if isinstance(kept, list) else []


def without_effect(found: list[Outcome]) -> list[str]:
    """The limits and overrides that hold for nothing, by their name."""
    names = dict.fromkeys(outcome["name"] for outcome in found)
    return [
        name
        for name in names
        if all(o["places"] == 0 for o in found if o["name"] == name)
    ]
