"""Build the Python that the desktop app ships: interpreter, packages and GUI.

The bytecode does not depend on file dates, because installers change them. Python
would otherwise compile every file again at each start.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PYTHON_VERSION = "3.13"
ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "desktop" / "src-tauri" / "runtime"
PYTHON = RUNTIME / "python"
LIBRARY = PYTHON / "lib" / f"python{PYTHON_VERSION}"
PACKAGES = LIBRARY / "site-packages"

LEFT_OUT = ("pyarrow", "pyogrio")
"""Large packages that others list, but that the GUI never needs: they read and write
file formats that it does not offer. check_runtime.py proves that it works without."""

NOT_NEEDED = (
    # Parts of Python for development, and for windows of its own.
    *("include", "share", "lib/*.a", "lib/pkgconfig", "lib/tcl*", "lib/tk*"),
    *("lib/libtcl*", "lib/libtk*", "lib/itcl*", "lib/thread*"),
    *(f"{LIBRARY.relative_to(PYTHON)}/{name}" for name in ("idlelib", "ensurepip")),
    *(f"{LIBRARY.relative_to(PYTHON)}/{name}" for name in ("tkinter", "turtledemo")),
    *(f"{LIBRARY.relative_to(PYTHON)}/{name}" for name in ("test", "config-*")),
    "**/site-packages/pip*",
    # For programs that contain Python. This Python has all of it in its own file.
    "lib/libpython*",
    # The tests of the packages, and what is only for compilers and type checkers.
    # Bottleneck needs its own.
    *("**/site-packages/**/tests", "**/site-packages/**/*.pyi"),
    *("**/site-packages/**/*.[ch]", "**/site-packages/**/*.py[xd]"),
    "**/site-packages/**/*.hpp",
    # The speech library for programs in C and C++.
    "**/site-packages/sherpa_onnx/lib/libsherpa-onnx-c*-api.*",
    # Pages with plots of their own, which the GUI does not show.
    *(
        "**/site-packages/pydeck/nbextension/static",
        "**/site-packages/plotly/labextension",
    ),
    "**/site-packages/plotly/package_data/*.js",
    "**/site-packages/matplotlib/mpl-data/sample_data",
)


def run(*command: str | Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    subprocess.run([str(part) for part in command], cwd=ROOT, check=True, env=env)


def install() -> None:
    """Put Python, the locked packages and the GUI in place."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        run("uv", "build", "--wheel", "--out-dir", work)
        requirements = work / "requirements.txt"
        run(
            *("uv", "export", "--quiet", "--frozen", "--no-dev"),
            *("--extra", "voice"),
            *(part for name in LEFT_OUT for part in ("--no-emit-package", name)),
            *("--no-emit-project", "--output-file", requirements),
        )
        run(
            *("uv", "python", "install", "--no-bin"),
            *("--install-dir", work / "python", PYTHON_VERSION),
        )
        installed = (work / "python").glob("cpython-*")
        source = next(path for path in installed if not path.is_symlink())
        RUNTIME.mkdir(parents=True)
        shutil.move(source, PYTHON)
        (wheel,) = work.glob("*.whl")
        run(
            *("uv", "pip", "install", "--python", PYTHON / "bin" / "python3"),
            *("--break-system-packages", "--link-mode", "copy"),
            *("--no-deps", "--requirement", requirements, wheel),
        )


def remove_what_is_not_needed() -> None:
    for pattern in NOT_NEEDED:
        for path in list(PYTHON.glob(pattern)):
            if path == PACKAGES / "bottleneck" / "tests":
                continue
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)


def keep_one_program() -> None:
    """Tauri would turn the links into copies, and the other programs cannot work.

    They name the folder in which they were built.
    """
    programs = PYTHON / "bin"
    program = (programs / "python3").resolve()
    program.rename(PYTHON / "python3")
    shutil.rmtree(programs)
    programs.mkdir()
    (PYTHON / "python3").rename(programs / "python3")


def binaries() -> list[Path]:
    """The compiled files. They all start with a number that names their format."""
    magic = {b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"}
    found = []
    for path in PYTHON.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.suffix != ".class":
            with path.open("rb") as file:
                if file.read(4) in magic:
                    found.append(path)
    return found


def sign() -> None:
    """Sign each compiled file, because Tauri signs only its own.

    Apple accepts an app only if all of them are signed. Without an identity, they get
    the signature that a Mac needs to run them at all.
    """
    identity = os.environ.get("APPLE_SIGNING_IDENTITY") or "-"
    options = ["--options", "runtime", "--timestamp"] if identity != "-" else []
    files = sorted(binaries(), key=lambda path: path.suffix == "")  # Programs last.
    for start in range(0, len(files), 100):
        command = ["codesign", "--force", "--sign", identity, *options]
        run(*command, *files[start : start + 100])


def main() -> None:
    shutil.rmtree(RUNTIME, ignore_errors=True)
    run("npm", "--prefix", "frontend", "run", "build")
    install()
    remove_what_is_not_needed()
    keep_one_program()
    python = PYTHON / "bin" / "python3"
    run(
        *(python, "-I", "-m", "compileall", "-q", "-f", "-j", "0"),
        *("--invalidation-mode", "unchecked-hash", "-x", "lib2to3|/tests?/data/"),
        LIBRARY,
    )
    if sys.platform == "darwin":
        sign()
    run(python, "-I", "-B", ROOT / "desktop" / "check_runtime.py")


if __name__ == "__main__":
    main()
