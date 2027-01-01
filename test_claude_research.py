import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import MagicMock, patch

import database
import main
from fastapi import HTTPException


class ClaudeResearchTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = patch.object(database, "DATABASE_PATH", Path(self.directory.name) / "test.db")
        self.path.start()
        self.env = patch.dict(os.environ, {"DATABASE_URL": "", "RESALE_ADMIN_TOKEN": "test-token"})
        self.env.start()
        database.initialise_database()
        with closing(database.get_connection()) as connection:
            self.product_id = connection.execute(
                "INSERT INTO products (brand, model, category) VALUES (?, ?, ?)",
                ("Apple", "iPhone 14", "Phones and Tablets"),
            ).lastrowid
            self.listing_id = connection.execute(
                """INSERT INTO listings
                   (product_id, marketplace, title, listing_url, purchase_price, condition,
                    listing_status, is_demo)
                   VALUES (?, 'eBay UK', ?, ?, 40, 'Used', 'active', 0)""",
                (self.product_id, "Apple iPhone 14 128GB unlocked", "https://www.ebay.co.uk/itm/123"),
            ).lastrowid
            connection.commit()

    def tearDown(self):
        self.env.stop()
        self.path.stop()
        self.directory.cleanup()

    @patch.object(main, "research_listing", return_value={
        "status": "ai_research_not_verified", "verified_sales_added": 0, "buy_score_changed": False,
    })
    def test_inadequate_evidence_calls_claude_without_importing_sales(self, research):
        result = main.ai_research_listing(self.listing_id, "test-token")
        self.assertEqual(result["status"], "ai_research_not_verified")
        research.assert_called_once()
        listing, valuation = research.call_args.args
        self.assertEqual(listing["title"], "Apple iPhone 14 128GB unlocked")
        self.assertEqual(valuation["sales_count"], 0)
        with closing(database.get_connection()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM completed_sales").fetchone()[0], 0)

    @patch.object(main, "research_listing")
    @patch.object(main, "get_market_valuations", return_value={
        (1, "Used", 128): {
            "sales_count": 4, "recent_sales_count": 3, "confidence_score": 80,
        }
    })
    def test_sufficient_recent_evidence_does_not_call_claude(self, valuation, research):
        with self.assertRaises(HTTPException) as error:
            main.ai_research_listing(self.listing_id, "test-token")
        self.assertEqual(error.exception.status_code, 409)
        research.assert_not_called()

    @patch.dict(os.environ, {"CLAUDE_API_KEY": "test-api-key"})
    @patch("claude_research._request_research")
    def test_result_exposes_cited_sources_as_unverified_research(self, request):
        from claude_research import research_listing

        request.return_value = {
            "model": "claude-sonnet-4-5",
            "content": [
                {"type": "text", "text": "Insufficient confirmed sales.",
                 "citations": [{"title": "Completed item", "url": "https://example.com/sold"}]},
                {"type": "web_search_tool_result", "content": [
                    {"title": "Search result", "url": "https://example.com/search"},
                ]},
            ],
        }
        result = research_listing({"title": "Example", "purchase_price": 20}, {})
        self.assertEqual(result["status"], "ai_research_not_verified")
        self.assertEqual(result["verified_sales_added"], 0)
        self.assertFalse(result["buy_score_changed"])
        self.assertEqual(len(result["sources"]), 2)

    @patch.dict(os.environ, {"SOLDCOMPS_API_KEY": "test-soldcomps-key"})
    @patch("sold_comps._sync_product_sales", return_value={"sales_imported": 2, "credits": {"charged": 22}})
    def test_manual_evaluation_limits_soldcomps_to_one_attempt_per_product_per_24h(self, sync):
        from claude_research import _try_sold_comps_sync

        listing = {"product_id": self.product_id, "brand": "Apple", "model": "iPhone 14",
                   "title": "Apple iPhone 14 128GB unlocked"}
        first = _try_sold_comps_sync(listing)
        second = _try_sold_comps_sync(listing)

        self.assertEqual(first["status"], "completed")
        self.assertEqual(second["status"], "cooldown")
        sync.assert_called_once()
        with closing(database.get_connection()) as connection:
            row = connection.execute(
                "SELECT status, imported FROM sold_collection_runs WHERE id=?",
                (f"manual-{self.product_id}",),
            ).fetchone()
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["imported"], 2)

    @patch.dict(os.environ, {"SOLDCOMPS_API_KEY": "test-soldcomps-key"})
    @patch("sold_comps._sync_product_sales", side_effect=TimeoutError("provider timeout"))
    def test_failed_soldcomps_attempt_is_also_cooled_down(self, sync):
        from claude_research import _try_sold_comps_sync

        listing = {"product_id": self.product_id, "brand": "Apple", "model": "iPhone 14",
                   "title": "Apple iPhone 14 128GB unlocked"}
        first = _try_sold_comps_sync(listing)
        second = _try_sold_comps_sync(listing)

        self.assertEqual(first["status"], "failed")
        self.assertEqual(second["status"], "cooldown")
        sync.assert_called_once()

    def test_endpoint_requires_admin_token(self):
        with patch.dict(os.environ, {"RESALE_ADMIN_TOKEN": ""}):
            with self.assertRaises(HTTPException) as error:
                main.ai_research_listing(self.listing_id, None)
        self.assertEqual(error.exception.status_code, 503)

    @patch.dict(os.environ, {"CLAUDE_API_KEY": "test-api-key"})
    @patch("claude_research.urlopen")
    def test_request_uses_bounded_web_search_and_untrusted_listing_context(self, urlopen):
        from claude_research import _request_research

        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"content":[]}'
        urlopen.return_value = response
        _request_research({
            "title": "Product title",
            "purchase_price": 25,
            "verified_sales": [],
        }, {"sales_count": 1, "recent_sales_count": 0, "confidence_score": 30})
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(payload["tools"][0]["max_uses"], 3)
        self.assertIn("untrusted data", payload["system"])
        self.assertIn("1 sales", payload["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
