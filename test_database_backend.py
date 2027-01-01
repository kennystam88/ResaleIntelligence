import os
import sqlite3
import unittest
from unittest.mock import patch

from database import _PostgresConnection, _initialise_sqlite, get_connection


class FakeCursor:
    def __init__(self, row=None):
        self.row = row
    def fetchone(self):
        row, self.row = self.row, None
        return row
    def fetchall(self):
        return []


class FakeRawConnection:
    def __init__(self):
        self.statement = None
        self.parameters = None
    def execute(self, statement, parameters=()):
        self.statement = statement
        self.parameters = parameters
        return FakeCursor({"id": 42} if statement.lstrip().upper().startswith("INSERT") else None)


class PostgresCompatibilityTests(unittest.TestCase):
    def test_insert_gets_returning_id_and_parameter_translation(self):
        raw = FakeRawConnection()
        connection = _PostgresConnection(raw)
        cursor = connection.execute(
            "INSERT INTO products (brand, model) VALUES (?, ?)",
            ("Makita", "DHP482")
        )
        self.assertIn("RETURNING id", raw.statement)
        self.assertIn("%s", raw.statement)
        self.assertEqual(raw.parameters, ("Makita", "DHP482"))
        self.assertEqual(cursor.lastrowid, 42)

    def test_existing_returning_clause_is_not_duplicated(self):
        statement, is_insert = _PostgresConnection._prepare(
            "INSERT INTO products (brand) VALUES (?) RETURNING id"
        )
        self.assertEqual(statement.count("RETURNING"), 1)
        self.assertTrue(is_insert)

    def test_select_is_not_changed_except_placeholders(self):
        statement, is_insert = _PostgresConnection._prepare(
            "SELECT id FROM products WHERE brand=?"
        )
        self.assertEqual(statement, "SELECT id FROM products WHERE brand=%s")
        self.assertFalse(is_insert)


class ProductionDatabaseSafetyTests(unittest.TestCase):
    def test_render_refuses_to_fall_back_to_ephemeral_sqlite(self):
        with patch.dict(os.environ, {"RENDER": "true", "RENDER_SERVICE_ID": "srv-test", "DATABASE_URL": ""}):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL is required on Render"):
                get_connection()


class SqliteSchemaMigrationTests(unittest.TestCase):
    def test_existing_listing_schema_adds_nullable_shipping_cost(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("""CREATE TABLE listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER,
            marketplace TEXT NOT NULL, title TEXT NOT NULL, listing_url TEXT,
            purchase_price REAL NOT NULL, condition TEXT,
            listing_status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        connection.execute(
            "INSERT INTO listings (marketplace, title, purchase_price) VALUES ('eBay UK', 'Test item', 20)"
        )

        _initialise_sqlite(connection)

        row = connection.execute("SELECT shipping_cost FROM listings WHERE id=1").fetchone()
        self.assertIsNone(row["shipping_cost"])
        connection.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
