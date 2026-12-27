import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mailwisp import Message, Session, Sorter, evaluate
from mailwisp.cli import main
from mailwisp.inbox import exported, varied
from mailwisp.setup import dispatch


class SenderTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.profile = self.root / "profile.json"

    def test_display_names_match_after_reload(self):
        model = Sorter()
        model.learn("", "", "Bookings", sender='"Smith, Jo" <Team+Trip@Example.test>')
        model.save_profile(self.profile)
        self.assertNotIn("smith", self.profile.read_text().lower())
        self.assertNotIn("example.test", self.profile.read_text().lower())
        restored = Sorter(profile=self.profile)
        for sender in ("team+trip@example.test", "Dr. Smith <team+trip@example.test>"):
            self.assertEqual(restored.predict(sender=sender)["folder"], "Bookings")
        for sender in ("team@example.test", "team+trip@other.test", "team+other@example.test"):
            self.assertIsNone(restored.predict(sender=sender)["folder"])

    def test_legacy_profile_preserves_exact_match_and_can_relearn(self):
        sender = "Team <team@example.test>"
        key = hashlib.blake2b(("sender:" + sender.casefold()).encode(), digest_size=12)
        self.profile.write_text(
            json.dumps(
                {
                    "format": "mailwisp-1",
                    "folders": ["Work", "Home"],
                    "weights": {key.hexdigest(): {"Work": 2}},
                }
            )
        )
        model = Sorter(profile=self.profile)
        self.assertEqual(model.predict(sender=sender)["folder"], "Work")
        self.assertIsNone(model.predict(sender="team@example.test")["folder"])
        model.learn("", "", "Home", sender=sender)
        self.assertEqual(model.predict(sender=sender)["folder"], "Home")
        self.assertEqual(model.predict(sender="team@example.test")["folder"], "Home")

    def test_agent_lesson_matches_export(self):
        session = Session(Sorter(), self.profile)
        dispatch(
            session,
            {
                "op": "label",
                "id": "a",
                "sender": "Team <team@example.test>",
                "folder": "Bookings",
                "confirmed": True,
            },
        )
        path = self.root / "sample.eml"
        path.write_bytes(b"From: New Name <team@example.test>\r\n\r\n")
        self.assertEqual(exported(path).predict(Sorter(profile=self.profile))["folder"], "Bookings")

    def test_ambiguous_headers_do_not_learn_first_sender(self):
        model = Sorter()
        model.learn("", "", "Bookings", sender="team@example.test")
        path = self.root / "sample.eml"
        for value in (
            "team@example.test, two@example.test",
            "Team <team@example.test",
            "team@example.test\r\nFrom: two@example.test",
            "Team: team@example.test;",
        ):
            with self.subTest(value=value):
                path.write_bytes(f"From: {value}\r\n\r\n".encode())
                self.assertEqual(exported(path).sender, "")
                self.assertIsNone(model.predict(sender=value)["folder"])

    def test_setup_diversity_uses_mailboxes(self):
        a = Message("a", "First", "One <person@example.test>")
        b = Message("b", "Second", "person@example.test")
        c = Message("c", "Third", "other@example.test")
        self.assertEqual(varied([a, b, c], []), [a, c, b])

    def test_named_sender_is_known_to_evaluator_and_baseline(self):
        rows = [
            {"id": "1", "sender": "home@example.test", "folder": "Home"},
            {"id": "2", "sender": "Team <team@example.test>", "folder": "Work"},
            {"id": "3", "sender": "TEAM@example.test", "folder": "Work"},
        ]
        report = evaluate(rows, 2)
        self.assertEqual(report["unseen_senders"]["total"], 0)
        self.assertEqual(report["mailwisp"]["correct"], 1)
        self.assertEqual(report["sender_rule"]["correct"], 1)
        self.assertEqual(report["most_frequent_folder"]["correct"], 0)

    def test_json_lines_sender_only(self):
        args = ["--profile", str(self.profile)]
        for extra, sender in [
            (["--learn", "Work"], "Team <team@example.test>"),
            ([], "team@example.test"),
        ]:
            data = io.StringIO(json.dumps({"sender": sender}) + "\n")
            with patch("sys.stdin", data), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args + extra), 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["folder"], "Work")
            self.assertTrue(result["review"])
