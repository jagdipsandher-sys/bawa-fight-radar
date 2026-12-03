import os
import unittest
from datetime import datetime
from unittest.mock import patch, MagicMock

import collect_feedback as feedback

FRIDAY = datetime(2026, 12, 4, 9, 17, tzinfo=feedback.SYD)
ITEM = {"id": "12345678-1234-1234-1234-123456789012", "category": "Problem",
        "details": "The boxing event link does not open.", "section": "Boxing", "name": "Visitor"}


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GMAIL_USER": "owner@example.com",
            "GMAIL_APP_PASSWORD": "test", "MAIL_TO": "other@example.com"}, clear=True))
        self.smtp = self.enterContext(patch.object(feedback, "send"))
        self.imap = self.enterContext(patch.object(feedback.imaplib, "IMAP4_SSL"))
        self.enterContext(patch.object(feedback, "select_all_mail"))
        self.fetch = self.enterContext(patch.object(feedback, "fetch", return_value=[]))
        self.sent = self.enterContext(patch.object(feedback, "already_sent", return_value=False))
        self.actions = []
        self.items = [ITEM]
        self.last_sent = None
        self.api = self.enterContext(patch.object(feedback, "api", side_effect=self.fake_api))

    def fake_api(self, action=None, **values):
        self.actions.append(action)
        if action is None:
            return {"counts": {"total": len(self.items)}, "last_sent_at": self.last_sent}
        if action == "prepare":
            return {"digest": {"id": "digest-123"}, "items": self.items}
        return {"ok": True}

    def test_no_feedback_sends_nothing(self):
        self.items = []
        feedback.main(FRIDAY)
        self.smtp.assert_not_called()
        self.assertNotIn("sent", self.actions)

    def test_non_friday_does_not_send_or_access_mail(self):
        feedback.main(FRIDAY.replace(day=3))
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_summary_is_only_to_jack_and_stays_awaiting_approval(self):
        feedback.main(FRIDAY)
        self.smtp.assert_called_once()
        self.assertEqual(os.environ["MAIL_TO"], feedback.OWNER)
        self.assertFalse(self.smtp.call_args.kwargs["include_subscribers"])
        self.assertIn("Awaiting Jack", self.smtp.call_args.args[1])
        self.assertEqual(self.smtp.call_args.kwargs["message_id"], "<feedback-digest-123@bawa-fight-radar.local>")
        self.assertEqual(self.actions[-1], "sent")

    def test_mail_failure_keeps_summary_unacknowledged(self):
        self.smtp.side_effect = RuntimeError("Mail failed")
        with self.assertRaises(RuntimeError):
            feedback.main(FRIDAY)
        self.assertNotIn("sent", self.actions)

    def test_sent_mail_prevents_duplicate_after_receipt_failure(self):
        self.sent.return_value = True
        feedback.main(FRIDAY)
        self.smtp.assert_not_called()
        self.assertEqual(self.actions[-1], "sent")

    def test_later_friday_run_leaves_new_feedback_for_next_week(self):
        self.last_sent = "2026-12-03T22:05:00Z"
        feedback.main(FRIDAY)
        self.smtp.assert_not_called()
        self.assertNotIn("prepare", self.actions)

    def test_check_mode_never_sends_or_mutates_records(self):
        self.fetch.return_value = [ITEM]
        feedback.main(FRIDAY, check=True)
        self.smtp.assert_not_called()
        self.assertEqual(self.actions, [None])

    def test_legacy_email_saved_before_summary(self):
        self.fetch.return_value = [ITEM]
        feedback.main(FRIDAY)
        self.assertLess(self.actions.index("import"), self.actions.index("prepare"))

    def test_feedback_text_is_escaped_in_summary(self):
        body = feedback.build_summary([{**ITEM, "details": '<img src=x onerror="bad()">', "name": "<script>"}])
        self.assertNotIn("<img", body)
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;img", body)

    def test_readonly_all_mail_selection(self):
        # Exercise the real selector separately from the patched setup helper.
        import importlib.util
        spec = importlib.util.spec_from_file_location("feedback_selector", feedback.__file__)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        mailbox = MagicMock()
        mailbox.list.return_value = ("OK", [b'(\\HasNoChildren \\All) "/" "[Gmail]/All Mail"'])
        mailbox.select.return_value = ("OK", [b"0"])
        module.select_all_mail(mailbox)
        mailbox.select.assert_called_once_with('"[Gmail]/All Mail"', readonly=True)


if __name__ == "__main__":
    unittest.main()
