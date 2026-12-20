import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import database
from database import get_connection, initialise_database
from fastapi import HTTPException
from sales_data import CompletedSaleInput, add_completed_sale, import_completed_sales_csv


class CompletedSaleImportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_path = database.DATABASE_PATH
        database.DATABASE_PATH = Path(self.temp_dir.name) / "test.db"
        self.original_token = os.environ.get("RESALE_ADMIN_TOKEN")
        os.environ["RESALE_ADMIN_TOKEN"] = "test-only-token-123456789"
        initialise_database()

    def tearDown(self):
        database.DATABASE_PATH = self.original_path
        if self.original_token is None:
            os.environ.pop("RESALE_ADMIN_TOKEN", None)
        else:
            os.environ["RESALE_ADMIN_TOKEN"] = self.original_token
        self.temp_dir.cleanup()

    def valid_sale(self, **changes):
        values = {
            "brand": "DeWalt",
            "model": "DCD796",
            "category": "Power Tools",
            "marketplace": "eBay UK",
            "title": "DeWalt DCD796 used working",
            "sale_price": 52.0,
            "postage_price": 4.5,
            "condition": "Used - Working",
            "sold_at": "2026-12-15T12:00:00Z",
            "evidence_url": "https://example.com/completed-sale/123",
            "external_sale_id": "123"
        }
        values.update(changes)
        return CompletedSaleInput(**values)

    def test_import_records_verified_sale_and_creates_product(self):
        result = add_completed_sale(self.valid_sale(), "test-only-token-123456789")
        self.assertTrue(result["verified"])
        with closing(get_connection()) as connection:
            row = connection.execute(
                "SELECT verified, sale_price, data_source FROM completed_sales"
            ).fetchone()
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 1)
        self.assertEqual(row["verified"], 1)
        self.assertEqual(row["sale_price"], 52.0)
        self.assertEqual(row["data_source"], "manual_verified")

    def test_invalid_token_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            add_completed_sale(self.valid_sale(), "wrong-token")
        self.assertEqual(error.exception.status_code, 401)

    def test_duplicate_evidence_is_rejected(self):
        add_completed_sale(self.valid_sale(), "test-only-token-123456789")
        with self.assertRaises(HTTPException) as error:
            add_completed_sale(self.valid_sale(external_sale_id="different-id"),
                                "test-only-token-123456789")
        self.assertEqual(error.exception.status_code, 409)

    def test_non_https_evidence_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            add_completed_sale(self.valid_sale(evidence_url="http://example.com/sold"),
                                "test-only-token-123456789")
        self.assertEqual(error.exception.status_code, 422)

    def test_bulk_csv_import_records_valid_rows(self):
        csv_text = (
            "brand,model,marketplace,title,sale_price,condition,sold_at,evidence_url\n"
            "Makita,DHP482,eBay UK,Makita DHP482 drill,45,Used - Working,"
            "2026-12-15T12:00:00Z,https://example.com/sold/456\n"
        )
        result = import_completed_sales_csv(csv_text, "test-only-token-123456789")
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["rejected"], 0)

    def test_future_sale_date_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            add_completed_sale(self.valid_sale(sold_at="2099-01-01T00:00:00Z"),
                                "test-only-token-123456789")
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
