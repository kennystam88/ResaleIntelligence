import os
import sqlite3
from pathlib import Path


# Local development keeps the database beside this module. On Render, set
# DATABASE_PATH=/var/data/resale_intelligence.db and attach a persistent disk
# mounted at /var/data.
DATABASE_PATH = Path(
    os.getenv("DATABASE_PATH", str(Path(__file__).parent / "resale_intelligence.db"))
).expanduser()



def get_connection():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _ensure_column(cursor, table_name, column_name, definition):
    """Add a column to an existing table when it is missing."""
    existing_columns = {
        row["name"]
        for row in cursor.execute(
            f"PRAGMA table_info({table_name})"
        ).fetchall()
    }

    if column_name not in existing_columns:
        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
        )


def initialise_database():
    connection = get_connection()

    try:
        cursor = connection.cursor()

        # PRODUCTS
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT,
                model TEXT,
                category TEXT,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # MARKETPLACE LISTINGS
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER,
                marketplace TEXT NOT NULL,
                title TEXT NOT NULL,
                listing_url TEXT,
                purchase_price REAL NOT NULL,
                condition TEXT,
                listing_status TEXT DEFAULT 'active',
                is_demo INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id)
            )
        """)

        # PRICE BENCHMARKS
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS price_benchmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                median_sold_price REAL,
                average_sold_price REAL,
                comparable_sales_count INTEGER DEFAULT 0,
                data_source TEXT,
                collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id)
            )
        """)

        # VERIFIED COMPLETED SALES
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS completed_sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                marketplace TEXT NOT NULL,
                external_sale_id TEXT,
                title TEXT NOT NULL,
                sale_price REAL NOT NULL,
                postage_price REAL DEFAULT 0,
                condition TEXT,
                sold_at TIMESTAMP,
                listing_url TEXT,
                data_source TEXT NOT NULL,
                verified INTEGER DEFAULT 0,
                collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id),
                UNIQUE (marketplace, external_sale_id)
            )
        """)

        # PROFIT CALCULATIONS
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS profit_calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                listing_id INTEGER NOT NULL,
                estimated_resale_price REAL,
                marketplace_fees REAL DEFAULT 0,
                postage_cost REAL DEFAULT 0,
                packaging_cost REAL DEFAULT 0,
                repair_cost REAL DEFAULT 0,
                return_allowance REAL DEFAULT 0,
                selling_fee_rate REAL DEFAULT 0.135,
                net_profit REAL,
                maximum_purchase_price REAL,
                calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (listing_id) REFERENCES listings(id)
            )
        """)

        # OPPORTUNITY ANALYSIS
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS analysis_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                listing_id INTEGER NOT NULL,
                confidence_score REAL,
                risk_level TEXT,
                risk_notes TEXT,
                recommendation TEXT,
                analysed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (listing_id) REFERENCES listings(id)
            )
        """)

        # EBAY ACCOUNT DELETION NOTIFICATIONS
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ebay_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_id TEXT NOT NULL UNIQUE,
                topic TEXT,
                received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                processing_status TEXT DEFAULT 'received'
            )
        """)

        # MIGRATIONS FOR DATABASES CREATED BY EARLIER VERSIONS
        _ensure_column(cursor, "listings", "is_demo", "INTEGER DEFAULT 0")
        _ensure_column(
            cursor, "profit_calculations", "return_allowance", "REAL DEFAULT 0"
        )
        _ensure_column(
            cursor, "profit_calculations", "selling_fee_rate", "REAL DEFAULT 0.135"
        )

        # Keep repeated scanner lookups and valuation queries efficient as data grows.
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_listings_listing_url ON listings(listing_url)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_completed_sales_product_verified_date "
            "ON completed_sales(product_id, verified, sold_at)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_completed_sales_evidence_url "
            "ON completed_sales(listing_url)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_listings_status_created "
            "ON listings(listing_status, created_at)"
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    initialise_database()
    print("Resale Intelligence database initialised successfully.")
