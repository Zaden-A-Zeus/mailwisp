"""Build the standalone Python application from an explicit list of files."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
(root / "dist").mkdir(exist_ok=True)
with ZipFile(root / "dist" / "mailwisp.pyz", "w", ZIP_DEFLATED) as archive:
    archive.writestr(
        ZipInfo("__main__.py"), "from mailwisp.cli import main\nraise SystemExit(main())\n"
    )
    for filename in [
        "LICENSE",
        "NOTICE.md",
        "mailwisp/sorter.json.gz",
        "mailwisp/__init__.py",
        "mailwisp/__main__.py",
        "mailwisp/cli.py",
        "mailwisp/core.py",
        "mailwisp/profile.py",
        "mailwisp/eml.py",
        "mailwisp/evaluate.py",
        "mailwisp/inbox.py",
        "mailwisp/setup.py",
        "mailwisp/tui.py",
    ]:
        archive.writestr(
            ZipInfo(filename), (root / filename).read_bytes(), compress_type=ZIP_DEFLATED
        )
