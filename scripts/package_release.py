"""Build a fresh distribution, including a wheel built from the sdist (Python 3.11+)."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

import tomllib

ROOT = Path(__file__).resolve().parents[1]


def build():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"][
        "version"
    ]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a stable X.Y.Z version")
    notes = ROOT / "releases" / f"v{version}.md"
    if not notes.read_text(encoding="utf8").strip():
        raise ValueError("Write release notes before bumping the version")
    target = ROOT / "dist" / "release"
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ValueError("Move the previous dist/release directory before building")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "build", "--outdir", tmp], cwd=ROOT, check=True)
        subprocess.run([sys.executable, "scripts/standalone.py"], cwd=ROOT, check=True)
        app = ROOT / "dist" / "mailwisp.pyz"
        wheel = Path(tmp) / f"mailwisp-{version}-py3-none-any.whl"
        with ZipFile(wheel) as whl, ZipFile(app) as pyz:

            def runtime(archive):
                return {k: archive.read(k) for k in archive.namelist() if k.startswith("mailwisp/")}

            if runtime(whl) != runtime(pyz):
                raise ValueError("Standalone and wheel contents differ")
        sums = []
        for path in (app, wheel, Path(tmp) / f"mailwisp-{version}.tar.gz"):
            shutil.copyfile(path, target / path.name)
            sums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
        (target / "SHA256SUMS").write_text("".join(sums), encoding="ascii", newline="\n")
        shutil.copyfile(notes, target / "notes.md")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as f:
            print(f"version={version}", file=f)


if __name__ == "__main__":
    build()
