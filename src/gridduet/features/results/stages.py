"""The main results of each stage of a workflow, to put them side by side."""

import math
from typing import Any

import pypsa

from gridduet.core.batch import BatchRun
from gridduet.core.grid import Amount, Json
from gridduet.core.workflow import Recipe, WorkflowInfo
from gridduet.features.results.statistics import Statistics, statistics


class StageNumbers(BatchRun):
    """All amounts are null without a solution."""

    run: str
    """What it does: optimize or power_flow."""
    hours: Amount
    """How many hours the energy is for."""
    total_cost: Amount
    """With the cost of all capacity, and of what the stage has dispatched."""
    capacity_added: Amount
    """Of generators, links and storage, in MW."""
    generation: Amount
    """Of all generators, in MWh. After a power flow, it includes its losses."""
    demand: Amount
    """In MWh."""
    price: Amount
    """The mean of the energy carrier `price_of`. A power flow has none."""


class WorkflowResults(WorkflowInfo):
    results: list[StageNumbers]
    """The stages with their main numbers, in the shown scenario and period."""
    price_of: str | None
    price_unit: str


class KnownWorkflow(Recipe):
    last: WorkflowResults | None
    """Null if it has not run, or `results` is false."""


def total(values: list[Any]) -> float:
    return math.fsum(v for v in values if isinstance(v, int | float))


def numbers(found: Statistics | Json, kind: str | None, is_flow: bool) -> Json:
    carriers = found["carriers"]
    prices = {price["bus_carrier"]: price["price"] for price in found["prices"]}
    demand = [each["amount"] for each in found["demand"] if each["unit"] == "MWh"]
    return {
        "hours": found["hours"],
        "total_cost": found["total_cost"],
        "capacity_added": total(
            [
                row["capacity_added"]
                for row in carriers
                if row["capacity_unit"] == "MW"
                and row["type"] not in {"Line", "Transformer"}
            ]
        ),
        "generation": total(
            [
                row["supplied"]
                for row in carriers
                if row["type"] == "Generator" and row["unit"] == "MWh"
            ]
        ),
        "demand": total(demand) if demand else None,
        "price": prices.get(kind) if kind and not is_flow else None,
    }


NONE = dict.fromkeys(
    ("hours", "total_cost", "capacity_added", "generation", "demand", "price")
)


def results_of(
    info: WorkflowInfo,
    stages: list[Json],
    solved: dict[str, pypsa.Network],
    colors: pypsa.Network,
) -> WorkflowResults:
    """`solved` has the results of each stage in the shown part."""
    found = {name: statistics(n, colors, None) for name, n in solved.items()}
    first = next((each["prices"][0] for each in found.values() if each["prices"]), None)
    kind = first["bus_carrier"] if first else None
    runs = [stage.get("run", "optimize") for stage in stages]
    rows: list[Any] = [
        {
            **one,
            "run": run,
            **(
                numbers(found[one["name"]], kind, run == "power_flow")
                if one["name"] in found
                else NONE
            ),
        }
        for one, run in zip(info["runs"], runs, strict=True)
    ]
    return {
        **info,
        "results": rows,
        "price_of": kind,
        "price_unit": first["unit"] if first else "MWh",
    }
