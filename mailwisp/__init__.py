"""Offline email classification with an optional private correction model."""

from .core import Sorter
from .eml import read_eml
from .evaluate import evaluate
from .inbox import Message, recent
from .setup import Session

__all__ = ["Sorter", "read_eml", "Message", "recent", "Session", "evaluate"]
