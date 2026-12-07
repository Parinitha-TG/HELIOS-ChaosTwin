
import sqlite3
from pathlib import Path

# Database file location
DATABASE_PATH = Path(__file__).parent / "store.db"


def get_db_connection():
    """Create and return a database connection."""
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    """Create database tables and insert sample products."""

    connection = get_db_connection()
    cursor = connection.cursor()

    # Create Products table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL CHECK(price >= 0),
            stock INTEGER NOT NULL CHECK(stock >= 0)
        )
    """)

    # Create Orders table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            total_amount REAL NOT NULL CHECK(total_amount >= 0),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    """)

    # Insert sample products only if they do not exist
    sample_products = [
        ("Laptop", "HP Laptop", 55000.00, 10),
        ("Mobile Phone", "Samsung Smartphone", 20000.00, 15),
        ("Headphones", "Wireless Headphones", 1500.00, 25),
        ("Keyboard", "Mechanical Keyboard", 2500.00, 20),
        ("Mouse", "Wireless Mouse", 800.00, 30)
    ]

    cursor.executemany("""
        INSERT INTO products (name, description, price, stock)
        SELECT ?, ?, ?, ?
        WHERE NOT EXISTS (
            SELECT 1 FROM products WHERE name = ?
        )
    """, [
        (*product, product[0])
        for product in sample_products
    ])

    connection.commit()
    connection.close()

    print("Database initialized successfully!")


def get_all_products():
    """Return all available products."""

    connection = get_db_connection()

    products = connection.execute(
        "SELECT * FROM products ORDER BY id"
    ).fetchall()

    connection.close()

    return [dict(product) for product in products]


def get_product_by_id(product_id):
    """Find a product using its ID."""

    connection = get_db_connection()

    product = connection.execute(
        "SELECT * FROM products WHERE id = ?",
        (product_id,)
    ).fetchone()

    connection.close()

    return dict(product) if product else None
