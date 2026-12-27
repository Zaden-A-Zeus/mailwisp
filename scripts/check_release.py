"""Smoke-test the actual distribution files outside the source tree."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1] / "dist" / "release"


def check():
    (wheel,) = BUNDLE.glob("*.whl")
    (source,) = BUNDLE.glob("*.tar.gz")
    app = BUNDLE / "mailwisp.pyz"
    expected = "".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in [app, wheel, source]
    )
    if (BUNDLE / "SHA256SUMS").read_text(encoding="ascii") != expected:
        raise ValueError("Release checksum mismatch")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            "--force-reinstall",
            str(wheel),
        ],
        check=True,
    )
    with tempfile.TemporaryDirectory() as tmp:

        def run(*args, data=""):
            return subprocess.run(
                args, input=data, text=True, cwd=tmp, check=True, capture_output=True, timeout=30
            ).stdout

        exe = shutil.which("mailwisp")
        if not exe or "finance" not in run(exe, "--demo"):
            raise RuntimeError("Console entry point failed")
        walkthrough = run(sys.executable, app, "--setup", data="4\n\n" + "1\n" * 50 + "\n")
        if "50 / 50 labelled" not in walkthrough or "Preview" not in walkthrough:
            raise RuntimeError("Standalone setup incomplete")
        agent = ["--agent", "--profile", "example.json"]
        item = {"id": "demo", "subject": "Project design review", "sender": "team@example.test"}
        run(
            sys.executable,
            app,
            *agent,
            data=json.dumps(dict(item, op="label", folder="Design", confirmed=True)) + "\n",
        )
        reply = json.loads(run(exe, *agent, data=json.dumps(dict(item, op="suggest")) + "\n"))
        if not reply["seen"] or reply["suggestion"]["folder"] != "Design":
            raise RuntimeError("The installed wheel could not reuse a standalone profile")


if __name__ == "__main__":
    check()
