import sqlite3
from pathlib import Path

db = sqlite3.connect(":memory:")
db.execute("PRAGMA foreign_keys = ON")
db.executescript(Path("src/schema.sql").read_text(encoding="utf-8"))

db.execute("INSERT INTO customers VALUES (1, 'Asha', 'Hyderabad', '2026-01-10')")
db.execute("INSERT INTO customers VALUES (2, 'Ravi', 'Pune', '2026-02-05')")
db.execute("INSERT INTO products VALUES (1, 'Keyboard', 'Electronics', 1500)")
db.execute("INSERT INTO products VALUES (2, 'Notebook', 'Stationery', 80)")
db.execute("INSERT INTO orders VALUES (1, 1, '2026-03-01', 'completed')")
db.execute("INSERT INTO order_items VALUES (1, 1, 1, 1500)")
db.execute("INSERT INTO order_items VALUES (1, 2, 5, 80)")

query = """
SELECT customers.name, products.name, order_items.quantity
FROM orders
JOIN customers   ON customers.customer_id = orders.customer_id
JOIN order_items ON order_items.order_id = orders.order_id
JOIN products    ON products.product_id = order_items.product_id
"""
for row in db.execute(query):
    print(row)

try:
    db.execute("INSERT INTO orders VALUES (2, 99, '2026-03-02', 'completed')")
except sqlite3.IntegrityError as error:
    print("Blocked:", error)