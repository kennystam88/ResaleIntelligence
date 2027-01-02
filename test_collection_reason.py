import os, tempfile, unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import claude_research
import database
import sold_collection


class CollectionReasonTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for patcher in (patch.object(database, "DATABASE_PATH", Path(directory.name) / "t.db"),
                        patch.dict(os.environ, {"DATABASE_URL": "", "SOLD_COLLECTION_ENABLED": "true",
                                                "SOLDCOMPS_API_KEY": "fixture"})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_failure_reason_is_recorded_without_provider_body(self):
        with closing(database.get_connection()) as connection:
            connection.execute("CREATE TABLE sold_collection_runs (id TEXT PRIMARY KEY, product_id BIGINT NOT NULL,"
                               " status TEXT NOT NULL, imported INTEGER DEFAULT 0, started_at TEXT NOT NULL)")
            connection.commit()
        database.initialise_database()  # upgrades the old table
        error = HTTPException(502, "Sold-comps provider returned HTTP 402: private body")
        with patch("sold_collection._sync_product_sales", side_effect=error):
            sold_collection.collect_once(lambda: [{"product_id": 1, "query": "x"}],
                                         datetime(2026, 12, 20, tzinfo=timezone.utc))
        self.assertEqual(sold_collection.collection_status()["last_run"]["reason"],
                         "Sold-comps provider returned HTTP 402")

    def test_excluded_sales_are_not_sent_to_ai(self):
        database.initialise_database()
        with closing(database.get_connection()) as connection:
            connection.execute("INSERT INTO products (id, brand, model) VALUES (1, 'DeWalt', 'DCD796')")
            for sale_id in (1, 2):
                connection.execute("INSERT INTO completed_sales (id, product_id, marketplace, title, sale_price,"
                                   " condition, sold_at, verified, data_source) VALUES (?, 1, 'eBay', ?, 50, 'Used',"
                                   " '2026-12-01', 1, 'test')", (sale_id, f"sale {sale_id}"))
            connection.commit()
        listing = {"product_id": 1, "title": "DeWalt DCD796", "condition": "Used"}
        with patch("workspace_data.load_workspace", return_value={"workspace": {"excluded_evidence": [1]}}):
            claude_research._refresh_verified_evidence(listing, {})
        self.assertEqual([row["title"] for row in listing["verified_sales"]], ["sale 2"])
