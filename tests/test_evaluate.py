import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from mailwisp import evaluate
from mailwisp.cli import main


def sample(i, label="Family", sender="first@example.test", **extra):
    return dict(id=str(i), subject="Private subject", sender=sender, folder=label, **extra)


class EvaluationTests(unittest.TestCase):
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
