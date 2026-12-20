"""Offline checks of discovery, budget updates and dashboard output."""
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import database
import ebay_scanner
import main


class ScanFlowTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {"DATABASE_URL": ""})
        self.environment.start()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        database.initialise_database()
        self.settings = patch.object(ebay_scanner, "scanner_settings", return_value={
            "configured": True, "search_terms": ["cordless drill"],
            "min_price": 15, "max_price": 80, "scan_interval_seconds": 900,
        })
        self.settings.start()
        self.token = patch.object(ebay_scanner, "_get_access_token", return_value="test")
        self.token.start()

    def tearDown(self):
        self.token.stop()
        self.settings.stop()
        self.path.stop()
        self.environment.stop()
        self.directory.cleanup()

    @staticmethod
    def item(price, shipping):
        return {"itemWebUrl": "https://www.ebay.co.uk/itm/123456789",
                "title": "DeWalt DCD796 cordless drill", "condition": "Used",
                "price": {"value": str(price)},
                "shippingOptions": [{"shippingCost": {"value": str(shipping)}}]}

    def test_delivery_budget_and_dashboard_link(self):
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(12, 5)]) as search:
            self.assertEqual(ebay_scanner.scan_once(), 1)
            search.assert_called_once_with("test", "cordless drill", 0, 80)
        result = main.opportunities_api(limit=25, offset=0)["opportunities"][0]
        self.assertEqual(result["purchase_price"], 17)
        self.assertIsNone(result["resale_estimate"])
        self.assertFalse(result["eligible"])
        self.assertIn(result["listing_url"], main.dashboard().body.decode())

    def test_existing_listing_leaves_and_reenters_budget(self):
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(75, 3)]):
            self.assertEqual(ebay_scanner.scan_once(), 1)
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(75, 8)]):
            self.assertEqual(ebay_scanner.scan_once(), 0)
        self.assertEqual(main.opportunities_api(limit=25, offset=0)["total"], 0)
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(70, 4)]):
            self.assertEqual(ebay_scanner.scan_once(), 0)
        result = main.opportunities_api(limit=25, offset=0)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["opportunities"][0]["purchase_price"], 74)

    def test_verified_sales_produce_profit_and_alert(self):
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(25, 5)]):
            ebay_scanner.scan_once()
        with closing(database.get_connection()) as connection:
            product_id = connection.execute("SELECT product_id FROM listings").fetchone()[0]
            for price in (90, 95, 105, 110):
                connection.execute("""INSERT INTO completed_sales
                    (product_id, marketplace, title, sale_price, condition, sold_at, data_source, verified)
                    VALUES (?, 'eBay UK', 'DeWalt DCD796 cordless drill', ?, 'Used', CURRENT_TIMESTAMP, 'Test fixture', 1)""",
                    (product_id, price))
            connection.commit()
        opportunity = main.opportunities_api(limit=25, offset=0)["opportunities"][0]
        self.assertEqual(opportunity["resale_estimate"], 100)
        self.assertEqual(opportunity["net_profit"], 51.5)
        self.assertTrue(opportunity["eligible"])
        alerts = main.alerts_api()
        self.assertEqual(alerts["total"], 1)
        self.assertEqual(alerts["alerts"][0]["listing_id"], opportunity["listing_id"])
        self.assertIn("1 strong, eligible live listings", main.dashboard().body.decode())


if __name__ == "__main__":
    unittest.main()
