import os
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import database
import ebay_scanner
from studio_insights import (category_durations, hours_until, inventory_report,
                             listing_insight, market_snapshot, scenario_profit, search_performance)
from workspace_data import Workspace


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        self.env = patch.dict(os.environ, {"DATABASE_URL": ""})
        self.env.start()
        database.initialise_database()

    def tearDown(self):
        self.env.stop()
        self.path.stop()
        self.directory.cleanup()

    def test_inventory_reports_returns_costs_and_forecasts(self):
        workspace = {"studio_settings": {"budget": 100, "stock_review_days": 10}, "purchases": [
            {"title": "Drill", "category": "Power Tools", "bought_at": "2026-01-01",
             "sold_at": "2026-01-11", "purchase_price": 20, "sale_price": 50,
             "fees": 5, "postage": 3, "other_costs": 2, "estimated_profit": 25},
            {"title": "Camera", "category": "Cameras", "bought_at": "2026-01-01",
             "purchase_price": 30, "sale_price": 60, "returned": True, "return_cost": 4}]}
        report = inventory_report(workspace, date(2026, 2, 1))
        self.assertEqual(report["realised_profit"], 20)
        self.assertEqual(report["capital_tied_up"], 34)
        self.assertEqual(report["budget_remaining"], 66)
        self.assertEqual(report["monthly"], {"2026-01": 20})
        self.assertEqual(report["mean_absolute_error"], 5)
        self.assertTrue(report["items"][1]["review"])

    def test_duration_requires_three_dated_sales(self):
        p = {"category": "Cameras", "bought_at": "2026-01-01", "sold_at": "2026-01-11", "sale_price": 50}
        self.assertEqual(category_durations({"purchases": [p, p]}), {})
        self.assertEqual(category_durations({"purchases": [p, p, p]})["Cameras"]["days"], 10)

    def test_market_uses_verified_dated_sales(self):
        with closing(database.get_connection()) as db:
            product = db.execute("INSERT INTO products (brand,model,category) VALUES ('A','B','Cameras')").lastrowid
            for price, verified in ((40, 1), (60, 1), (999, 0)):
                db.execute("""INSERT INTO completed_sales (product_id,marketplace,title,sale_price,sold_at,data_source,verified)
                    VALUES (?, 'eBay UK', 'A B', ?, '2026-01-10', 'test', ?)""", (product, price, verified))
            db.commit()
        market = market_snapshot(date(2026, 2, 1))
        self.assertEqual(market["products"][str(product)]["recent_sales"], 2)
        self.assertEqual(market["category_months"][0]["median"], 50)

    def test_insight_targets_risk_and_break_even(self):
        row = {"listing_id": 2, "title": "DeWalt drill", "purchase_price": 30,
               "resale_estimate": 80, "net_profit": 25, "eligible": True, "product_id": 1,
               "valuation": {"sales_count": 5, "confidence_score": 90}}
        w = {"searches": [{"term": "drill", "enabled": True, "target_price": 35}],
             "studio_settings": {"alert_enabled": True, "minimum_alert_profit": 20, "budget": 40}}
        result = listing_insight(row, w, {"products": {"1": {"active_listings": 6, "recent_sales": 3}}})
        self.assertEqual(result["recommendation"], "Buy")
        self.assertEqual(result["target_hit"], "drill")
        self.assertTrue(result["alert"])
        self.assertEqual(result["saturation_ratio"], 2)
        self.assertTrue(result["within_budget"])
        self.assertIsNotNone(result["break_even"])

    def test_scenario_and_end_time(self):
        result = scenario_profit(20, 80, {"fee_rate": .1, "postage": 4, "packaging": 1}, travel=5)
        self.assertEqual(result["net_profit"], 42)
        self.assertEqual(hours_until("2026-01-02T00:00:00Z", datetime(2026, 1, 1, tzinfo=timezone.utc)), 24)
        self.assertIsNone(hours_until("unknown"))

    def test_saved_searches_and_schedule(self):
        w = Workspace.model_validate({"searches": [{"term": "drill"}, {"term": "camera", "enabled": False}],
                                      "studio_settings": {"scan_minutes": 10}})
        with patch.object(ebay_scanner, "load_workspace", return_value={"version": 1, "workspace": w.model_dump()}):
            settings = ebay_scanner.apply_studio_preferences({"search_terms": ["camera", "lens"], "scan_interval_seconds": 900})
        self.assertEqual(settings["search_terms"], ["lens", "drill"])
        self.assertEqual(settings["scan_interval_seconds"], 600)
        self.assertEqual(search_performance(w.model_dump())["drill"]["observed"], 0)


if __name__ == "__main__":
    unittest.main()
