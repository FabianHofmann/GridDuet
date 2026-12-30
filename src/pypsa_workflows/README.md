# pypsa_workflows

A prototype of workflows for PyPSA: a chain of optimizations and power flows, where each
stage starts from what an earlier one has found. It follows two issues,
[Workflows #1485](https://github.com/PyPSA/PyPSA/issues/1485) and
[Handover #2292](https://github.com/PyPSA/PyPSA/issues/2292).

It uses nothing but PyPSA, and nothing of the application around it. A check in
`pyproject.toml` keeps it so. The tests in `tests/workflows` need only this package, too.

```python
from pypsa_workflows import Workflow

workflow = Workflow.from_yaml("""
stages:
  - name: expansion
    options: {snapshots: {first: 2030-01-01, last: 2030-01-14}}
  - name: dispatch
    handover: {p_nom: set, s_nom: set, e_nom: set}
    scale: {Load: {p_set: 1.1}}
    inputs: {Generator: {active: {shedding: true}}}
  - name: power flow
    run: power_flow
    handover: {p: set}
    inputs: {Generator: {control: PV}}
""")
for result in workflow.iterate(n):  # or workflow.run(n)
    print(result.stage.name, result.status, result.message)
    result.network  # a solved copy; n stays as it is
```

## A stage

| Field | What it does |
| --- | --- |
| `name` | Names the stage and its result |
| `run` | `optimize` (default), `power_flow`, or a key of your own `runners` |
| `after` | The earlier stage it starts from. By default the one before it. The first one starts from the network itself |
| `handover` | What it takes from the solution of that stage, see below |
| `inputs` | New values of inputs: one for all components, or by name. A list is a series |
| `scale` | Factors for inputs, in the same layout |
| `overrides` | Custom constraints and objectives in PyPSA's math, for this stage only |
| `options` | Arguments of `n.optimize` or `n.pf`. `snapshots` can also be `{first, last}` |

The changes of a stage hold for those that build on it. What it has received by its
handover, its overrides and its options do not. A stage without a solution stops only
those that build on it.

`options` go to PyPSA as they are, and some of them can write files. So run only recipes
that you trust, or check their options first.

## The handover

`apply_handover(n, handover)` works without a workflow. For each quantity it says where
the solution goes: `set`, `min` or `max`. `{p_nom: set}` writes `p_nom_opt` to
`p_nom_set`, and `{p: set}` writes the dispatch to `p_set`. `components` limits it.
Capacities go only to components that were extendable, and stay extendable, so that the
costs of the investment stay in the objective. Loads and snapshots that were not solved
stay as they are.

## Where it would go in PyPSA

| Here | There |
| --- | --- |
| `handover.py` | `n.optimize.handover(...)`, or a method of the network (#2292) |
| `inputs.py`, `workflow.py`, `run.py` | `pypsa/workflows/` with `pypsa.Workflow` (#1485) |

## What differs from the issues

- `run` and `runners`: a stage is not always an optimization. An external tool can be a
  stage, too.
- `scale`: a factor needs no copy of a series in the recipe.
- `options` belong to a stage, so that one can solve a few weeks and the next one a year.
- No loops (`over`) and no rule to stop one, no rolling horizon and no revisions yet.
- `status_set` and other set points that PyPSA does not have raise an error.
- `power_flow` fails if a snapshot does not converge, and with scenarios, investment
  periods or DC grids with lines, for which `n.pf` has no right answer.
- `power_flow` adds a slack generator for a moment to each grid without a generator,
  because `n.pf` fails there. That belongs into `n.pf`.
