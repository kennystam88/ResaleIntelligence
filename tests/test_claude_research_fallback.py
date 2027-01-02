import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
from claude_research import research_listing


class ResearchFallbackTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        patcher = patch.object(database, "DATABASE_PATH", Path(directory.name) / "t.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.listing = {
            "id": 12,
            "product_id": 34,
            "title": "Bosch GSB 18V-55 drill",
            "brand": "Bosch",
            "model": "GSB 18V-55",
            "condition": "Used",
            "purchase_price": 45.0,
            "verified_sales": [],
        }
        self.weak_valuation = {
            "valuation_available": False,
            "sales_count": 1,
            "recent_sales_count": 1,
            "confidence_score": 15,
        }
        self.strong_valuation = {
            "valuation_available": True,
            "sales_count": 5,
            "recent_sales_count": 4,
            "confidence_score": 90,
            "median_price": 72.0,
        }

    @patch.dict(os.environ, {"CLAUDE_API_KEY": "test-key", "SOLDCOMPS_API_KEY": "test-sold-key"})
    @patch("claude_research._try_sold_comps_sync")
    @patch("claude_research._refresh_verified_evidence")
    @patch("claude_research._request_research")
    def test_sold_comps_sync_runs_before_claude_when_evidence_stays_weak(
        self, request_research, refresh, sync
    ):
        sync.return_value = {"status": "completed", "sales_imported": 0}
        refresh.side_effect = [self.weak_valuation, self.weak_valuation]
        request_research.return_value = {
            "model": "claude-sonnet-4-5",
            "content": [{"type": "text", "text": "No reliable sold evidence found."}],
        }

        result = research_listing(self.listing, self.weak_valuation)

        sync.assert_called_once_with(self.listing)
        self.assertEqual(refresh.call_count, 2)
        request_research.assert_called_once()
        self.assertEqual(result["status"], "ai_research_not_verified")
        self.assertEqual(result["sold_comps"]["sales_imported"], 0)
        self.assertTrue(result["claude_invoked"])
        self.assertFalse(result["buy_score_changed"])
        self.assertEqual(result["verified_sales_added"], 0)

    @patch.dict(os.environ, {"CLAUDE_API_KEY": "test-key", "SOLDCOMPS_API_KEY": "test-sold-key"})
    @patch("claude_research._try_sold_comps_sync")
    @patch("claude_research._refresh_verified_evidence")
    @patch("claude_research._request_research")
    def test_claude_is_skipped_when_sold_comps_produces_sufficient_verified_evidence(
        self, request_research, refresh, sync
    ):
        sync.return_value = {"status": "completed", "sales_imported": 4}
        refresh.side_effect = [self.weak_valuation, self.strong_valuation]

        result = research_listing(self.listing, self.weak_valuation)

        sync.assert_called_once()
        self.assertEqual(refresh.call_count, 2)
        request_research.assert_not_called()
        self.assertEqual(result["status"], "verified_sales_sufficient")
        self.assertFalse(result["claude_invoked"])
        self.assertEqual(result["valuation"]["sales_count"], 5)

    @patch.dict(os.environ, {"CLAUDE_API_KEY": "", "SOLDCOMPS_API_KEY": ""}, clear=False)
    @patch("claude_research._try_sold_comps_sync")
    @patch("claude_research._refresh_verified_evidence")
    @patch("claude_research._request_research")
    def test_missing_keys_returns_clear_insufficient_evidence_state(
        self, request_research, refresh, sync
    ):
        sync.return_value = {"status": "not_configured"}
        refresh.return_value = self.weak_valuation

        result = research_listing(self.listing, self.weak_valuation)

        request_research.assert_not_called()
        self.assertEqual(result["status"], "insufficient_verified_evidence")
        self.assertEqual(result["claude_status"], "not_configured")
        self.assertFalse(result["buy_score_changed"])

    @patch.dict(os.environ, {"CLAUDE_API_KEY": "test-key", "SOLDCOMPS_API_KEY": ""}, clear=False)
    @patch("claude_research._try_sold_comps_sync")
    @patch("claude_research._refresh_verified_evidence")
    @patch("claude_research._request_research")
    def test_existing_verified_sales_can_skip_both_external_research_steps(
        self, request_research, refresh, sync
    ):
        refresh.return_value = self.strong_valuation

        result = research_listing(self.listing, self.weak_valuation)

        sync.assert_not_called()
        request_research.assert_not_called()
        self.assertEqual(result["sold_comps"]["status"], "not_needed")
        self.assertEqual(result["status"], "verified_sales_sufficient")
        self.assertFalse(result["claude_invoked"])


if __name__ == "__main__":
    unittest.main()
