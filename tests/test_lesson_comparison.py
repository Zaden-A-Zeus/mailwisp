import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from mailwisp import Sorter, evaluate
from mailwisp.cli import main


def example(i, folder, sender="team@example.test", **extra):
    return dict(
        id=str(i),
        subject="Your weekly project meeting invitation",
        sender=sender,
        folder=folder,
        **extra,
    )


class LessonComparisonTests(unittest.TestCase):
    def test_middle_snapshot_stops_at_the_requested_lesson(self):
        rows = [{"op": "configure", "folders": ["Home", "Work"]}]
        for i in range(12):
            rows.append(
                {
                    "id": str(i),
                    "sender": f"person{i % 6}@example.test",
                    "folder": "Home" if i % 2 else "Work",
                }
            )
        result = evaluate(iter(rows), 6, compare_after=3, custom_only=True)
        comparison = result["lesson_comparison"]
        self.assertEqual(comparison["all"]["before"]["correct"], 3)
        self.assertEqual(comparison["all"]["after"]["correct"], 6)
        self.assertEqual(
            comparison["all"]["impact"],
            {"helped": 3, "hurt": 0, "both_correct": 3, "both_wrong": 0},
        )
        self.assertEqual(comparison["earlier_folders"], comparison["all"])
        self.assertIsNone(comparison["unseen_senders"]["before"]["accuracy"])

    def test_equal_scores_can_hide_losses_in_earlier_folders(self):
        rows = [
            example(1, "Home"),
            example(2, "Work"),
            example(3, "Work"),
            example(4, "Home"),
            example(5, "Home", "new@example.test"),
            example(6, "Work", ""),
        ]
        for custom in (False, True):
            with self.subTest(custom=custom):
                prefix = [{"op": "configure", "folders": ["Home", "Work"]}] if custom else []
                stream = prefix + rows
                report = evaluate(iter(stream), 2, custom_only=custom, compare_after=1)
                comparison = report.pop("lesson_comparison")
                self.assertEqual(report, evaluate(stream, 2, custom_only=custom))
                earlier = evaluate(prefix + rows[:1] + rows[2:], 1, custom_only=custom)
                overall = comparison["all"]
                self.assertEqual(overall["before"], earlier["mailwisp"])
                self.assertEqual(overall["after"], report["mailwisp"])
                self.assertEqual(overall["unflagged_before"], earlier["unflagged"])
                self.assertEqual(overall["unflagged_after"], report["unflagged"])
                self.assertEqual(overall["before"], overall["after"])
                self.assertEqual(
                    overall["impact"], {"helped": 2, "hurt": 2, "both_correct": 0, "both_wrong": 0}
                )
                retention = comparison["earlier_folders"]
                self.assertEqual(retention["before"], {"correct": 2, "total": 2, "accuracy": 1.0})
                self.assertEqual(retention["impact"]["hurt"], 2)
                self.assertEqual(retention["after"]["correct"], 0)
                unseen = comparison["unseen_senders"]
                self.assertEqual(unseen["after"], report["unseen_senders"])
                self.assertEqual(unseen["impact"]["hurt"], 1)
                self.assertEqual(unseen["before"]["total"], 1)

    def test_comparison_uses_distinct_lessons_and_full_training_sender_set(self):
        rows = [
            {"op": "configure", "folders": ["Home", "Work"]},
            example(1, "Home", thread_id="a"),
            example(1, "Work"),
            example(2, "Work", thread_id="a"),
            {"id": "3", "sender": "Other <later@example.test>", "folder": "Work"},
            {"id": "4", "sender": "LATER@example.test", "folder": "Work"},
            {"id": "5", "sender": "never@example.test", "folder": "Work"},
            example(6, "Home", thread_id="a"),
        ]
        report = evaluate(iter(rows), 2, custom_only=True, compare_after=1)
        self.assertEqual(report["skipped_duplicates"], 3)
        self.assertEqual(report["no_suggestion"], 1)
        comparison = report["lesson_comparison"]
        self.assertEqual(comparison["compare_after"], 1)
        self.assertEqual(
            comparison["all"]["impact"],
            {"helped": 1, "hurt": 0, "both_correct": 0, "both_wrong": 1},
        )
        self.assertEqual(comparison["unseen_senders"]["before"]["total"], 1)
        self.assertEqual(comparison["unseen_senders"]["impact"]["both_wrong"], 1)
        self.assertEqual(comparison["earlier_folders"]["before"]["total"], 0)
        self.assertIsNone(comparison["earlier_folders"]["after"]["accuracy"])
        self.assertIsNone(comparison["all"]["unflagged_before"]["accuracy"])

    def test_cli_comparison_is_aggregate_only(self):
        rows = [
            {"op": "configure", "folders": ["Home", "Work"]},
            example(1, "Home"),
            example(2, "Work"),
            example(3, "Work", thread_id="private-thread"),
        ]
        data = "\n".join(json.dumps(row) for row in rows)
        with (
            patch("sys.stdin", io.StringIO(data)),
            patch.object(Sorter, "save_profile", side_effect=AssertionError),
            redirect_stdout(io.StringIO()) as out,
        ):
            args = ["--evaluate", "--custom-only", "--train-count", "2", "--compare-after", "1"]
            self.assertEqual(main(args), 0)
        self.assertEqual(
            json.loads(out.getvalue()), evaluate(rows, 2, custom_only=True, compare_after=1)
        )
        for token in ("Home", "Work", "example.test", "weekly", "private-thread"):
            self.assertNotIn(token, out.getvalue())

    def test_bad_counts_and_modes_fail_before_reading_mail(self):
        for count in (False, True, 0, -1, 1.5, "1", 2, 3):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "comparison"):
                evaluate(None, 2, compare_after=count)
        for args in (
            ["--compare-after", "0"],
            ["--compare-after", "1"],
            ["--evaluate", "--train-count", "1", "--compare-after", "1"],
            ["--demo", "--compare-after", "1"],
        ):
            with (
                patch("sys.stdin", io.StringIO("private")) as source,
                redirect_stderr(io.StringIO()) as err,
                self.assertRaises(SystemExit) as exit_code,
            ):
                main(args)
            self.assertEqual(exit_code.exception.code, 2)
            self.assertEqual(source.tell(), 0)
            self.assertNotIn("private", err.getvalue())
        with self.assertRaisesRegex(ValueError, "distinct examples"):
            evaluate([example(1, "Home"), example(2, "Work")], 2, compare_after=1)
