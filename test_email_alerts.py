import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import database
import email_alerts


class EmailAlertTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        self.env = patch.dict(os.environ, {"DATABASE_URL": "", "EMAIL_ALERTS_ENABLED": "true",
            "ALERT_EMAIL_TO": "recipient@example.com", "ALERT_EMAIL_FROM": "sender@example.com",
            "SMTP_HOST": "mail.example.com", "SMTP_PORT": "465"})
        self.env.start()
        database.initialise_database()
        self.now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        self.row = {"item": {"id": 1, "is_demo": 0, "title": "Test drill", "purchase_price": 30,
                             "listing_url": "https://www.ebay.co.uk/itm/123"},
                    "score": {"eligible": True, "rating": "STRONG"},
                    "profit": {"net_profit": 20, "roi": 40}}

    def tearDown(self):
        self.env.stop()
        self.path.stop()
        self.directory.cleanup()

    def test_sends_once_without_repeating_listing(self):
        sender = Mock()
        self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now, sender), "sent")
        self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now, sender), "daily_limit_reached")
        self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now + timedelta(days=1), sender), "no_new_alerts")
        sender.assert_called_once()

    def test_disabled_and_uncertain_delivery(self):
        sender = Mock(side_effect=OSError("test"))
        with patch.dict(os.environ, {"EMAIL_ALERTS_ENABLED": "false"}):
            self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now, sender), "disabled")
        sender.assert_not_called()
        self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now, sender), "delivery_uncertain")
        self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now + timedelta(days=1), sender), "no_new_alerts")

    def test_daily_summary_can_repeat_eligible_items(self):
        sender = Mock()
        with patch.dict(os.environ, {"EMAIL_DAILY_SUMMARY_ENABLED": "true"}):
            self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now, sender), "sent")
            self.assertEqual(email_alerts.deliver_alerts(lambda: [self.row], self.now + timedelta(days=1), sender), "sent")
        self.assertEqual(sender.call_count, 2)
