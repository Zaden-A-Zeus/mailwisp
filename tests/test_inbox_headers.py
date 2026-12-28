import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mailwisp import Message, Sorter, read_eml, recent
from mailwisp.inbox import exported, fingerprint, from_directory
from mailwisp.profile import sender_identity


class HeaderClient:
    """Fake the existing bounded IMAP header fetch."""

    def __init__(self, *headers):
        self.headers = headers

    def select(self, name, readonly):
        return "OK", [str(len(self.headers)).encode()]

    def fetch(self, rng, fields):
        return "OK", [
            (f"{n} (UID {n}".encode(), raw[:16384]) for n, raw in enumerate(self.headers, 1)
        ]


def padded(length, suffix):
    prefix = b"Subject: Note\r\n"
    return prefix + b" " * (length - len(prefix) - len(suffix)) + suffix


class InboxHeaderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "example.eml"

    def test_imap_skips_truncated_headers_but_keeps_complete_boundary(self):
        first = b"\r\nFrom: team@example.test"
        partial = padded(16384, first) + b"\r\nFrom: other@example.test\r\n\r\n"
        complete = padded(16384, first + b"\r\nMessage-ID: <ok@example.test>\r\n\r\n")
        bare_lf = padded(16384, first + b"\n\n") + b"From: other@example.test\r\n\r\n"
        messages = recent(HeaderClient(partial, bare_lf, complete))
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].sender, "team@example.test")
        self.assertEqual(messages[0].key, "<ok@example.test>")

    def test_imap_early_blank_line_discards_both_identities(self):
        for separator in (b"\n\n", b"\r\r", b"\r\n\r\n", b"\n\r\n"):
            headers = b"From: team@example.test\r\nMessage-ID: <first@example.test>"
            trailing = b"From: other@example.test\r\nMessage-ID: <other@example.test>\r\n\r\n"
            raw = headers + separator + trailing
            for preview in (b"Subject: Note\r\n" + raw, padded(16384, b"\r\n" + raw)):
                with self.subTest(separator=separator, size=len(preview)):
                    (item,) = recent(HeaderClient(preview))
                    self.assertEqual(item.subject.strip(), "Note")
                    self.assertEqual(item.sender, "")
                    self.assertEqual(item.key, fingerprint(item.subject, ""))

    def test_export_checks_for_a_second_sender_beyond_64_kib(self):
        raw = padded(65536, b"\r\nFrom: team@example.test")
        self.path.write_bytes(
            raw + b"\r\nFrom: other@example.test\r\nMessage-ID: <full@example.test>\r\n\r\nBody"
        )
        item = exported(self.path)
        self.assertEqual(item.sender, "")
        self.assertEqual(item.key, "<full@example.test>")
        self.assertEqual(item.body, "Body")
        model = Sorter()
        item.teach(model, "Project")
        self.assertIsNone(model.predict(sender="team@example.test")["folder"])

    def test_duplicate_ids_fall_back_to_distinct_keys(self):
        ids = b"Message-ID: <one@example.test>\r\nMessage-ID: <two@example.test>\r\n\r\n"
        messages = recent(HeaderClient(b"Subject: First\r\n" + ids, b"Subject: Second\r\n" + ids))
        self.assertEqual(
            [item.key for item in messages], [fingerprint(s, "") for s in ("Second", "First")]
        )

    def test_oversize_export_metadata_is_ignored_per_field(self):
        padding = b"x" * 4097
        self.path.write_bytes(
            b"From: " + padding + b" <team@example.test>\r\nMessage-ID: <ok@example.test>\r\n\r\n"
        )
        self.assertEqual(exported(self.path), Message("<ok@example.test>", ""))
        self.path.write_bytes(
            b"From: team@example.test\r\nMessage-ID: <" + padding + b"@example.test>\r\n\r\n"
        )
        self.assertEqual(
            exported(self.path),
            Message(fingerprint("", "team@example.test", ""), "", "team@example.test"),
        )

    def test_malformed_group_cannot_break_setup_or_direct_sender_input(self):
        sender = "Team:,; <a@example.test>"
        bad = f"From: {sender}\r\nSubject: First\r\n\r\n".encode()
        good = b"From: a@example.test\r\nSubject: Second\r\n\r\n"
        self.assertEqual(
            [m.sender for m in recent(HeaderClient(bad, good))], ["a@example.test", ""]
        )
        self.path.write_bytes(bad)
        self.assertEqual(exported(self.path).sender, "")
        self.assertEqual(sender_identity(sender), sender.casefold())

    def test_unfinished_domain_literals_do_not_interrupt_either_adapter(self):
        bad_sender = b"From: a@[ \r\nSubject: First\r\n\r\n"
        bad_id = b"Subject: Second\r\nMessage-ID: <a@[ \r\n\r\n"
        good = b"Subject: Third\r\nFrom: team@example.test\r\n\r\n"
        batch = [bad_sender, bad_id, good]
        for i, raw in enumerate(batch):
            self.path.with_name(f"{i}.eml").write_bytes(raw)
        for items in (recent(HeaderClient(*batch)), list(from_directory(self.path.parent))):
            by_subject = {m.subject: m for m in items}
            self.assertEqual(set(by_subject), {"First", "Second", "Third"})
            self.assertEqual(by_subject["First"].sender, "")
            self.assertEqual(by_subject["Third"].sender, "team@example.test")
            # Python versions can differ on whether they recover an incomplete ID.
            self.assertTrue(by_subject["Second"].key)

    def test_hidden_second_from_prevents_sender_matching(self):
        for headers in (
            b"From : other@example.test\r\nFrom: team@example.test",
            b"From: team@example.test\r\nFrom : other@example.test",
            b"From: team@example.test\r\nbroken line\r\nFrom: other@example.test",
            b" From: other@example.test\r\nFrom: team@example.test",
            b"Subject: Note\r\nFrom other@example.test\r\nFrom: team@example.test",
        ):
            raw = headers + b"\r\n\r\n"
            self.path.write_bytes(raw)
            self.assertEqual(exported(self.path).sender, "")
            self.assertEqual(recent(HeaderClient(raw))[0].sender, "")

    def test_quoted_from_in_body_does_not_change_export_sender(self):
        for boundary in (b"\r\n\r\n", b"\n\n", b"\r\r", b"\n\r\n", b"\r\n\r", b"\r\n\n"):
            with self.subTest(boundary=boundary):
                self.path.write_bytes(
                    b"From: team@example.test" + boundary + b"From : quoted@example.test"
                )
                self.assertEqual(exported(self.path).sender, "team@example.test")

    def test_unreadable_mime_does_not_abort_directory_import(self):
        good = self.path.with_name("good.eml")
        good.write_bytes(b"Subject: Usable\r\n\r\nBody")
        for content_type in (
            b"text/plain; charset=unknown-private-charset",
            b"(" * 1400 + b")" * 1400 + b"text/plain",
        ):
            self.path.write_bytes(b"Content-Type: " + content_type + b"\r\n\r\nPrivate")
            with self.assertRaisesRegex(
                ValueError, "^Cannot decode the email format or character set[.]$"
            ):
                read_eml(self.path)
            self.assertEqual(list(from_directory(self.path.parent)), [exported(good)])

    def test_nested_comments_cannot_stop_a_batch_or_hide_other_fields(self):
        nested = b"(" * 1400 + b"comment" + b")" * 1400
        bad_sender = (
            b"From: " + nested + b" <team@example.test>\r\n"
            b"Subject: First\r\nMessage-ID: <first@example.test>\r\n\r\n"
        )
        bad_id = (
            b"Message-ID: " + nested + b" <second@example.test>\r\n"
            b"Subject: Second\r\nFrom: team@example.test\r\n\r\n"
        )
        valid = (
            b"Subject: Third\r\nFrom: other@example.test\r\nMessage-ID: <ok@example.test>\r\n\r\n"
        )
        self.assertEqual(
            recent(HeaderClient(bad_sender, bad_id, valid)),
            [
                Message("<ok@example.test>", "Third", "other@example.test"),
                Message(fingerprint("Second", "team@example.test"), "Second", "team@example.test"),
                Message("<first@example.test>", "First"),
            ],
        )
        self.path.write_bytes(bad_sender + b"Still readable")
        self.assertEqual(
            exported(self.path), Message("<first@example.test>", "First", "", "Still readable")
        )
