"""Build the Python that the desktop app ships: interpreter, packages and GUI.

The bytecode does not depend on file dates, because installers change them. Python
would otherwise compile every file again at each start.
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PYTHON_VERSION = "3.13"
ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "desktop" / "src-tauri" / "runtime"


def run(*command: str | Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    subprocess.run([str(part) for part in command], cwd=ROOT, check=True, env=env)


def main() -> None:
    shutil.rmtree(RUNTIME, ignore_errors=True)
    run("npm", "--prefix", "frontend", "run", "build")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        run("uv", "build", "--wheel", "--out-dir", work)
        requirements = work / "requirements.txt"
        run(
            *("uv", "export", "--quiet", "--frozen", "--no-dev"),
            *("--no-emit-project", "--output-file", requirements),
        )
        run(
            *("uv", "python", "install", "--no-bin"),
            *("--install-dir", work / "python", PYTHON_VERSION),
        )
        installed = (work / "python").glob("cpython-*")
        source = next(path for path in installed if not path.is_symlink())
        RUNTIME.mkdir(parents=True)
        shutil.move(source, RUNTIME / "python")
        python = RUNTIME / "python" / "bin" / "python3"
        (wheel,) = work.glob("*.whl")
        run(
            *("uv", "pip", "install", "--python", python, "--break-system-packages"),
            *("--link-mode", "copy"),
            *("--no-deps", "--requirement", requirements, wheel),
        )
    run(
        *(python, "-I", "-m", "compileall", "-q", "-f", "-j", "0"),
        *("--invalidation-mode", "unchecked-hash", "-x", "lib2to3|/tests?/data/"),
        RUNTIME / "python" / "lib" / f"python{PYTHON_VERSION}",
    )
    check = "from pypsa_gui.transport.server import FRONTEND; assert FRONTEND.is_dir()"
    run(python, "-I", "-c", check)


if __name__ == "__main__":
    main()
