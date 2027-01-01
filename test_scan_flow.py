"""Offline checks of discovery, budget updates and dashboard output."""
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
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
        self.focus_scanner = patch.object(ebay_scanner, "focused_mode", return_value=False)
        self.focus_main = patch.object(main, "focused_mode", return_value=False)
        self.focus_scanner.start()
        self.focus_main.start()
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
        self.focus_main.stop()
        self.focus_scanner.stop()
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

    def test_search_prioritises_lowest_delivered_price_and_validates_response(self):
        with patch.object(ebay_scanner, "_http_json", return_value={"itemSummaries": []}) as request:
            self.assertEqual(ebay_scanner._search_items("token", "cordless drill", 0, 80), [])

        url = request.call_args.args[0]
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["sort"], ["price"])
        self.assertEqual(params["limit"], ["200"])
        self.assertEqual(params["filter"], ["price:[0..80],priceCurrency:GBP"])

        with patch.object(ebay_scanner, "_http_json", return_value={"itemSummaries": None}):
            with self.assertRaisesRegex(RuntimeError, "invalid itemSummaries"):
                ebay_scanner._search_items("token", "cordless drill", 0, 80)

    def test_delivery_budget_and_dashboard_link(self):
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(12, 5)]) as search:
            self.assertEqual(ebay_scanner.scan_once(), 1)
            search.assert_called_once_with("test", "cordless drill", 0, 80)
        result = main.opportunities_api(limit=25, offset=0)["opportunities"][0]
        self.assertEqual(result["purchase_price"], 17)
        self.assertIsNone(result["resale_estimate"])
        self.assertFalse(result["eligible"])
        self.assertIn(result["listing_url"], main.dashboard().body.decode())

    def test_unknown_delivery_cost_blocks_profit_and_buy_recommendation(self):
        item = self.item(25, 5)
        item.pop("shippingOptions")
        with patch.object(ebay_scanner, "_search_items", return_value=[item]):
            self.assertEqual(ebay_scanner.scan_once(), 1)

        with closing(database.get_connection()) as connection:
            product_id = connection.execute("SELECT product_id FROM listings").fetchone()[0]
            for price in (90, 95, 105, 110):
                connection.execute("""INSERT INTO completed_sales
                    (product_id, marketplace, title, sale_price, condition, sold_at, data_source, verified)
                    VALUES (?, 'eBay UK', 'DeWalt DCD796 cordless drill', ?, 'Used', CURRENT_TIMESTAMP, 'Test fixture', 1)""",
                    (product_id, price))
            connection.commit()

        opportunity = main.opportunities_api(limit=10, offset=0)["opportunities"][0]
        self.assertTrue(opportunity["shipping_unknown"])
        self.assertIsNone(opportunity["shipping_cost"])
        self.assertIsNone(opportunity["net_profit"])
        self.assertFalse(opportunity["eligible"])
        self.assertIn("Delivery cost is unknown", " ".join(opportunity["reasons"]))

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

    def test_accessories_are_excluded_from_shortlist_but_retained(self):
        items = [self.item(25, 5), {
            "itemWebUrl": "https://www.ebay.co.uk/itm/987654321",
            "title": "iPhone 14 Soft OLED Display Touch Screen Replacement",
            "price": {"value": "25"}, "condition": "New",
        }]
        with patch.object(ebay_scanner, "_search_items", return_value=items):
            self.assertEqual(ebay_scanner.scan_once(), 2)
        screening = {}
        rows = main.build_opportunities(screening)
        self.assertEqual(screening, {
            "excluded": 1, "outside_focus": 0, "excluded_condition": 0, "discovered": 2,
        })
        self.assertEqual(len(rows), 1)
        self.assertIn("DeWalt", rows[0]["item"]["title"])
        self.assertIn("1 accessory or component listings excluded", main.dashboard("identified").body.decode())
        with closing(database.get_connection()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM listings").fetchone()[0], 2)

    def test_safe_identified_models_outside_focus_are_shortlisted_for_review(self):
        item = self.item(25, 5)
        item["title"] = "Makita DHP486 18V brushless combi drill"
        with patch.object(ebay_scanner, "focused_mode", return_value=True), \
                patch.object(main, "focused_mode", return_value=True), \
                patch.object(ebay_scanner, "_search_items", return_value=[item]):
            self.assertEqual(ebay_scanner.scan_once(), 1)
            screening = {}
            rows = main.build_opportunities(screening)

        self.assertEqual(screening, {
            "excluded": 0, "outside_focus": 1, "excluded_condition": 0, "discovered": 1,
        })
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["score"]["rating"], "REVIEW")
        self.assertFalse(rows[0]["score"]["eligible"])
        self.assertTrue(any(
            "Outside the focused model list" in reason
            for reason in rows[0]["score"]["reasons"]
        ))

    def test_partial_search_failure_keeps_successful_term_results(self):
        settings = {
            "configured": True, "search_terms": ["first term", "second term"],
            "min_price": 15, "max_price": 80, "scan_interval_seconds": 900,
        }
        with patch.object(ebay_scanner, "scanner_settings", return_value=settings), \
                patch.object(
                    ebay_scanner,
                    "_search_items",
                    side_effect=[RuntimeError("eBay API returned HTTP 400: invalid query"), [self.item(25, 5)]],
                ):
            self.assertEqual(ebay_scanner.scan_once(), 1)

        self.assertEqual(ebay_scanner._STATUS["last_searches_succeeded"], 1)
        self.assertEqual(ebay_scanner._STATUS["last_searches_failed"], 1)
        self.assertEqual(ebay_scanner._STATUS["last_searches_attempted"], 2)
        self.assertEqual(ebay_scanner._STATUS["last_searches_skipped"], 0)
        self.assertEqual(ebay_scanner._STATUS["last_results_received"], 1)
        self.assertIn("first term", ebay_scanner._STATUS["last_partial_error"])
        self.assertEqual(main.opportunities_api(limit=10, offset=0)["total"], 1)

    def test_all_search_failures_are_reported_as_failed_scan(self):
        settings = {
            "configured": True, "search_terms": ["one", "two"],
            "min_price": 15, "max_price": 80, "scan_interval_seconds": 900,
        }
        with patch.object(ebay_scanner, "scanner_settings", return_value=settings), \
                patch.object(ebay_scanner, "_search_items", side_effect=RuntimeError("HTTP 400: invalid query")):
            with self.assertRaisesRegex(RuntimeError, "All 2 attempted eBay searches failed"):
                ebay_scanner.scan_once()

        self.assertEqual(ebay_scanner._STATUS["last_searches_succeeded"], 0)
        self.assertEqual(ebay_scanner._STATUS["last_searches_failed"], 2)
        self.assertEqual(main.opportunities_api(limit=10, offset=0)["total"], 0)

    def test_rate_limit_stops_remaining_terms_without_discarding_work(self):
        settings = {
            "configured": True, "search_terms": ["one", "two", "three"],
            "min_price": 15, "max_price": 80, "scan_interval_seconds": 900,
        }
        with patch.object(ebay_scanner, "scanner_settings", return_value=settings), \
                patch.object(
                    ebay_scanner,
                    "_search_items",
                    side_effect=RuntimeError("eBay API returned HTTP 429: rate limit"),
                ) as search:
            with self.assertRaisesRegex(RuntimeError, "1 attempted.*2 skipped"):
                ebay_scanner.scan_once()

        search.assert_called_once()
        self.assertEqual(ebay_scanner._STATUS["last_searches_failed"], 1)
        self.assertEqual(ebay_scanner._STATUS["last_searches_skipped"], 2)

    def test_evidence_queue_links_to_sold_search_without_creating_sales(self):
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(25, 5)]):
            ebay_scanner.scan_once()
        result = main.evidence_queue_api(limit=25)
        self.assertEqual(result["total"], 1)
        entry = result["models"][0]
        self.assertEqual(entry["verified_sales"], 0)
        query = parse_qs(urlsplit(entry["sold_search_url"]).query)
        self.assertEqual(query["LH_Sold"], ["1"])
        self.assertIn("DCD796", query["_nkw"][0])
        self.assertIn("Search sold listings", main.evidence_page().body.decode())
        with closing(database.get_connection()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM completed_sales").fetchone()[0], 0)

    def test_stale_listing_is_excluded_and_can_reappear(self):
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(25, 5)]):
            ebay_scanner.scan_once()
        with closing(database.get_connection()) as connection:
            connection.execute("UPDATE listings SET last_seen_at=?", (
                (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat(),))
            connection.commit()
        self.assertEqual(main.opportunities_api(limit=10, offset=0)["total"], 0)
        with patch.object(ebay_scanner, "_search_items", return_value=[]):
            ebay_scanner.scan_once()
        self.assertEqual(main.listing_freshness_status()["unconfirmed_or_stale"], 1)
        with patch.object(ebay_scanner, "_search_items", return_value=[self.item(25, 5)]):
            self.assertEqual(ebay_scanner.scan_once(), 0)
        self.assertEqual(main.listing_freshness_status()["recent"], 1)
        self.assertEqual(main.opportunities_api(limit=10, offset=0)["total"], 1)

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
        self.assertIn("Top 10 bargains", main.dashboard().body.decode())
        self.assertIn("DeWalt DCD796", main.bargains_page().body.decode())


if __name__ == "__main__":
    unittest.main()
