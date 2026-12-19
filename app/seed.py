"""Create the demo database. Every company, product and order here is invented.

Run with: uv run python -m app.seed
"""

import sqlite3
from pathlib import Path

from app.config import Settings

SCHEMA = """
CREATE TABLE products (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE inventory (
    sku TEXT NOT NULL REFERENCES products(sku),
    warehouse TEXT NOT NULL,
    on_hand INTEGER NOT NULL,
    reserved INTEGER NOT NULL,
    reorder_point INTEGER NOT NULL,
    PRIMARY KEY (sku, warehouse)
);
CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    customer TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('processing', 'shipped', 'delivered', 'delayed', 'cancelled')),
    ordered_on TEXT NOT NULL,
    promised_on TEXT NOT NULL,
    delay_reason TEXT
);
CREATE TABLE order_lines (
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    sku TEXT NOT NULL REFERENCES products(sku),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, sku)
);
"""

PRODUCTS = [
    ("CHR-100", "Cypress Patio Chair"),
    ("TBL-200", "Cypress Dining Table"),
    ("UMB-300", "Tidewater Umbrella"),
    ("LAN-400", "Harbor Solar Lantern"),
    ("CUS-500", "Seagrass Seat Cushion"),
    ("PLN-600", "Coral Stone Planter"),
]

# sku, warehouse, on_hand, reserved, reorder_point
INVENTORY = [
    ("CHR-100", "EAST", 12, 12, 20),
    ("CHR-100", "WEST", 64, 10, 20),
    ("TBL-200", "EAST", 9, 2, 5),
    ("TBL-200", "WEST", 3, 1, 5),
    ("UMB-300", "EAST", 0, 0, 10),
    ("UMB-300", "WEST", 4, 4, 10),
    ("LAN-400", "EAST", 150, 25, 40),
    ("LAN-400", "WEST", 80, 0, 40),
    ("CUS-500", "EAST", 45, 30, 25),
    ("CUS-500", "WEST", 90, 12, 25),
    ("PLN-600", "EAST", 22, 4, 8),
    ("PLN-600", "WEST", 17, 0, 8),
]

ORDERS = [
    ("SO-1001", "Blue Heron Inn", "delivered", "2026-11-02", "2026-11-10", None),
    ("SO-1002", "Marlin Bay Cafe", "shipped", "2026-11-28", "2026-12-08", None),
    ("SO-1003", "Palmetto Gardens", "delayed", "2026-11-20", "2026-12-02", "Waiting for stock"),
    ("SO-1004", "Blue Heron Inn", "delayed", "2026-11-24", "2026-12-04", "Carrier delay"),
    ("SO-1005", "Driftwood Suites", "processing", "2026-12-05", "2026-12-18", None),
    ("SO-1006", "Marlin Bay Cafe", "cancelled", "2026-11-15", "2026-11-25", None),
    ("SO-1007", "Driftwood Suites", "delayed", "2026-11-26", "2026-12-07", "Waiting for stock"),
    ("SO-1008", "Sandbar Grill", "processing", "2026-12-09", "2026-12-21", None),
]

ORDER_LINES = [
    ("SO-1001", "LAN-400", 20),
    ("SO-1002", "CHR-100", 10),
    ("SO-1002", "CUS-500", 10),
    ("SO-1003", "UMB-300", 6),
    ("SO-1004", "PLN-600", 4),
    ("SO-1005", "TBL-200", 2),
    ("SO-1005", "CHR-100", 12),
    ("SO-1006", "TBL-200", 1),
    ("SO-1007", "UMB-300", 8),
    ("SO-1007", "LAN-400", 25),
    ("SO-1008", "CUS-500", 30),
]


def create_database(path: Path) -> None:
    """Build the database from scratch, replacing any previous demo file."""
    path.unlink(missing_ok=True)
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.executescript(SCHEMA)
            connection.executemany("INSERT INTO products VALUES (?, ?)", PRODUCTS)
            connection.executemany("INSERT INTO inventory VALUES (?, ?, ?, ?, ?)", INVENTORY)
            connection.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)", ORDERS)
            connection.executemany("INSERT INTO order_lines VALUES (?, ?, ?)", ORDER_LINES)
    finally:
        connection.close()


if __name__ == "__main__":
    database_path = Settings().database_path
    create_database(database_path)
    print(f"Created {database_path} with invented demo data.")
