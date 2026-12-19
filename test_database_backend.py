import unittest

from database import _PostgresConnection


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
