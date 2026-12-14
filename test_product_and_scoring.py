import unittest
from product_identifier import identify_product, assess_condition
from opportunity_scoring import score_opportunity

class ProductAndScoringTests(unittest.TestCase):
    def test_identifies_power_tool(self):
        result = identify_product("DeWalt DCD796 cordless drill")
        self.assertEqual(result["category"], "Power Tools")
        self.assertEqual(result["brand"], "DeWalt")
        self.assertEqual(result["model"], "DCD796")

    def test_flags_untested_listing(self):
        result = assess_condition("Untested - sold as seen")
        self.assertEqual(result["risk_level"], "High")

    def test_no_verified_valuation_cannot_be_eligible(self):
        profit = {"net_profit": 20, "roi": 30, "purchase_price": 30, "recommended": True}
        score = score_opportunity(profit, {"valuation_available": False}, {"confidence": .8}, {"risk_level": "Low"})
        self.assertFalse(score["eligible"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
