import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

import database
import manual_evaluator
from manual_evaluator import ManualEvaluationInput
from workspace_data import BuyingRules


class ManualEvaluationInputTests(unittest.TestCase):
    def test_accepts_valid_manual_item(self):
        item = ManualEvaluationInput(
            brand="DeWalt", model="DCD796", asking_price=45,
            condition="Used", accessories="Battery and charger",
        )
        self.assertEqual(item.brand, "DeWalt")
        self.assertEqual(item.asking_price, 45)
        self.assertIsNone(item.resale_override)
        self.assertEqual(item.purchase_shipping_cost, 0)

    def test_rejects_non_positive_asking_price(self):
        with self.assertRaises(ValidationError):
            ManualEvaluationInput(brand="DeWalt", model="DCD796", asking_price=0)

    def test_accepts_purchase_shipping_cost(self):
        item = ManualEvaluationInput(
            brand="DeWalt", model="DCD796", asking_price=45, purchase_shipping_cost=6.50,
        )
        self.assertEqual(item.purchase_shipping_cost, 6.50)

    def test_rejects_negative_purchase_shipping_cost(self):
        with self.assertRaises(ValidationError):
            ManualEvaluationInput(
                brand="DeWalt", model="DCD796", asking_price=45, purchase_shipping_cost=-1,
            )

    def test_rejects_negative_repair_cost(self):
        with self.assertRaises(ValidationError):
            ManualEvaluationInput(
                brand="DeWalt", model="DCD796", asking_price=45, repair_cost=-1,
            )

    def test_rejects_unknown_fields(self):
        with self.assertRaises(ValidationError):
            ManualEvaluationInput(
                brand="DeWalt", model="DCD796", asking_price=45, admin=True,
            )


class ManualEvaluationDecisionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {"DATABASE_URL": ""})
        self.environment.start()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        database.initialise_database()

        self.valuation = {
            "valuation_available": True,
            "sales_count": 4,
            "recent_sales_count": 3,
            "confidence_score": 75,
            "median_price": 80.0,
            "minimum_price": 72.0,
            "maximum_price": 88.0,
        }
        self.patches = [
            patch.object(manual_evaluator, "_authorise", return_value=None),
            patch.object(manual_evaluator, "saved_rules", return_value=BuyingRules()),
            patch.object(manual_evaluator, "load_workspace", return_value={
                "version": 0, "workspace": {"lab_settings": {}},
            }),
            patch.object(manual_evaluator, "get_market_valuations", side_effect=lambda keys, **kwargs: {
                keys[0]: dict(self.valuation),
            }),
            patch.object(manual_evaluator, "research_listing", side_effect=lambda listing, valuation: {
                "status": "skipped", "valuation": valuation,
            }),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.path.stop()
        self.environment.stop()
        self.directory.cleanup()

    def assess(self, **overrides):
        values = {
            "brand": "DeWalt",
            "model": "DCD796",
            "category": "Power Tools",
            "asking_price": 20,
            "condition": "Used",
        }
        values.update(overrides)
        return manual_evaluator.assess_manual_bargain(ManualEvaluationInput(**values), "test-token")

    def test_sufficient_recent_verified_sales_can_produce_buy(self):
        result = self.assess()
        self.assertEqual(result["decision"], "BUY")
        self.assertEqual(result["valuation_source"], "verified_completed_sales")
        self.assertTrue(result["profit"]["recommended"])

    def test_three_sales_cannot_produce_buy_even_when_calculation_is_profitable(self):
        self.valuation.update(sales_count=3, recent_sales_count=3, confidence_score=60)
        result = self.assess()
        self.assertEqual(result["decision"], "INSUFFICIENT EVIDENCE")
        self.assertTrue(result["profit"]["recommended"])
        self.assertIn("minimum threshold", result["message"])

    def test_stale_or_low_confidence_sales_cannot_produce_buy(self):
        self.valuation.update(sales_count=5, recent_sales_count=2, confidence_score=75)
        result = self.assess()
        self.assertEqual(result["decision"], "INSUFFICIENT EVIDENCE")

    def test_user_override_never_produces_verified_buy(self):
        result = self.assess(resale_override=80)
        self.assertEqual(result["decision"], "INSUFFICIENT EVIDENCE")
        self.assertEqual(result["valuation_source"], "user_override")

    def test_inbound_shipping_is_included_in_manual_profit(self):
        result = self.assess(purchase_shipping_cost=10.50)
        self.assertEqual(result["profit"]["purchase_shipping"], 10.50)
        self.assertEqual(result["profit"]["net_profit"], 33.70)


if __name__ == "__main__":
    unittest.main()
