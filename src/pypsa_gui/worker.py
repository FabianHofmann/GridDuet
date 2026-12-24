"""Run the steps of one plan in a separate process and report each on stdout."""

import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from pypsa_gui.core import parts
from pypsa_gui.core.runs import INPUT, PLAN, STEPS, Event, StepFailed
from pypsa_gui.features import load_features


def main(folder: Path) -> None:
    # Solvers print to stdout. Keep it for events and send all else to stderr.
    with os.fdopen(os.dup(1), "w") as events:
        os.dup2(2, 1)

        def report(event: Event) -> None:
            print(json.dumps(asdict(event)), file=events, flush=True)

        load_features()
        n = parts.load(folder / INPUT)
        for i, planned in enumerate(json.loads((folder / PLAN).read_text())):
            report(Event(i, "running"))
            try:
                message = STEPS[planned["kind"]](n, **planned["options"])
            except StepFailed as error:
                return report(Event(i, "failed", str(error)))
            file = f"step-{i}.nc"
            n.export_to_netcdf(folder / file)
            report(Event(i, "solved", message, file))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
