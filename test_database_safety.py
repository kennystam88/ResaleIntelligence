import os, unittest
from unittest.mock import patch

import main
from database import _PostgresConnection


class DatabaseSafetyTests(unittest.TestCase):
    def test_cache_insert_does_not_ask_for_a_missing_id_column(self):
        statement, wants_id = _PostgresConnection._prepare(
            "INSERT INTO ai_research_cache (cache_key, created_at, payload) VALUES (?, ?, ?)")
        self.assertNotIn("RETURNING", statement)
        self.assertFalse(wants_id)
        self.assertIn("RETURNING id", _PostgresConnection._prepare("INSERT INTO products (brand) VALUES (?)")[0])

    def test_backend_is_reported_without_secrets(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://user:secret@ep-x.neon.tech/db"}):
            self.assertEqual(main.database_backend(), {"database_type": "postgresql", "database_host": "neon"})
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            self.assertEqual(main.database_backend()["database_type"], "sqlite")
