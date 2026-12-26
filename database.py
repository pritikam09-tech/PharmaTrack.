from pathlib import Path
import sqlite3

# Database file location
DB_PATH = Path(__file__).resolve().parent / "pharmatrack.db"


# Connect to database
def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# Create database tables
def create_tables():

    connection = get_connection()

    try:
        connection.executescript("""

        CREATE TABLE IF NOT EXISTS suppliers (
            supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_name TEXT NOT NULL,
            contact_person TEXT,
            phone TEXT,
            email TEXT
        );

        CREATE TABLE IF NOT EXISTS medicines (
            medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_name TEXT NOT NULL,
            category TEXT NOT NULL,
            dosage TEXT,
            unit TEXT NOT NULL,
            reorder_level INTEGER NOT NULL DEFAULT 10,
            unit_price REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS batches (
            batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER NOT NULL,
            supplier_id INTEGER NOT NULL,
            batch_number TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 0,
            expiry_date TEXT NOT NULL,
            received_date TEXT NOT NULL,

            FOREIGN KEY (medicine_id)
                REFERENCES medicines(medicine_id),

            FOREIGN KEY (supplier_id)
                REFERENCES suppliers(supplier_id),

            UNIQUE (medicine_id, batch_number)
        );

        CREATE TABLE IF NOT EXISTS stock_transactions (
            transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER NOT NULL,
            transaction_type TEXT NOT NULL
                CHECK(transaction_type IN ('IN', 'OUT')),
            quantity INTEGER NOT NULL,
            transaction_date TEXT NOT NULL,
            notes TEXT,

            FOREIGN KEY (batch_id)
                REFERENCES batches(batch_id)
        );

        """)

        connection.commit()

        print("PharmaTrack database created successfully!")

        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()

        print("\nDatabase tables:")

        for table in tables:
            print("-", table[0])

    finally:
        connection.close()


# Run database setup
if __name__ == "__main__":
    create_tables()
    