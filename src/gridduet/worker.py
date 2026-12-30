"""Run the steps of one plan in a separate process and report each on stdout."""

import json
import os
import sys
import traceback
from dataclasses import asdict
from pathlib import Path

from gridduet.core import parts
from gridduet.core.runs import INPUT, PLAN, PLANS, STEPS, Event, StepFailed
from gridduet.features import load_features


def main(folder: Path) -> None:
    # Solvers print to stdout. Keep it for events and send all else to stderr.
    with os.fdopen(os.dup(1), "w") as events:
        os.dup2(2, 1)

        def report(event: Event) -> None:
            print(json.dumps(asdict(event)), file=events, flush=True)

        load_features()
        start = n = parts.load(folder / INPUT)
        plan = json.loads((folder / PLAN).read_text())

        def begin(i: int) -> None:
            print(f"\n=== {plan[i]['name']} ===", file=sys.stderr, flush=True)
            report(Event(i, "running"))

        if plan[0]["kind"] in PLANS:
            options = [planned["options"] for planned in plan]
            for i, done in enumerate(PLANS[plan[0]["kind"]](start, options, begin)):
                file = None
                if done.n is not None:
                    file = f"step-{i}.nc"
                    parts.save(done.n, folder / file, compress=False)
                report(Event(i, done.status, done.message, file))
            return
        for i, planned in enumerate(plan):
            report(Event(i, "running"))
            is_apart = planned["apart"]
            if is_apart:
                n = parts.copy_network(start)
                print(f"\n=== {planned['name']} ===", file=sys.stderr, flush=True)
            try:
                message = STEPS[planned["kind"]](n, **planned["options"])
            except StepFailed as error:
                report(Event(i, "failed", str(error)))
                if is_apart:
                    continue
                return
            except Exception as error:
                if not is_apart:
                    raise
                # The others may still have a solution.
                traceback.print_exc()
                report(Event(i, "failed", f"{type(error).__name__}: {error}"))
                continue
            file = f"step-{i}.nc"
            parts.save(n, folder / file, compress=False)
            report(Event(i, "solved", message, file))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
