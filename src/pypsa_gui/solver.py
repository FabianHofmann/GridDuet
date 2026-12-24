"""Solve one network file in a separate process."""

import json
import sys
from pathlib import Path

import pypsa

from pypsa_gui import grid


def main(folder: Path) -> None:
    n = pypsa.Network(folder / "input.nc")
    n.sanitize()
    status, condition = n.optimize(solver_name="highs")
    solved = status == "ok"
    if solved:
        n.export_to_netcdf(folder / "output.nc")
    result = {"solved": solved, "condition": condition}
    (folder / "result.json").write_text(json.dumps(result))


if __name__ == "__main__":
    assert grid
    main(Path(sys.argv[1]))
