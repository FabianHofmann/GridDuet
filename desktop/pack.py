"""Make the installers that Tauri built smaller, with a stronger compression.

It takes the installer apart and builds it again, so its contents stay the same.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

BUNDLES = Path(__file__).parent / "src-tauri" / "target" / "release" / "bundle"


def pack_deb(package: Path, work: Path) -> None:
    files = work / "files"
    subprocess.run(["dpkg-deb", "--raw-extract", package, files], check=True)
    build = ["dpkg-deb", "--build", "--root-owner-group", "-Zxz"]
    subprocess.run([*build, files, work / package.name], check=True)


def pack_dmg(image: Path, work: Path) -> None:
    convert: list[str | Path] = ["hdiutil", "convert", image, "-format", "ULMO", "-o"]
    subprocess.run([*convert, work / image.name], check=True)
    identity = os.environ.get("APPLE_SIGNING_IDENTITY")
    if identity:
        sign = ["codesign", "--force", "--timestamp", "--sign", identity]
        subprocess.run([*sign, work / image.name], check=True)
        notarize(work / image.name)


def notarize(image: Path) -> None:
    """Have Apple check the image. Tauri has done this for the app inside only."""
    account = ["--apple-id", os.environ["APPLE_ID"]]
    account += ["--password", os.environ["APPLE_PASSWORD"]]
    account += ["--team-id", os.environ["APPLE_TEAM_ID"]]
    submit = ["xcrun", "notarytool", "submit", str(image), "--wait", *account]
    subprocess.run(submit, check=True)
    subprocess.run(["xcrun", "stapler", "staple", image], check=True)


def main() -> None:
    kind, pack = ("dmg", pack_dmg) if sys.platform == "darwin" else ("deb", pack_deb)
    for installer in (BUNDLES / kind).glob(f"*.{kind}"):
        before = installer.stat().st_size
        with tempfile.TemporaryDirectory(dir=installer.parent) as folder:
            pack(installer, Path(folder))
            (Path(folder) / installer.name).replace(installer)
        after = installer.stat().st_size
        print(f"{installer}: {before / 1e6:.0f} MB, now {after / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
