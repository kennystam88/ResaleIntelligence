import os
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

import database
from market_valuation import get_market_valuations
from opportunity_lab import (budget_plan, evidence_details, inventory_checks, listing_clues,
                             spelling_variants, weekly_review)
from studio_insights import market_snapshot
from workspace_data import Workspace


class OpportunityLabTests(unittest.TestCase):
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

    def test_search_variants_and_clues(self):
        self.assertIn("bosh drill", spelling_variants(["Bosch drill"]))
        self.assertEqual(spelling_variants(["camera"]), [])
        self.assertIn("Possible bundle", listing_clues("Job lot bundle of tools"))
        self.assertIn("Confirm storage or specification", listing_clues("iPhone", "Phones and Tablets"))

    def test_budget_selects_affordable_combination(self):
        rows = [{"listing_id": i, "purchase_price": cost, "eligible": True,
                 "lab": {"risk_adjusted_profit": value}}
                for i, cost, value in ((1, 60, 40), (2, 40, 30), (3, 35, 26))]
        plan = budget_plan(rows, 75)
        self.assertEqual(plan["listing_ids"], [2, 3])
        self.assertEqual(plan["remaining"], 0)

    def test_evidence_exclusion_affects_valuation_and_trends(self):
        with closing(database.get_connection()) as db:
            product = db.execute("INSERT INTO products (brand,model,category) VALUES ('DeWalt','DCD796','Power Tools')").lastrowid
            ids = []
            for n in range(5):
                ids.append(db.execute("""INSERT INTO completed_sales
                    (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                    VALUES (?, 'eBay UK', 'DeWalt DCD796 drill', ?, 'Used', '2026-01-10', 'test', 1)""",
                    (product, 50+n)).lastrowid)
            db.commit()
        key = (product, "Used", None)
        result = get_market_valuations([key], excluded_sale_ids={ids[0]})[key]
        self.assertEqual(result["sales_count"], 4)
        self.assertEqual(len(evidence_details(product)["sales"]), 5)
        self.assertEqual(market_snapshot(date(2026, 2, 1), {ids[0]})["products"][str(product)]["recent_sales"], 4)

    def test_manual_approval_includes_only_selected_evidence(self):
        with closing(database.get_connection()) as db:
            product = db.execute("INSERT INTO products (brand,model,category) VALUES ('DeWalt','DCD796','Power Tools')").lastrowid
            ids = []
            for price in (50, 55, 60, 65):
                ids.append(db.execute("""INSERT INTO completed_sales
                    (product_id,marketplace,title,sale_price,condition,sold_at,data_source,verified)
                    VALUES (?, 'eBay UK', 'DeWalt DCD796 drill', ?, 'Used', '2026-01-10', 'test', 0)""",
                    (product, price)).lastrowid)
            db.commit()
        key = (product, "Used", None)
        self.assertFalse(get_market_valuations([key])[key]["valuation_available"])
        result = get_market_valuations([key], approved_sale_ids=ids[:3])[key]
        self.assertEqual(result["sales_count"], 3)
        self.assertEqual(market_snapshot(date(2026, 2, 1), approved_sale_ids=ids[:3])["products"][str(product)]["recent_sales"], 3)

    def test_stock_references_reconciliation_and_weekly_review(self):
        workspace = Workspace.model_validate({"purchases": [
            {"title": "Drill", "bought_at": "2026-01-01", "purchase_price": 20},
            {"title": "Drill", "bought_at": "2026-01-01", "purchase_price": 20, "sale_price": 45,
             "sold_at": "2026-01-10", "fees": 5}],
            "decisions": [{"listing_id": 1, "title": "Drill", "outcome": "skip",
                           "decided_at": "2026-01-10", "predicted_profit": 15}]}).model_dump(mode="json")
        self.assertNotEqual(workspace["purchases"][0]["stock_ref"], workspace["purchases"][1]["stock_ref"])
        self.assertEqual(inventory_checks(workspace)["capital_by_category"]["Other / Unclassified"]["amount"], 20)
        report = weekly_review(workspace, date(2026, 1, 12))
        self.assertEqual(report["profit"], 20)
        self.assertEqual(report["skipped_estimates"], 15)


if __name__ == "__main__":
    unittest.main()
