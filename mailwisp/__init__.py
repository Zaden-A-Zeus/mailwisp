"""Offline email classification with an optional private correction model."""

from .core import Sorter
from .eml import read_eml

__all__ = ["Sorter", "read_eml"]
