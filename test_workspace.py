import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import database
import ebay_scanner
import workspace_data as ws
from profit_calculator import calculate_profit
from opportunity_scoring import score_opportunity


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        self.env = patch.dict(os.environ, {"DATABASE_URL": ""})
        self.env.start()
        self.authorise = patch.object(ws, "_authorise")
        self.authorise.start()
        database.initialise_database()

    def tearDown(self):
        self.authorise.stop()
        self.env.stop()
        self.path.stop()
        self.directory.cleanup()

    def test_workspace_persists_and_rejects_stale_edits(self):
        initial = ws.load_workspace()
        data = ws.WorkspaceUpdate(version=0, workspace=ws.Workspace(
            rules=ws.BuyingRules(min_buy=20, max_buy=100, categories=["Cameras"]), watchlist=[12]))
        saved = ws.update_workspace(data, "test")
        self.assertEqual(saved["version"], 1)
        self.assertEqual(ws.load_workspace()["workspace"]["watchlist"], [12])
        self.assertEqual(ws.saved_rules().max_buy, 100)
        with self.assertRaises(ws.HTTPException) as error:
            ws.update_workspace(data, "test")
        self.assertEqual(error.exception.status_code, 409)

    def test_category_and_budget_rules_apply_to_scanner(self):
        rules = ws.BuyingRules(min_buy=20, max_buy=100, categories=["Cameras"])
        result = ebay_scanner.apply_buying_rules({"min_price": 15, "max_price": 80,
            "search_terms": ["cordless drill", "camera lens"]}, rules)
        self.assertEqual(result["search_terms"], ["camera lens"])
        self.assertEqual(result["max_price"], 100)

    def test_price_history_records_changes_only(self):
        with closing(database.get_connection()) as c:
            listing = c.execute("INSERT INTO listings (marketplace,title,purchase_price) VALUES ('eBay UK','Test',50)").lastrowid
            for price in (50, 50, 40, 40):
                ebay_scanner.record_listing_price(c, listing, price, "2026-12-20T00:00:00+00:00")
            c.commit()
            self.assertEqual(c.execute("SELECT COUNT(*) FROM listing_price_history").fetchone()[0], 2)

    def test_custom_profit_thresholds_are_used_in_scoring(self):
        profit = calculate_profit(30, 70, minimum_profit=50, minimum_roi=100)
        score = score_opportunity(profit, {"valuation_available": True, "sales_count": 5,
            "recent_sales_count": 5, "freshness": "recent", "confidence_score": 90},
            {"confidence": 1, "is_resale_item": True}, {"risk_level": "Low"})
        self.assertFalse(score["eligible"])
        self.assertIn("Below £50 minimum profit", score["reasons"])
