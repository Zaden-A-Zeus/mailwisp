import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.message import EmailMessage
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mailwisp import Sorter, read_eml
from mailwisp.cli import main


class PersonalTests(unittest.TestCase):
    sample = ("Falcon project", "The Falcon team will meet tomorrow at noon for the weekly review.")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "private.json"

    def test_custom_folder_survives_reload(self):
        model = Sorter()
        model.learn(*self.sample, "Projects")
        model.save_profile(self.file)
        self.assertNotIn("falcon", self.file.read_text().lower())
        new = Sorter(profile=self.file)
        self.assertEqual(new.predict(*self.sample)["folder"], "Projects")
        new.learn(*self.sample, "events")
        self.assertEqual(new.predict(*self.sample)["folder"], "events")
        self.assertNotEqual(Sorter().predict(*self.sample)["folder"], "Projects")

    def test_no_unrelated_suggestion(self):
        model = Sorter()
        model.learn("fluffex", "nebulon", "Side projects")
        self.assertEqual(model.predict("fluffex", "nebulon")["folder"], "Side projects")
        self.assertIsNone(model.predict("zyxxy")["folder"])

    def test_paired_predictions_match_independent_sorters_with_one_scoring_pass(self):
        base, model = Sorter(), Sorter()
        model.learn("", "", "Bookings", sender="travel@example.test")
        for subject, sender in [
            ("", "travel@example.test"),
            ("", "new@example.test"),
            ("Invoice due", "travel@example.test"),
            ("Flight confirmation to Perth", ""),
        ]:
            expected = base.predict(subject), model.predict(subject, sender=sender)
            with patch.object(model, "scores", wraps=model.scores) as scores:
                self.assertEqual(model.predict_pair(subject, sender=sender), expected)
                scores.assert_called_once_with(subject, "")

    def test_pair_keeps_custom_only_abstention(self):
        model = Sorter()
        model.profile.folders = ["Work", "Home"]
        base, personal = model.predict_pair("Invoice due")
        self.assertEqual(base["folder"], "finance")
        self.assertIsNone(personal["folder"])
        self.assertEqual(personal, model.predict("Invoice due"))

    def test_invalid_teaching(self):
        model = Sorter()
        with self.assertRaises(ValueError):
            model.learn("", "123", "events")
        for label in (" ", "x\ny", "x" * 81):
            with self.assertRaises(ValueError):
                model.learn(*self.sample, label)

    def test_eml_skips_attachments_and_html(self):
        msg = EmailMessage()
        msg["Subject"] = "Café"
        msg.set_content("plain part")
        msg.add_alternative("<p>html part</p>", subtype="html")
        msg.add_attachment("private", filename="attachment.txt")
        self.file.write_bytes(msg.as_bytes())
        subject, body = read_eml(self.file)
        self.assertEqual(subject, "Café")
        self.assertEqual(body.strip(), "plain part")

    def invoke(self, args, text):
        buf, err = StringIO(), StringIO()
        with patch("sys.stdin", StringIO(text)), redirect_stdout(buf), redirect_stderr(err):
            try:
                result = main(args)
            except SystemExit as exc:
                result = exc.code
        return result, buf.getvalue(), err.getvalue()

    def test_cli_teach_and_reload(self):
        args = ["--profile", str(self.file)]
        msg = json.dumps(dict(zip(("subject", "body"), self.sample))) + "\n"
        self.assertEqual(self.invoke(args + ["--learn", "Projects"], msg)[0], 0)
        original = self.file.read_bytes()
        status, out, _ = self.invoke(args, msg * 2)
        self.assertEqual(status, 0)
        self.assertEqual([json.loads(s)["folder"] for s in out.splitlines()], ["Projects"] * 2)
        self.assertEqual(self.file.read_bytes(), original)
        self.assertEqual(self.invoke(args + ["--learn", "Other"], msg * 2)[0], 2)
        self.assertEqual(self.file.read_bytes(), original)

    def test_no_overwriting_other_files(self):
        self.file.write_text('{"other":true}')
        ret, _, _ = self.invoke(["--interactive", "--profile", str(self.file)], "a\nb\nc\n")
        self.assertEqual(ret, 2)
        self.assertEqual(self.file.read_text(), '{"other":true}')

    def test_bad_input_is_not_echoed(self):
        for line in ('{"subject": ["private"]}', "private", '["private"]'):
            status, output, error = self.invoke([], line)
            self.assertEqual(status, 2)
            self.assertIn("Line 1", error)
            self.assertNotIn("private", error + output)
