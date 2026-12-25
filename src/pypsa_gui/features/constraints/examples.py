"""Custom constraints to start from. Each works on a network with generators."""

from typing import Any, TypedDict

import pypsa

from pypsa_gui.core.overrides import to_yaml


class Example(TypedDict):
    name: str
    title: str
    definition: str
    """As YAML."""


ENERGY = "sum(generators_p * snapshot_weighting_generators, over=snapshot)"


def quoted(label: str) -> str:
    """A label as the expressions of PyPSA write it."""
    escaped = label.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def examples(n: pypsa.Network) -> list[Example]:
    """They name a generator and a carrier of this network, if there are any."""
    table = n.c.generators.static
    known = table[table.carrier != ""] if len(table) else table
    last = known.iloc[-1] if len(known) else None
    carrier = quoted("gas" if last is None else str(last.carrier))
    label = known.index[-1] if last is not None else "my generator"
    generator = quoted(str(label[-1] if isinstance(label, tuple) else label))
    by_carrier = f"sum({ENERGY}, over=generator, by=generator[carrier])"

    def constraint(name: str, description: str, dims: list[str], **rest: str) -> Any:
        entry = {"description": description, "dims": ["scenario", *dims], **rest}
        return {"constraints": {name: entry}}

    found: list[tuple[str, str, Any]] = [
        (
            "energy_limit",
            "Limit the energy of a carrier",
            constraint(
                "energy_limit",
                "all generators of the carrier together produce at most this, in MWh",
                ["carrier"],
                where=f"carrier == {carrier}",
                expression=f"{by_carrier} <= 20000",
            ),
        ),
        (
            "minimum_share",
            "Require a share for a carrier",
            constraint(
                "minimum_share",
                "the carrier has at least this share of the generation",
                ["carrier"],
                where=f"carrier == {carrier}",
                expression=f"{by_carrier} >= 0.1 * sum({ENERGY}, over=generator)",
            ),
        ),
        (
            "output_limit",
            "Limit the power of one generator",
            constraint(
                "output_limit",
                "the generator never produces more than this, in MW",
                ["generator", "snapshot"],
                where=f"generator == {generator}",
                expression="generators_p <= 500",
            ),
        ),
        (
            "energy_budget",
            "Give each generator its own limit",
            {
                "parameters": {
                    "generators_energy_budget": {
                        "description": "most energy over all snapshots, in MWh",
                        "dims": ["generator"],
                        "missing": "absent",
                    }
                },
                **constraint(
                    "generators_within_budget",
                    "a generator with a budget keeps to it",
                    ["generator"],
                    expression=f"{ENERGY} <= generators_energy_budget",
                ),
            },
        ),
        (
            "no_ramp_limits",
            "Ignore a rule of PyPSA",
            {
                "constraints": {
                    "generators_ramp_limit_up": None,
                    "generators_ramp_limit_down": None,
                }
            },
        ),
        (
            "other_objective",
            "Change what is minimized",
            {
                "objective": {
                    "expression": "total_cost + 5 * sum(generators_p * "
                    "snapshot_weighting_generators, over=[generator, scenario, "
                    "snapshot])"
                }
            },
        ),
    ]
    return [
        {"name": name, "title": title, "definition": to_yaml(patch)}
        for name, title, patch in found
    ]
