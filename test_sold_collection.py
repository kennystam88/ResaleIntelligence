import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import database
import sold_collection
from main import opportunity_rank


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        self.env = patch.dict(os.environ, {"DATABASE_URL": "", "SOLD_COLLECTION_ENABLED": "true",
                                          "SOLDCOMPS_API_KEY": "test-fixture"})
        self.env.start()
        database.initialise_database()
        self.now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        self.queue = lambda: [{"product_id": 1, "query": "Dyson V7"},
                              {"product_id": 2, "query": "DeWalt DCD796"}]

    def tearDown(self):
        self.env.stop()
        self.path.stop()
        self.directory.cleanup()

    @patch("sold_collection._sync_product_sales", return_value={"sales_imported": 4})
    def test_daily_limit_and_rotation(self, sync):
        self.assertEqual(sold_collection.collect_once(self.queue, self.now)["imported"], 4)
        self.assertEqual(sold_collection.collect_once(self.queue, self.now)["status"], "daily_limit_reached")
        sold_collection.collect_once(self.queue, self.now + timedelta(days=1))
        self.assertEqual(sync.call_count, 2)
        self.assertEqual(sync.call_args.args[0], 2)
        self.assertEqual(sync.call_args.args[1], 25)

    @patch("sold_collection._sync_product_sales")
    def test_disabled_and_unconfigured_do_not_call_provider(self, sync):
        with patch.dict(os.environ, {"SOLD_COLLECTION_ENABLED": "false"}):
            self.assertEqual(sold_collection.collect_once(self.queue, self.now)["status"], "disabled")
        with patch.dict(os.environ, {"SOLDCOMPS_API_KEY": ""}):
            self.assertEqual(sold_collection.collect_once(self.queue, self.now)["status"], "provider_not_configured")
        sync.assert_not_called()

    @patch("sold_collection._sync_product_sales", side_effect=ValueError("test failure"))
    def test_failed_attempt_does_not_repeat_today(self, sync):
        self.assertEqual(sold_collection.collect_once(self.queue, self.now)["status"], "failed")
        self.assertEqual(sold_collection.collect_once(self.queue, self.now)["status"], "daily_limit_reached")
        sync.assert_called_once()
        self.assertEqual(sold_collection.collection_status()["last_run"]["status"], "failed")


class RankingTests(unittest.TestCase):
    def row(self, eligible, profit, demo=False):
        return {"item": {"is_demo": demo}, "score": {"eligible": eligible, "score": 90},
                "valuation": {"valuation_available": True, "confidence_score": 80},
                "profit": {"net_profit": profit, "roi": 30}}

    def test_eligible_before_higher_unconfirmed_profit(self):
        rows = [self.row(False, 100), self.row(True, 20), self.row(True, 40), self.row(True, 500, True)]
        ranked = sorted(rows, key=opportunity_rank, reverse=True)
        self.assertEqual([row["profit"]["net_profit"] for row in ranked], [40, 20, 100, 500])
