import unittest
from product_identifier import identify_product
from product_matching import title_matches_product
from evidence_queue import build_identification_queue


class IdentificationResearchTests(unittest.TestCase):
    def test_iphone_letter_models_and_implicit_brand(self):
        result = identify_product("iPhone XR 64GB unlocked")
        self.assertEqual((result["brand"], result["model"]), ("Apple", "iPhone XR"))
        self.assertTrue(title_matches_product("iPhone XR 64GB unlocked", "Apple", "iPhone XR"))
        self.assertFalse(title_matches_product("iPhone XS 64GB", "Apple", "iPhone XR"))

    def test_generic_memory_still_needs_exact_model(self):
        self.assertIsNone(identify_product("16GB DDR4 RAM")["model"])

    def test_unmatched_queue_groups_and_explains(self):
        row = {"item": {"is_demo": False, "product_id": None, "title": "16GB DDR4 RAM",
                        "listing_url": "https://www.ebay.co.uk/itm/123", "purchase_price": 20},
               "identity": {"brand": None, "model": None}}
        queue = build_identification_queue([row, row])
        self.assertEqual(queue[0]["count"], 2)
        self.assertIn("exact model", queue[0]["missing"])
