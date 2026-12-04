import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import build_radar
import email_body
import send_fights
import weekend


SYD = ZoneInfo("Australia/Sydney")
FRIDAY = datetime(2026, 12, 4, 9, tzinfo=SYD)
NAME = "UFC Fight Night: Adesanya vs Kopylov"


def riyadh_fixture():
    venue, country = send_fights.event_venue({
        "competitions": [{"venue": {"address": {"city": "Riyadh", "country": "Saudi Arabia"}}}]
    })
    return {"name": NAME, "sport": "UFC / MMA", "when_utc": datetime(2026, 12, 5, 15, tzinfo=timezone.utc),
            "main_utc": datetime(2026, 12, 5, 18, tzinfo=timezone.utc),
            "fights": ["Israel Adesanya vs Roman Kopylov"], "ids": {}, "watch": "",
            "venue": venue, "venue_country": country}


class FridayMailout(unittest.TestCase):
    def test_riyadh_goes_through_the_real_row_parser_and_email_renderer(self):
        with tempfile.TemporaryDirectory() as root:
            page = Path(root, "index.html")
            page.write_text('<div class="pane" id="pane-fights">' +
                            build_radar.row_html(riyadh_fixture()) + '</div><!-- /pane-fights -->')
            blocks = weekend.lineup(FRIDAY, page_path=page)
        event = blocks[0]["events"][0]
        self.assertTrue(event["anz_fighters"])
        self.assertEqual(event["venue_country"], "saudi arabia")
        self.assertIn("2am", event["day"])
        self.assertIn("main event 5am", event["day"])
        self.assertEqual(email_body.subject(blocks, FRIDAY).count(NAME), 1)
        body = email_body.build(blocks, when=FRIDAY)
        self.assertIn("Riyadh, Saudi Arabia", body)
        self.assertNotIn("IN AUSTRALIA", body)
        self.assertNotIn("home soil", body)

    def test_australian_venue_has_local_copy_but_does_not_repeat(self):
        event = {"name": "Sydney Fight Night", "venue_country": "AU", "day": "Sat", "sub": ""}
        blocks = [{"label": "UFC", "tab": "fights", "events": [event]}]
        self.assertEqual(email_body.subject(blocks, FRIDAY).count(event["name"]), 1)
        self.assertIn("IN AUSTRALIA", email_body.build(blocks, when=FRIDAY))
        self.assertIn("home soil", " ".join(email_body.greeting(blocks, FRIDAY)))

    def test_missing_or_conflicting_venue_does_not_inherit_fighter_flag(self):
        self.assertEqual(send_fights.event_venue({"name": "Aussies on the card"}), ("", ""))
        countries = ("Saudi Arabia", "Australia")
        self.assertEqual(send_fights.event_venue({
            "competitions": [{"venue": {"address": {"country": c}}} for c in countries]}), ("", ""))

    def test_weekly_window_honours_sydney_in_summer_and_winter(self):
        self.assertEqual(send_fights.send_window(FRIDAY.replace(hour=8, minute=53)), "prepare")
        self.assertEqual(send_fights.send_window(datetime(2026, 12, 3, 22, tzinfo=timezone.utc)), "send")
        self.assertEqual(send_fights.send_window(datetime(2026, 7, 2, 23, tzinfo=timezone.utc)), "send")
        self.assertEqual(send_fights.send_window(FRIDAY.replace(minute=14)), "send")
        self.assertEqual(send_fights.send_window(FRIDAY.replace(minute=15)), "closed")
        self.assertEqual(send_fights.send_window(FRIDAY.replace(hour=20)), "closed")
        self.assertEqual(send_fights.send_window(FRIDAY.replace(day=5)), "closed")

    def test_scheduled_send_uses_weekly_id_and_only_sends_once(self):
        self.exercise_sender(FRIDAY, expect_send=True)

    def test_job_that_finishes_prep_at_915_cannot_send(self):
        self.exercise_sender(FRIDAY.replace(minute=15), expect_send=False)

    def exercise_sender(self, ready, expect_send):
        dates = Mock(wraps=datetime)
        dates.now.side_effect = [FRIDAY, FRIDAY.astimezone(timezone.utc), ready, ready, FRIDAY]
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root, ".last_sent")
            with patch.dict(os.environ, {}, clear=True), patch.object(send_fights, "MARKER", str(marker)), \
                    patch.object(send_fights, "datetime", dates), \
                    patch.object(send_fights, "fetch_ufc", return_value=[riyadh_fixture()]), \
                    patch.object(send_fights, "load_boxing", return_value=[]), \
                    patch.object(weekend, "lineup", return_value=[]), patch.object(send_fights, "send") as smtp:
                send_fights.main()
                if expect_send:
                    send_fights.main()
                    self.assertEqual(smtp.call_count, 1)
                    self.assertEqual(smtp.call_args.kwargs["message_id"],
                                     "<bawa-fight-radar.2026-12-04@jagdipsandher-sys.github.io>")
                    self.assertEqual(marker.read_text(), "2026-12-04")
                else:
                    smtp.assert_not_called()
                    self.assertFalse(marker.exists())
