"""Use every part of the GUI's backend once, with the Python that the app ships.

`build_runtime.py` leaves out packages and files. This finds out if one was needed.
"""

import logging
import tempfile
import time
import warnings
from pathlib import Path
from typing import Any

from pypsa_gui.core import registry
from pypsa_gui.core.session import Session
from pypsa_gui.features import load_features
from pypsa_gui.transport.server import FRONTEND

LEFT_OUT = ("pyarrow", "pyogrio")


def main() -> None:
    logging.disable()
    warnings.simplefilter("ignore")
    assert FRONTEND.is_dir()
    for name in LEFT_OUT:
        try:
            __import__(name)
        except ImportError:
            continue
        raise SystemExit(f"{name} should not be in the app.")

    load_features()
    with tempfile.TemporaryDirectory() as folder:
        session = Session(Path(folder))

        def call(action: str, **arguments: Any) -> Any:
            return registry.call(session, action, arguments, "human")

        def optimize() -> None:
            call("optimize")
            while session.run and session.run.status == "running":
                time.sleep(0.1)
            assert session.run and session.run.status == "solved", session.run

        bus = {"type": "Bus", "name": "Kiel", "values": {"x": 10.1, "y": 54.3}}
        load = {"type": "Load", "name": "Kiel load", "values": {"bus": "Kiel"}}
        line = {
            "type": "Line",
            "name": "Kiel-Hamburg",
            "values": {"bus0": "Kiel", "bus1": "Hamburg", "s_nom": 900, "x": 5},
        }
        call("create_components", components=[bus, load, line])
        series = "\n".join(["Kiel load", *["7.5"] * 24])
        call("import_time_series", type="Load", attribute="p_set", csv=series)
        optimize()
        call("save_network", path="check.nc")
        call("load_network", path="check.nc")
        assert session.results is not None
        for name, action in registry.ACTIONS.items():
            required = action.parameters.model_json_schema().get("required")
            if action.read_only and not required:
                call(name)
        call("get_snapshot", index=5)
        call("describe_type", type="Link")
    print("The backend works.")


if __name__ == "__main__":
    main()
