import unittest

from mailwisp import Sorter


class TestSorter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = Sorter()

    def test_empty(self):
        for text in ("", "12345", "zzyyxxww"):
            answer = self.model.predict(text)
            self.assertTrue(answer["review"])
            self.assertIsNone(answer["folder"])

    def test_folders(self):
        self.assertEqual(len(self.model.labels), 9)
        self.assertEqual(
            self.model.predict("Invoice due", "Please pay invoice 182 by Friday.")["folder"],
            "finance",
        )
        self.assertEqual(
            self.model.predict("Booking confirmed", "Flight SYD to PER. Boarding pass attached.")[
                "folder"
            ],
            "travel",
        )

    def test_review(self):
        self.assertTrue(self.model.predict("hi", "ok")["review"])
        self.assertTrue(self.model.predict("Hey")["review"])

    def test_suspicious_is_always_reviewed(self):
        from unittest.mock import patch

        scores = [float(label == "suspicious") for label in self.model.labels]
        with patch.object(self.model, "scores", return_value=(scores, 12)):
            self.assertTrue(self.model.predict("test")["review"])


if __name__ == "__main__":
    unittest.main()
