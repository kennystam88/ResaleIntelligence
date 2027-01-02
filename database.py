"""Database layer with local SQLite and hosted PostgreSQL (Neon) support.

Set DATABASE_URL to a Neon PostgreSQL connection string in hosted environments.
Without DATABASE_URL, local development and unit tests use SQLite.
"""
import os
import re
import sqlite3
from pathlib import Path


DATABASE_PATH = Path(
    os.getenv("DATABASE_PATH", str(Path(__file__).parent / "resale_intelligence.db"))
).expanduser()


class _PostgresCursor:
    def __init__(self, cursor, lastrowid=None):
        self._cursor = cursor
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def rowcount(self):
        return self._cursor.rowcount


class _PostgresConnection:
    """Small DB-API compatibility layer for the existing parameterised SQL."""

    def __init__(self, connection):
        self._connection = connection

    @staticmethod
    def _prepare(sql):
        statement = sql.strip().rstrip(";")
        is_insert = bool(re.match(r"^INSERT\s+INTO\s", statement, re.I))
        # ai_research_cache is keyed by cache_key and has no id column to return.
        if re.match(r"^INSERT\s+INTO\s+ai_research_cache\b", statement, re.I):
            is_insert = False
        if is_insert and not re.search(r"\bRETURNING\b", statement, re.I):
            statement += " RETURNING id"
        return statement.replace("?", "%s"), is_insert

    def execute(self, sql, parameters=()):
        statement, is_insert = self._prepare(sql)
        cursor = self._connection.execute(statement, parameters or ())
        lastrowid = None
        if is_insert:
            row = cursor.fetchone()
            if row:
                lastrowid = row["id"]
        return _PostgresCursor(cursor, lastrowid)

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()


def get_connection():
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "DATABASE_URL is configured but psycopg is not installed. "
                "Install dependencies from requirements.txt."
            ) from exc

        connection = psycopg.connect(
            database_url,
            row_factory=dict_row,
            connect_timeout=15,
            prepare_threshold=None,
        )
        return _PostgresConnection(connection)

    if os.getenv("RENDER", "").strip().lower() in {"1", "true", "yes", "on"} or os.getenv("RENDER_SERVICE_ID"):
        raise RuntimeError("DATABASE_URL is required on Render; refusing to start with ephemeral SQLite storage.")

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _ensure_sqlite_column(cursor, table_name, column_name, definition):
    existing = {
        row["name"]
        for row in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in existing:
        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
        )


