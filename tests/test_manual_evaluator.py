import unittest
from pydantic import ValidationError

from manual_evaluator import ManualEvaluationInput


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


if __name__ == "__main__":
    unittest.main()
