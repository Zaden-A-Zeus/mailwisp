"""Compatibility entry point for the original prototype."""

from mailwisp import Sorter
from mailwisp.cli import main

__all__ = ["Sorter"]

if __name__ == "__main__":
    raise SystemExit(main())
