import unittest
from datetime import datetime, timezone
from pathlib import Path

from market_valuation import _calculate_valuation
from product_identifier import identify_product


class DiscoveryFeatureTests(unittest.TestCase):
    def test_parts_and_compatibility_titles_are_excluded(self):
        for title in (
            "Canon 46mm UV Lens Protection Filter",
            "Makita DHP486 Stator",
            "Makita DGA504 Angle Grinder Guard",
            "Makita DHP486 Side Grip",
            "Makita DHP486 Plastic Housing Set",
            "For Makita DHP486 replacement motor",
            "Canon EOS R5 Instruction Manual",
            "Service. New Nintendo 3DS XL USB-C charge socket installation",
        ):
            with self.subTest(title=title):
                self.assertFalse(identify_product(title)["is_resale_item"])

    def test_complete_tool_and_camera_remain_candidates(self):
        for title in ("Makita DHP486 cordless combi drill", "Canon EOS R5 mirrorless camera"):
            with self.subTest(title=title):
                self.assertTrue(identify_product(title)["is_resale_item"])

    def test_console_accessories_are_not_consoles(self):
        for title in (
            "Nintendo 3DS Official Genuine Stereo Headphones Earbuds",
            "Multi Pouch Pocket Monster for New Nintendo 2DS XL",
        ):
            with self.subTest(title=title):
                self.assertFalse(identify_product(title)["is_resale_item"])

    def test_lego_accessories_are_not_complete_sets(self):
        for title in ("Display stand angled for LEGO 75312 Boba Fett Starship",
                      "LEGO 75312 instructions only", "LEGO 75312 minifigure only"):
            with self.subTest(title=title):
                self.assertFalse(identify_product(title)["is_resale_item"])
        self.assertTrue(identify_product("LEGO Star Wars 75312 Boba Fett Starship complete set")["is_resale_item"])

    def test_two_sales_show_indication_without_verified_valuation(self):
        product = {"brand": "Makita", "model": "DHP486", "category": "Power Tools"}
        sales = [{"title": "Makita DHP486 drill", "sale_price": price, "condition": "Used",
                  "sold_at": datetime.now(timezone.utc).isoformat()} for price in (80, 100)]
        result = _calculate_valuation(1, product, sales, "Used")
        self.assertFalse(result["valuation_available"])
        self.assertEqual(result["provisional_price"], 90)
        self.assertEqual(result["sales_count"], 2)

    def test_no_matching_sales_do_not_create_an_estimate(self):
        product = {"brand": "Makita", "model": "DHP486", "category": "Power Tools"}
        sales = [{"title": "Makita DHP486 stator", "sale_price": 20, "condition": "Used",
                  "sold_at": datetime.now(timezone.utc).isoformat()}]
        result = _calculate_valuation(1, product, sales, "Used")
        self.assertFalse(result["valuation_available"])
        self.assertNotIn("provisional_price", result)

    def test_discovery_assets_are_present(self):
        root = Path(__file__).parent
        self.assertIn("/discover.js", (root / "discover.html").read_text(encoding="utf-8"))
        self.assertIn("provisional_price", (root / "discover.js").read_text(encoding="utf-8"))
