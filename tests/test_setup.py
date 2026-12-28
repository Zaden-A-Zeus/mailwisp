import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mailwisp import Message, Session, Sorter, recent
from mailwisp.cli import main
from mailwisp.inbox import from_directory, varied
from mailwisp.setup import dispatch
from mailwisp.tui import check_suggestions, examples, launch, safe


class InboxTests(unittest.TestCase):
    def test_only_peek_and_examine(self):
        class Client:
            def select(self, name, readonly):
                self.opened = (name, readonly)
                return "OK", [b"800"]

            def fetch(self, rng, fields):
                self.request = (rng, fields)
                return "OK", [
                    (
                        b"800 (UID 19",
                        b"Subject: =?utf-8?q?Caf=C3=A9?=\r\nFrom: Alice <a@example.test>\r\nMessage-ID: <k>\r\n\r\n",
                    ),
                    b")",
                ]

        c = Client()
        self.assertEqual(recent(c, 10), [Message("<k>", "Café", "a@example.test")])
        self.assertEqual(c.opened, ("INBOX", True))
        self.assertEqual(
            c.request,
            ("791:800", "(UID BODY.PEEK[HEADER.FIELDS (SUBJECT FROM MESSAGE-ID)]<0.16384>)"),
        )

    def test_varied_inbox(self):
        a = Message("1", "First", "a")
        b = Message("2", "Second", "a")
        c = Message("3", "Third", "b")
        self.assertEqual(varied([a, b, c, a], []), [a, c, b])
        self.assertEqual(varied([a, b, c], [a.identity]), [b, c])

    def test_directory(self):
        with TemporaryDirectory() as directory:
            p = Path(directory) / "a.eml"
            p.write_bytes(b"Subject: Hello\r\nFrom: Alice <sender@example.test>\r\n\r\nExample")
            msg = next(from_directory(directory))
            self.assertEqual(
                (msg.subject, msg.sender, msg.body), ("Hello", "sender@example.test", "Example")
            )

    def test_terminal_controls(self):
        self.assertNotIn("\x1b", safe("Subject \x1b[2J"))
        self.assertNotIn("\u202e", safe("subject \u202e"))
        self.assertEqual(safe("x\r\ny"), "x y")


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "profile.json"

    def wizard(self, answers):
        out = io.StringIO()
        with patch("builtins.input", side_effect=answers), redirect_stdout(out):
            launch(self.path, items=examples())
        return out.getvalue()

    def test_resume_undo_skip_complete(self):
        self.wizard(["", "1", "u", "s", "+", "New folder", "q"])
        model = Sorter(profile=self.path)
        self.assertEqual(list(model.profile.lessons.values()), ["New folder"])
        output = self.wizard(["2"] * 49 + ["u", "1", ""])
        self.assertIn("50 / 50", output)
        self.assertIn("Preview", output)
        model = Sorter(profile=self.path)
        self.assertEqual(len(model.profile.lessons), 50)
        self.assertEqual(list(model.profile.lessons.values())[-1], "events")
        self.assertIn("Preview", self.wizard([""]))
        text = self.path.read_text()
        self.assertNotIn("example.test", text)
        self.assertNotIn("Flight confirmation", text)
        if os.name != "nt":
            self.assertEqual(self.path.stat().st_mode & 0o077, 0)

    def test_blind_check_leaves_profile_unchanged(self):
        self.wizard(["Work, Trips"] + ["1"] * 50 + ["q"])
        original = self.path.read_bytes()
        output = self.wizard(["t", "0", "1", "s", "q"])
        self.assertIn("of 1 choices", output)
        self.assertNotIn("Suggested   ", output)
        self.assertNotIn("Without your lessons", output)
        self.assertEqual(self.path.read_bytes(), original)

    def test_blind_check_compares_only_answered_messages(self):
        session = Session(Sorter(), self.path)
        session.label(Message("1", "Invoice due"), "Project")
        original = self.path.read_bytes()
        answers = [str(session.choices.index(name) + 1) for name in ("Project", "finance")]
        items = [Message(str(i), "Invoice due") for i in range(2, 6)]
        with (
            patch("builtins.input", side_effect=["s", *answers, "q"]),
            redirect_stdout(io.StringIO()) as out,
        ):
            check_suggestions(session, items)
        self.assertIn("Matched 1 of 2 choices", out.getvalue())
        self.assertIn("Without your lessons, the model matched 1.", out.getvalue())
        self.assertIn("helped on 1 and hurt on 1", out.getvalue())
        self.assertEqual(self.path.read_bytes(), original)

    def test_custom_folders_persist(self):
        self.wizard(["Work, Personal", "1", "q"])
        loaded = Sorter(profile=self.path)
        self.assertEqual(loaded.profile.folders, ["Work", "Personal"])
        msg = next(examples())
        self.assertEqual(msg.predict(loaded)["folder"], "Work")
        with self.assertRaises(ValueError):
            msg.teach(loaded, "unknown")

    def test_practice_first_launch(self):
        self.path.write_text("untouched")
        with (
            redirect_stdout(io.StringIO()) as out,
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", side_effect=["4", "", "1", "q"]),
        ):
            self.assertEqual(main(["--profile", str(self.path)]), 0)
        self.assertIn("Practice", out.getvalue())
        self.assertEqual(self.path.read_text(), "untouched")

    def test_agent_confirmation_and_duplicate(self):
        s = Session(Sorter(), self.path)
        row = {"op": "label", "subject": "Membership receipt", "id": "abc", "folder": "Club"}
        with self.assertRaises(ValueError):
            dispatch(s, row)
        self.assertFalse(self.path.exists())
        row["confirmed"] = True
        self.assertEqual(dispatch(s, row)["labelled"], 1)
        with self.assertRaises(ValueError):
            dispatch(s, row)
        self.assertTrue(dispatch(s, dict(row, op="suggest"))["seen"])
        self.assertEqual(dispatch(s, {"op": "undo"})["labelled"], 0)

    def test_agent_stream_errors_are_private(self):
        data = 'bad input\n{"op":"status"}\n{"op":"suggest","subject":"Confidential","id":"abc"}\n'
        with redirect_stdout(io.StringIO()) as out, patch("sys.stdin", io.StringIO(data)):
            self.assertEqual(main(["--agent", "--profile", str(self.path)]), 1)
        self.assertNotIn("Confidential", out.getvalue())
        self.assertEqual(
            [json.loads(x)["ok"] for x in out.getvalue().splitlines()], [False, True, True]
        )
        self.assertFalse(self.path.exists())
