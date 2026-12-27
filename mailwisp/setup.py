"""Shared guided and machine-readable labelling sessions."""

import copy
import json
import sys

from .inbox import Message
from .profile import validate_folders

GOAL = 50


class Session:
    def __init__(self, model, path):
        self.model = model
        self.path = path
        self.start = copy.deepcopy(model.profile)
        self.history = []

    @property
    def count(self):
        return len(self.model.profile.lessons)

    @property
    def choices(self):
        p = self.model.profile
        return p.folders or list(dict.fromkeys([*self.model.labels, *p.lessons.values()]))

    def save(self):
        if self.path is not None:
            self.model.save_profile(self.path)

    def configure(self, folders):
        if self.count or self.model.profile.weights:
            raise ValueError("Use a fresh profile to change folder mode.")
        validate_folders(folders)
        self.model.profile.folders = list(folders)
        self.start = copy.deepcopy(self.model.profile)
        self.save()

    def label(self, item, folder):
        if item.identity in self.model.profile.lessons:
            raise ValueError("Message already labelled.")
        item.teach(self.model, folder)
        self.model.profile.lessons[item.identity] = folder.strip()
        self.history.append((item, folder))
        self.save()

    def undo(self):
        if not self.history:
            raise ValueError("Nothing to undo in this session.")
        item, _ = self.history.pop()
        self.model.profile = copy.deepcopy(self.start)
        for prev, folder in self.history:
            prev.teach(self.model, folder)
            self.model.profile.lessons[prev.identity] = folder.strip()
        self.save()
        return item

    def status(self):
        return {
            "labelled": self.count,
            "goal": GOAL,
            "complete": self.count >= GOAL,
            "folders": self.choices,
            "custom_only": bool(self.model.profile.folders),
        }


def dispatch(session, row):
    if not isinstance(row, dict):
        raise ValueError
    op = row.get("op")
    response = {}
    if op == "status":
        pass
    elif op == "configure":
        session.configure(row["folders"])
    elif op == "undo":
        session.undo()
    elif op in ("suggest", "label"):
        if not all(
            isinstance(row.get(field, ""), str) for field in ("id", "subject", "body", "sender")
        ):
            raise ValueError
        item = Message(
            row["id"], row.get("subject", ""), row.get("sender", ""), row.get("body", "")
        )
        if not item.key.strip() or not any((item.subject, item.sender, item.body)):
            raise ValueError
        if op == "label":
            if row.get("confirmed") is not True:
                raise ValueError("A confirmed label is required.")
            session.label(item, row["folder"])
        else:
            response["suggestion"] = item.predict(session.model)
        response["seen"] = item.identity in session.model.profile.lessons
    else:
        raise ValueError
    return {"ok": True, **session.status(), **response}


def agent(session):
    """One JSON response per request, never echo message content or error inputs."""
    failed = False
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = dispatch(session, json.loads(line))
        except (ValueError, KeyError, TypeError, RecursionError):
            reply = {
                "ok": False,
                "error": "Invalid command, duplicate ID or missing confirmation.",
                **session.status(),
            }
            failed = True
        print(json.dumps(reply), flush=True)
    return int(failed)
