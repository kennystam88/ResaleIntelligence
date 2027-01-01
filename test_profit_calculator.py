import unittest
from profit_calculator import calculate_profit, calculate_max_purchase_price


class ProfitCalculatorTests(unittest.TestCase):
    def test_dewalt_example(self):
        result = calculate_profit(35, 65)
        self.assertEqual(result["net_profit"], 16.23)
        self.assertTrue(result["recommended"])

    def test_repair_cost_is_included_in_roi_capital(self):
        result = calculate_profit(40, 80, repair_cost=10)
        self.assertEqual(result["net_profit"], 14.20)
        self.assertAlmostEqual(result["roi"], 28.4)

    def test_maximum_purchase_price_rounds_down_to_preserve_profit_threshold(self):
        maximum = calculate_max_purchase_price(75, 10, 20)
        self.assertEqual(maximum, 49.87)
        self.assertTrue(calculate_profit(maximum, 75, minimum_profit=10, minimum_roi=20)["recommended"])
        self.assertFalse(calculate_profit(maximum + 0.01, 75, minimum_profit=10, minimum_roi=20)["recommended"])
        # Default targets: 5% ROI and 1 pound profit.
        self.assertEqual(calculate_max_purchase_price(75), 57.02)

    def test_maximum_purchase_price_accounts_for_repairs_once(self):
        maximum = calculate_max_purchase_price(100, 10, 20, repair_cost=10)
        self.assertEqual(maximum, 57.91)
        result = calculate_profit(maximum, 100, repair_cost=10, minimum_profit=10, minimum_roi=20)
        self.assertGreaterEqual(result["net_profit"], 10)
        self.assertGreaterEqual(result["roi"], 20)
        self.assertTrue(result["recommended"])

    def test_maximum_purchase_price_rounds_down_at_threshold(self):
        maximum = calculate_max_purchase_price(100, target_profit=10.01)
        result = calculate_profit(maximum, 100, minimum_profit=10.01)
        self.assertTrue(result["recommended"])
        next_penny = calculate_profit(maximum + 0.01, 100, minimum_profit=10.01)
        self.assertFalse(next_penny["recommended"])

    def test_low_profit_rejected(self):
        result = calculate_profit(75, 90)
        self.assertEqual(result["net_profit"], -2.15)
        self.assertFalse(result["recommended"])

    def test_return_allowance_reduces_profit(self):
        base = calculate_profit(30, 70)
        with_allowance = calculate_profit(30, 70, return_allowance=5)
        self.assertEqual(round(base["net_profit"] - with_allowance["net_profit"], 2), 5)

    def test_negative_cost_rejected(self):
        with self.assertRaises(ValueError):
            calculate_profit(30, 70, repair_cost=-1)

    def test_purchase_shipping_is_deducted_from_profit_and_roi_capital(self):
        result = calculate_profit(40, 100, repair_cost=10, purchase_shipping_cost=5)
        self.assertEqual(result["net_profit"], 26.5)
        self.assertEqual(result["roi"], 48.18)
        self.assertEqual(result["purchase_shipping"], 5)

    def test_maximum_purchase_price_includes_purchase_shipping(self):
        maximum = calculate_max_purchase_price(100, repair_cost=10, purchase_shipping_cost=5)
        result = calculate_profit(maximum, 100, repair_cost=10, purchase_shipping_cost=5)
        self.assertTrue(result["recommended"])
        next_penny = calculate_profit(maximum + 0.01, 100, repair_cost=10, purchase_shipping_cost=5)
        self.assertFalse(next_penny["recommended"])

    def test_non_finite_values_rejected(self):
        with self.assertRaises(ValueError):
            calculate_profit(float("nan"), 70)


if __name__ == "__main__":
    unittest.main(verbosity=2)
