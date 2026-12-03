import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import mock_open, patch

import send_fights


def subscriber(email, active=True):
    return {"email": email, "active": active,
            "consent": {"source": "personally asked to join", "date": "2026-12-03"}}


class PrivateSubscriberTests(unittest.TestCase):
    def setUp(self):
        self.private = {"subscribers": [subscriber("new@example.com"),
                                       subscriber("paused@example.com", False),
                                       subscriber("CORE@example.com")]}
        self.env = {"GMAIL_USER": "sender@example.com", "GMAIL_APP_PASSWORD": "test",
                    "MAIL_TO": "core@example.com",
                    "PRIVATE_SUBSCRIBERS_JSON": json.dumps(self.private)}
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.enterContext(patch("builtins.open", mock_open(read_data=json.dumps(
            {"subscribers": [subscriber("legacy@example.com")]}))))
        self.smtp = self.enterContext(patch("send_fights.smtplib.SMTP_SSL"))
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_weekly_send_includes_private_and_legacy_once(self):
        send_fights.send("Weekly", "<p>Weekly</p>")
        message = self.smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertEqual(str(message["Bcc"]),
                         "core@example.com, legacy@example.com, new@example.com")
        self.assertNotIn("new@example.com", str(message["To"]))

    def test_one_off_send_excludes_all_subscribers(self):
        send_fights.send("One off", "<p>One off</p>", include_subscribers=False)
        message = self.smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertEqual(str(message["Bcc"]), "core@example.com")

    def test_unconfigured_private_list_preserves_existing_list(self):
        os.environ.pop("PRIVATE_SUBSCRIBERS_JSON")
        self.assertEqual(send_fights.subscribers(), ["legacy@example.com"])

    def test_private_list_works_without_legacy_file(self):
        with patch("builtins.open", side_effect=FileNotFoundError):
            self.assertEqual(send_fights.subscribers(), ["new@example.com", "CORE@example.com"])

    def test_invalid_private_config_stops_before_smtp_without_exposing_addresses(self):
        invalid = ["broken", "[]", '{"subscribers":{}}',
                   json.dumps({"subscribers": [{"email": "new@example.com", "active": True}]}),
                   json.dumps({"subscribers": [subscriber("bad-address")]}),
                   json.dumps({"subscribers": [{**subscriber("new@example.com"), "active": "false"}]})]
        for raw in invalid:
            with self.subTest(raw=raw):
                os.environ["PRIVATE_SUBSCRIBERS_JSON"] = raw
                with self.assertRaises(ValueError) as result:
                    send_fights.send("Weekly", "<p>Weekly</p>")
                self.assertNotIn("new@example.com", str(result.exception))
                self.smtp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