def _initialise_sqlite(connection):
    cursor = connection.cursor()
    cursor.execute("""CREATE TABLE IF NOT EXISTS workspace_state (
        id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS listing_price_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id INTEGER NOT NULL,
        price REAL NOT NULL, observed_at TEXT NOT NULL,
        FOREIGN KEY (listing_id) REFERENCES listings(id))""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS sold_collection_runs (
        id TEXT PRIMARY KEY, product_id BIGINT NOT NULL, status TEXT NOT NULL,
        imported INTEGER DEFAULT 0, started_at TEXT NOT NULL, reason TEXT
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS email_alert_runs (
        id TEXT PRIMARY KEY, status TEXT NOT NULL, started_at TEXT NOT NULL
    )""")
    cursor.execute("CREATE TABLE IF NOT EXISTS ai_research_cache (cache_key TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    cursor.execute("""CREATE TABLE IF NOT EXISTS email_alert_items (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT, brand TEXT, model TEXT,
        category TEXT, description TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS listings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER,
        marketplace TEXT NOT NULL, title TEXT NOT NULL, listing_url TEXT,
        purchase_price REAL NOT NULL, shipping_cost REAL, condition TEXT,
        listing_status TEXT DEFAULT 'active', is_demo INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (product_id) REFERENCES products(id)
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS price_benchmarks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL,
        median_sold_price REAL, average_sold_price REAL,
        comparable_sales_count INTEGER DEFAULT 0, data_source TEXT,
        collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (product_id) REFERENCES products(id)
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS completed_sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL,
        marketplace TEXT NOT NULL, external_sale_id TEXT, title TEXT NOT NULL,
        sale_price REAL NOT NULL, postage_price REAL DEFAULT 0, condition TEXT,
        sold_at TIMESTAMP, listing_url TEXT, data_source TEXT NOT NULL,
        verified INTEGER DEFAULT 0, collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (product_id) REFERENCES products(id),
        UNIQUE (marketplace, external_sale_id)
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS profit_calculations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id INTEGER NOT NULL,
        estimated_resale_price REAL, marketplace_fees REAL DEFAULT 0,
        postage_cost REAL DEFAULT 0, packaging_cost REAL DEFAULT 0,
        repair_cost REAL DEFAULT 0, return_allowance REAL DEFAULT 0,
        selling_fee_rate REAL DEFAULT 0.135, net_profit REAL,
        maximum_purchase_price REAL, calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (listing_id) REFERENCES listings(id)
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS analysis_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id INTEGER NOT NULL,
        confidence_score REAL, risk_level TEXT, risk_notes TEXT,
        recommendation TEXT, analysed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (listing_id) REFERENCES listings(id)
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS ebay_notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT, notification_id TEXT NOT NULL UNIQUE,
        topic TEXT, received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        processing_status TEXT DEFAULT 'received'
    )""")

    _ensure_sqlite_column(cursor, "sold_collection_runs", "reason", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "is_demo", "INTEGER DEFAULT 0")
    _ensure_sqlite_column(cursor, "listings", "shipping_cost", "REAL")
    _ensure_sqlite_column(cursor, "listings", "last_seen_at", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "ends_at", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "buying_options", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "location_label", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "seller_label", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "listing_created_at", "TEXT")
    _ensure_sqlite_column(cursor, "listings", "manual_details", "TEXT")
    _ensure_sqlite_column(cursor, "profit_calculations", "return_allowance", "REAL DEFAULT 0")
    _ensure_sqlite_column(cursor, "profit_calculations", "selling_fee_rate", "REAL DEFAULT 0.135")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_listings_listing_url ON listings(listing_url)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_completed_sales_product_verified_date ON completed_sales(product_id, verified, sold_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_completed_sales_evidence_url ON completed_sales(listing_url)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_listings_status_created ON listings(listing_status, created_at)")


def _initialise_postgres(connection):
    statements = [
        """CREATE TABLE IF NOT EXISTS workspace_state (
            id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS email_alert_runs (
            id TEXT PRIMARY KEY, status TEXT NOT NULL, started_at TEXT NOT NULL
        )""",
        "CREATE TABLE IF NOT EXISTS ai_research_cache (cache_key TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)",
        """CREATE TABLE IF NOT EXISTS email_alert_items (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS sold_collection_runs (
            id TEXT PRIMARY KEY, product_id BIGINT NOT NULL, status TEXT NOT NULL,
            imported INTEGER DEFAULT 0, started_at TEXT NOT NULL, reason TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS products (
            id BIGSERIAL PRIMARY KEY, brand TEXT, model TEXT, category TEXT,
            description TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS listings (
            id BIGSERIAL PRIMARY KEY, product_id BIGINT REFERENCES products(id),
            marketplace TEXT NOT NULL, title TEXT NOT NULL, listing_url TEXT,
            purchase_price DOUBLE PRECISION NOT NULL, shipping_cost DOUBLE PRECISION,
            condition TEXT,
            listing_status TEXT DEFAULT 'active', is_demo INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS listing_price_history (
            id BIGSERIAL PRIMARY KEY, listing_id BIGINT NOT NULL REFERENCES listings(id),
            price DOUBLE PRECISION NOT NULL, observed_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS price_benchmarks (
            id BIGSERIAL PRIMARY KEY, product_id BIGINT NOT NULL REFERENCES products(id),
            median_sold_price DOUBLE PRECISION, average_sold_price DOUBLE PRECISION,
            comparable_sales_count INTEGER DEFAULT 0, data_source TEXT,
            collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS completed_sales (
            id BIGSERIAL PRIMARY KEY, product_id BIGINT NOT NULL REFERENCES products(id),
            marketplace TEXT NOT NULL, external_sale_id TEXT, title TEXT NOT NULL,
            sale_price DOUBLE PRECISION NOT NULL, postage_price DOUBLE PRECISION DEFAULT 0,
            condition TEXT, sold_at TIMESTAMP, listing_url TEXT, data_source TEXT NOT NULL,
            verified INTEGER DEFAULT 0, collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (marketplace, external_sale_id)
        )""",
        """CREATE TABLE IF NOT EXISTS profit_calculations (
            id BIGSERIAL PRIMARY KEY, listing_id BIGINT NOT NULL REFERENCES listings(id),
            estimated_resale_price DOUBLE PRECISION, marketplace_fees DOUBLE PRECISION DEFAULT 0,
            postage_cost DOUBLE PRECISION DEFAULT 0, packaging_cost DOUBLE PRECISION DEFAULT 0,
            repair_cost DOUBLE PRECISION DEFAULT 0, return_allowance DOUBLE PRECISION DEFAULT 0,
            selling_fee_rate DOUBLE PRECISION DEFAULT 0.135, net_profit DOUBLE PRECISION,
            maximum_purchase_price DOUBLE PRECISION, calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS analysis_results (
            id BIGSERIAL PRIMARY KEY, listing_id BIGINT NOT NULL REFERENCES listings(id),
            confidence_score DOUBLE PRECISION, risk_level TEXT, risk_notes TEXT,
            recommendation TEXT, analysed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS ebay_notifications (
            id BIGSERIAL PRIMARY KEY, notification_id TEXT NOT NULL UNIQUE,
            topic TEXT, received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            processing_status TEXT DEFAULT 'received'
        )""",
        "CREATE INDEX IF NOT EXISTS idx_listings_listing_url ON listings(listing_url)",
        "CREATE INDEX IF NOT EXISTS idx_completed_sales_product_verified_date ON completed_sales(product_id, verified, sold_at)",
        "CREATE INDEX IF NOT EXISTS idx_completed_sales_evidence_url ON completed_sales(listing_url)",
        "CREATE INDEX IF NOT EXISTS idx_listings_status_created ON listings(listing_status, created_at)",
    ]
    for statement in statements:
        connection.execute(statement)

    # Avoid issuing ALTER TABLE on every boot. Even ADD COLUMN IF NOT EXISTS
    # takes a strong table lock when the column already exists and can block
    # deployment startup behind long-running readers.
    existing_columns = {
        (row["table_name"], row["column_name"])
        for row in connection.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name IN ('listings', 'profit_calculations', 'sold_collection_runs')
            """
        ).fetchall()
    }
    required_columns = (
        ("sold_collection_runs", "reason", "TEXT"),
        ("listings", "is_demo", "INTEGER DEFAULT 0"),
        ("listings", "shipping_cost", "DOUBLE PRECISION"),
        ("listings", "last_seen_at", "TEXT"),
        ("listings", "ends_at", "TEXT"),
        ("listings", "buying_options", "TEXT"),
        ("listings", "location_label", "TEXT"),
        ("listings", "seller_label", "TEXT"),
        ("listings", "listing_created_at", "TEXT"),
        ("listings", "manual_details", "TEXT"),
        ("profit_calculations", "return_allowance", "DOUBLE PRECISION DEFAULT 0"),
        ("profit_calculations", "selling_fee_rate", "DOUBLE PRECISION DEFAULT 0.135"),
    )
    for table_name, column_name, definition in required_columns:
        if (table_name, column_name) not in existing_columns:
            connection.execute(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
            )


def initialise_database():
    connection = get_connection()
    try:
        if os.getenv("DATABASE_URL", "").strip():
            _initialise_postgres(connection)
        else:
            _initialise_sqlite(connection)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    initialise_database()
    print("Resale Intelligence database initialised successfully.")
