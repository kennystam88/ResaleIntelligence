import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
from database import get_connection, initialise_database
from fastapi import HTTPException
from sold_comps import sync_product_sales, _select_candidate_products


class SoldCompsImportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_path = database.DATABASE_PATH
        database.DATABASE_PATH = Path(self.temp_dir.name) / "test.db"
        self.original_admin = os.environ.get("RESALE_ADMIN_TOKEN")
        self.original_key = os.environ.get("SOLDCOMPS_API_KEY")
        os.environ["RESALE_ADMIN_TOKEN"] = "test-admin-token"
        os.environ["SOLDCOMPS_API_KEY"] = "test-provider-key"
        initialise_database()
        self.connection = get_connection()
        self.product_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("DeWalt", "DCD796", "Power Tools"),
        ).lastrowid
        self.connection.commit()

    def tearDown(self):
        self.connection.close()
        database.DATABASE_PATH = self.original_path
        for name, value in (
            ("RESALE_ADMIN_TOKEN", self.original_admin),
            ("SOLDCOMPS_API_KEY", self.original_key),
        ):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temp_dir.cleanup()

    def payload(self):
        return {
            "site": "EBAY_GB",
            "count": 2,
            "items": [
                {
                    "item_id": "111", "title": "DeWalt DCD796 drill body",
                    "sold_price": {"value": 45.0, "currency": "GBP"},
                    "shipping": {"value": 4.5, "currency": "GBP"},
                    "sold_at": "2026-12-10", "condition": "Used",
                    "url": "https://www.ebay.co.uk/itm/111", "flags": [],
                    "best_offer_accepted": False, "best_offer_price_known": True,
                },
                {
                    "item_id": "222", "title": "DeWalt DCD796 spares",
                    "sold_price": {"value": 10.0, "currency": "GBP"},
                    "shipping": {"value": 0, "currency": "GBP"},
                    "sold_at": "2026-12-11", "condition": "Parts Only",
                    "url": "https://www.ebay.co.uk/itm/222", "flags": ["for_parts"],
                },
            ],
            "stats": {"median": 45.0, "currency": "GBP"},
            "credits": {"charged": 21, "remaining": 1979},
        }

    @patch("sold_comps._request_sales")
    def test_imports_only_clean_gbp_sold_comps(self, request):
        request.return_value = self.payload()
        result = sync_product_sales(self.product_id, 10, "test-admin-token")
        self.assertEqual(result["sales_imported"], 1)
        self.assertEqual(result["sales_skipped"], 1)
        row = self.connection.execute(
            "SELECT sale_price, postage_price, condition, data_source, verified FROM completed_sales"
        ).fetchone()
        self.assertEqual(row["sale_price"], 45.0)
        self.assertEqual(row["postage_price"], 4.5)
        self.assertEqual(row["data_source"], "soldcomps_api")
        self.assertEqual(row["verified"], 1)
        self.assertEqual(row["condition"], "Used")

    @patch("sold_comps._request_sales")
    def test_non_standalone_sale_is_not_imported(self, request):
        apple_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("Apple", "iPhone 14", "Phones and Tablets"),
        ).lastrowid
        self.connection.commit()
        payload = self.payload()
        payload["count"] = 1
        payload["items"] = [{
            "item_id": "333", "title": "Apple iPhone 14 Empty Box",
            "sold_price": {"value": 35.0, "currency": "GBP"},
            "shipping": {"value": 0, "currency": "GBP"},
            "sold_at": "2026-12-10", "condition": "Used",
            "url": "https://www.ebay.co.uk/itm/333", "flags": [],
            "best_offer_accepted": False, "best_offer_price_known": True,
        }]
        request.return_value = payload
        result = sync_product_sales(apple_id, 5, "test-admin-token")
        self.assertEqual(result["sales_imported"], 0)
        self.assertEqual(result["sales_skipped_by_reason"]["non_standalone_sale"], 1)

    @patch("sold_comps._request_sales")
    def test_playstation_accessories_are_rejected_even_when_model_matches(self, request):
        ps_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("Sony", "PlayStation 5", "Games Consoles"),
        ).lastrowid
        self.connection.commit()
        payload = self.payload()
        payload["items"] = [
            {"item_id":"ps-controller","title":"Sony DualSense Wireless Controller for PlayStation 5",
             "sold_price":{"value":49.99,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/ps-controller",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
            {"item_id":"ps-game","title":"Funko Fusion Sony PlayStation 5",
             "sold_price":{"value":19.99,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/ps-game",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
            {"item_id":"ps-console","title":"Sony PlayStation 5 PS5 Console 1TB",
             "sold_price":{"value":399.99,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/ps-console",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
            {"item_id":"ps-chip","title":"Sony PlayStation 5 PS5 Console CXD90062GG SSD disk Controller IC Chip",
             "sold_price":{"value":12.99,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/ps-chip",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
        ]
        request.return_value = payload
        result = sync_product_sales(ps_id, 5, "test-admin-token")
        self.assertEqual(result["sales_imported"], 1)
        self.assertEqual(result["sales_skipped_by_reason"]["not_primary_product"], 3)

    @patch("sold_comps._request_sales")
    def test_dyson_accessories_are_rejected_but_complete_vacuum_is_imported(self, request):
        dyson_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("Dyson", "Dyson V7", "Home Appliances"),
        ).lastrowid
        self.connection.commit()
        payload = self.payload()
        payload["items"] = [
            {"item_id":"dyson-head","title":"Brush Head for Dyson V7 V8 V10 Motorhead Tool",
             "sold_price":{"value":25.0,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/dyson-head",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
            {"item_id":"dyson-filter","title":"Filter Kit For Dyson V7 V8 Animal",
             "sold_price":{"value":12.0,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/dyson-filter",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
            {"item_id":"dyson-vac","title":"Dyson V7 Animal Cordless Vacuum Cleaner",
             "sold_price":{"value":89.0,"currency":"GBP"},"shipping":{"value":0,"currency":"GBP"},
             "sold_at":"2026-12-10","condition":"Used","url":"https://www.ebay.co.uk/itm/dyson-vac",
             "flags":[],"best_offer_accepted":False,"best_offer_price_known":True},
        ]
        request.return_value = payload
        result = sync_product_sales(dyson_id, 5, "test-admin-token")
        self.assertEqual(result["sales_imported"], 1)
        self.assertEqual(result["sales_skipped_by_reason"]["not_primary_product"], 2)

    @patch("sold_comps._request_sales")
    def test_duplicate_sale_is_not_inserted_twice(self, request):
        request.return_value = self.payload()
        sync_product_sales(self.product_id, 10, "test-admin-token")
        result = sync_product_sales(self.product_id, 10, "test-admin-token")
        self.assertEqual(result["sales_imported"], 0)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM completed_sales").fetchone()[0], 1)

    def test_screen_display_replacement_is_not_standalone(self):
        from product_identifier import is_standalone_resale_item
        self.assertFalse(is_standalone_resale_item("iPhone 14 Plus Soft OLED Display Touch Screen Replacement"))
        self.assertTrue(is_standalone_resale_item("Apple iPhone 14 Plus 128GB unlocked, screen in excellent condition"))

    def test_candidate_selector_excludes_accessory_only_listings(self):
        accessory_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("Apple", "iPhone 14 Plus", "Phones and Tablets"),
        ).lastrowid
        console_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("Sony", "PlayStation 5", "Games Consoles"),
        ).lastrowid
        vacuum_id = self.connection.execute(
            "INSERT INTO products (brand,model,category) VALUES (?,?,?)",
            ("Dyson", "Dyson V7", "Home Appliances"),
        ).lastrowid
        for product_id, title in (
            (accessory_id, "iPhone 14 Plus Soft OLED Display Touch Screen Replacement"),
            (console_id, "Funko Fusion Sony PlayStation 5 PS5 Game"),
            (vacuum_id, "Dyson V7 Animal Cordless Vacuum Cleaner"),
        ):
            self.connection.execute(
                """INSERT INTO listings
                (product_id,marketplace,title,purchase_price,listing_status,is_demo)
                VALUES (?,?,?,?,?,?)""",
                (product_id, "eBay UK", title, 30, "active", 0),
            )
        self.connection.commit()
        candidates = _select_candidate_products(self.connection, 3)
        candidate_ids = [item["id"] for item in candidates]
        self.assertIn(vacuum_id, candidate_ids)
        self.assertNotIn(accessory_id, candidate_ids)
        self.assertNotIn(console_id, candidate_ids)

    def test_invalid_admin_token_rejected(self):
        with self.assertRaises(HTTPException) as error:
            sync_product_sales(self.product_id, 10, "wrong")
        self.assertEqual(error.exception.status_code, 401)

    def test_missing_provider_key_rejected(self):
        os.environ.pop("SOLDCOMPS_API_KEY", None)
        with self.assertRaises(HTTPException) as error:
            sync_product_sales(self.product_id, 10, "test-admin-token")
        self.assertEqual(error.exception.status_code, 503)

    def test_product_without_specific_model_rejected(self):
        product_id = self.connection.execute(
            "INSERT INTO products (brand,model) VALUES (?,?)", ("Unknown", None)
        ).lastrowid
        self.connection.commit()
        with self.assertRaises(HTTPException) as error:
            sync_product_sales(product_id, 10, "test-admin-token")
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
