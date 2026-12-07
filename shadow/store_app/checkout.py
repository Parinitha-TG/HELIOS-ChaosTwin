
from store_app.db import get_db_connection


def process_checkout(customer_name, product_id, quantity):
    """Process customer checkout and update product stock."""

    connection = get_db_connection()

    try:
        # Start a transaction to keep stock and order updates consistent
        connection.execute("BEGIN IMMEDIATE")

        # Find the requested product
        product = connection.execute(
            "SELECT * FROM products WHERE id = ?",
            (product_id,)
        ).fetchone()

        if product is None:
            raise ValueError("Product not found")

        # Check available stock
        if product["stock"] < quantity:
            raise ValueError("Insufficient stock")

        # Calculate total amount
        total_amount = product["price"] * quantity

        # Create the order
        cursor = connection.execute(
            """
            INSERT INTO orders
            (customer_name, product_id, quantity, total_amount)
            VALUES (?, ?, ?, ?)
            """,
            (customer_name, product_id, quantity, total_amount)
        )

        order_id = cursor.lastrowid

        # Reduce product stock
        connection.execute(
            """
            UPDATE products
            SET stock = stock - ?
            WHERE id = ?
            """,
            (quantity, product_id)
        )

        connection.commit()

        return {
            "message": "Order placed successfully",
            "order_id": order_id,
            "customer_name": customer_name,
            "product_id": product_id,
            "product_name": product["name"],
            "quantity": quantity,
            "total_amount": total_amount,
            "remaining_stock": product["stock"] - quantity
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
