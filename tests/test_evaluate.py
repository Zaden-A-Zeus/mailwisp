import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from mailwisp import Message, Session, Sorter, evaluate
from mailwisp.cli import main


def sample(i, label="Family", sender="first@example.test", **extra):
    return dict(id=str(i), subject="Private subject", sender=sender, folder=label, **extra)


class EvaluationTests(unittest.TestCase):
    def test_custom_only_matches_setup_even_with_a_builtin_folder_name(self):
        config = {"op": "configure", "folders": ["finance", "Home"]}
        train = Message("a", "Your weekly project meeting invitation", "manager@example.test")
        unknown = Message("b", "Invoice due", "new@example.test")
        familiar = Message("c", train.subject, train.sender)
        session = Session(Sorter(), None)
        session.configure(config["folders"])
        session.label(train, "Home")
        self.assertIsNone(unknown.predict(session.model)["folder"])
        prediction = familiar.predict(session.model)
        self.assertEqual(prediction["folder"], "Home")
        self.assertFalse(prediction["review"])
        rows = [
            {"id": m.key, "subject": m.subject, "sender": m.sender, "folder": folder}
            for m, folder in [(train, "Home"), (unknown, "finance"), (familiar, "Home")]
        ]
        self.assertEqual(evaluate(rows, 1)["no_suggestion"], 0)
        result = evaluate(iter([config, *rows]), 1, custom_only=True)
        self.assertEqual(result["mailwisp"], {"total": 2, "correct": 1, "accuracy": 0.5})
        self.assertEqual(result["unflagged"], {"total": 1, "correct": 1, "accuracy": 1.0})
        self.assertEqual(result["no_suggestion"], 1)
        self.assertEqual(result["unseen_senders"], {"total": 1, "correct": 0, "accuracy": 0.0})
        self.assertEqual(result["unseen_folder"], 1)
        for field in ("bundled", "personalisation", "unseen_sender_personalisation"):
            self.assertIsNone(result[field])

    def test_custom_cli_retains_split_deduplication_and_privacy(self):
        rows = [
            {"op": "configure", "folders": ["Family", "Studio"]},
            sample(1, thread_id="a"),
            sample(2, "Studio", thread_id="a"),
            sample(3, "Studio", "client@example.test"),
            sample(3, "Studio", "client@example.test"),
            sample(4, "Studio", "client@example.test"),
        ]
        src = "\n" + "\n".join(json.dumps(row) for row in rows)
        with (
            patch("sys.stdin", io.StringIO(src)),
            patch.object(Sorter, "save_profile", side_effect=AssertionError),
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(main(["--evaluate", "--custom-only", "--train-count", "2"]), 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["trained"], 2)
        self.assertEqual(result["skipped_duplicates"], 2)
        self.assertEqual(result["mailwisp"], {"total": 1, "correct": 1, "accuracy": 1.0})
        self.assertEqual(result["sender_rule"]["correct"], 1)
        self.assertEqual(result["most_frequent_folder"]["correct"], 0)
        for token in ("Studio", "Family", "Private", "example.test"):
            self.assertNotIn(token, out.getvalue())

    def test_custom_requires_explicit_valid_initial_configuration(self):
        config = {"op": "configure", "folders": ["Family", "Studio"]}
        for rows in (
            [],
            [config, sample(1)],
            [sample(1), sample(2)],
            [dict(config, folders="Private"), sample(1), sample(2)],
            [dict(config, folders=["Family", " Private "]), sample(1), sample(2)],
            [dict(config, folders=["Private"]), sample(1), sample(2)],
            [dict(config, folders=["Private", "Private"]), sample(1), sample(2)],
            [dict(config, subject="Private"), sample(1), sample(2)],
            [config, sample(1), config, sample(2)],
            [config, sample(1, "Private"), sample(2)],
            [config, sample(1), sample(2, "Private")],
            [config, sample(1), sample(1, "Private"), sample(2)],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError) as error:
                evaluate(rows, 1, custom_only=True)
            self.assertNotIn("Private", str(error.exception))
        with self.assertRaises(ValueError):
            evaluate([config, sample(1), sample(2)], 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["--custom-only"])

    def test_custom_mode_requires_a_boolean(self):
        rows = [{"op": "configure", "folders": ["Family", "Studio"]}, sample(1), sample(2)]
        for flag in (1, "true"):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "boolean"):
                evaluate(rows, 1, custom_only=flag)

    def test_custom_cli_errors_keep_folder_names_private(self):
        for folders in (["Private", "Private"], ["Family", "Studio"]):
            rows = [{"op": "configure", "folders": folders}, sample(1), sample(2, "Private")]
            data = "\n".join(json.dumps(row) for row in rows)
            with (
                patch("sys.stdin", io.StringIO(data)),
                redirect_stdout(io.StringIO()) as out,
                redirect_stderr(io.StringIO()) as err,
                self.assertRaises(SystemExit) as exit_code,
            ):
                main(["--evaluate", "--custom-only", "--train-count", "1"])
            self.assertEqual(exit_code.exception.code, 2)
            self.assertFalse(out.getvalue())
            for token in ("Private", "Family", "Studio", "example.test"):
                self.assertNotIn(token, err.getvalue())

    def test_default_evaluation_ignores_extra_message_metadata(self):
        rows = [sample(1), sample(2, sender="  ")]
        result = evaluate([dict(row, op="configure") for row in rows], 1)
        self.assertEqual(result, evaluate(rows, 1))
        self.assertEqual(result["unseen_senders"]["total"], 0)
        self.assertEqual(sum(result["unseen_sender_personalisation"].values()), 0)

    def test_scoring_and_anonymous_report(self):
        rows = [
            sample(1),
            sample(2),
            sample(3, "Team", "staff@example.test"),
            sample(4, "Team", "staff@example.test"),
            sample(5),
            sample(6, "Family", "other@example.test"),
            sample(7, "Unknown", ""),
        ]
        r = evaluate(iter(rows), 3)
        self.assertEqual(r["trained"], 3)
        self.assertEqual(r["mailwisp"]["total"], 4)
        self.assertEqual(r["sender_rule"]["correct"], 3)
        self.assertEqual(r["most_frequent_folder"]["correct"], 2)
        self.assertEqual(r["unseen_senders"]["total"], 1)
        self.assertEqual(r["unseen_folder"], 1)
        self.assertEqual(r["unflagged"], {"total": 0, "correct": 0, "accuracy": None})
        for token in ("Private", "Family", "example.test", "Unknown", "staff", "Team"):
            self.assertNotIn(token, json.dumps(r))

    def test_threads_and_duplicate_ids_do_not_cross_boundary(self):
        rows = [
            sample(1, thread_id="a"),
            sample(1),
            sample(2, thread_id="a"),
            sample(3, thread_id="b"),
            sample(4, thread_id="b"),
            sample(5),
        ]
        result = evaluate(rows, 1)
        self.assertEqual(result["skipped_duplicates"], 3)
        self.assertEqual(result["mailwisp"]["total"], 2)
        self.assertEqual(result["mailwisp"]["correct"], 2)
        self.assertIsNone(result["unseen_senders"]["accuracy"])

    def test_never_learns_from_test_labels(self):
        rows = [sample(1), sample(2, "Secret"), sample(3, "Secret")]
        result = evaluate(rows, 1)
        self.assertEqual(result["mailwisp"]["correct"], 0)
        self.assertEqual(result["unseen_folder"], 2)

    def test_equal_accuracy_can_hide_both_gains_and_losses(self):
        rows = [
            {"id": str(i), "subject": "Invoice due", "sender": "team@example.test", "folder": f}
            for i, f in enumerate(["Project", "Project", "finance"])
        ]
        report = evaluate(iter(rows), 1)
        self.assertEqual(report["bundled"], {"total": 2, "correct": 1, "accuracy": 0.5})
        self.assertEqual(report["mailwisp"], report["bundled"])
        self.assertEqual(
            report["personalisation"],
            {"helped": 1, "hurt": 1, "both_correct": 0, "both_wrong": 0},
        )
        self.assertEqual(sum(report["unseen_sender_personalisation"].values()), 0)

    def test_new_sender_impact_uses_the_same_distinct_test_messages(self):
        rows = [
            {"id": "1", "subject": "Invoice due", "folder": "Project"},
            {"id": "2", "subject": "Invoice due", "sender": "a@example.test", "folder": "Project"},
            {"id": "2", "subject": "Invoice due", "sender": "a@example.test", "folder": "finance"},
            {"id": "3", "subject": "Invoice due", "folder": "finance"},
            {"id": "4", "sender": "b@example.test", "folder": "Project"},
            {
                "id": "5",
                "subject": "Flight confirmation to Perth",
                "sender": "c@example.test",
                "folder": "travel",
            },
        ]
        report = evaluate(rows, 1)
        self.assertEqual(report["skipped_duplicates"], 1)
        self.assertEqual(
            report["personalisation"],
            {"helped": 1, "hurt": 1, "both_correct": 1, "both_wrong": 1},
        )
        self.assertEqual(
            report["unseen_sender_personalisation"],
            {"helped": 1, "hurt": 0, "both_correct": 1, "both_wrong": 1},
        )
        self.assertEqual(report["unseen_senders"]["total"], 3)
        self.assertEqual(report["no_suggestion"], 1)

    def test_fail_closed(self):
        for items, count in [
            ([], 1),
            ([sample(1)], 1),
            ([sample(1), sample(1)], 1),
            ([sample(1), sample(2)], 0),
            ([sample(1), {}], 1),
        ]:
            with self.assertRaises(ValueError):
                evaluate(items, count)

    def test_cli_preserves_existing_profile(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["--evaluate", "--profile", "unused.json"])

    def test_cli_error_does_not_echo_input(self):
        with (
            patch("sys.stdin", io.StringIO("invalid-private-json")),
            redirect_stderr(io.StringIO()) as err,
            self.assertRaises(SystemExit),
        ):
            main(["--evaluate"])
        self.assertIn("line 1", err.getvalue())
        self.assertNotIn("private-json", err.getvalue())

    def test_cli_default_split(self):
        src = "".join(json.dumps(sample(i)) + "\n" for i in range(55))
        with patch("sys.stdin", io.StringIO(src)), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--evaluate"]), 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["trained"], 50)
        self.assertEqual(result["mailwisp"]["total"], 5)
