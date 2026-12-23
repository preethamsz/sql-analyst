import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path("store.db")
START = date(2025, 1, 1)
END = date(2026, 11, 30)
PRICE_RISE = date(2026, 1, 1)

CITIES = ["Hyderabad", "Bengaluru", "Mumbai", "Delhi", "Chennai", "Pune"]
FIRST = ["Asha", "Ravi", "Meera", "Arjun", "Divya", "Kiran", "Neha", "Vikram", "Sana", "Rahul"]
LAST = ["Reddy", "Sharma", "Iyer", "Khan", "Patel", "Nair", "Das", "Gupta"]
PRODUCTS = {
    "Electronics": [("Keyboard", 1500), ("Mouse", 700), ("Headphones", 2500), ("Webcam", 3200)],
    "Stationery": [("Notebook", 80), ("Pen Set", 150), ("Desk Planner", 300), ("Marker Pack", 220)],
    "Kitchen": [("Water Bottle", 450), ("Lunch Box", 600), ("Coffee Mug", 250), ("Knife Set", 1200)],
    "Fitness": [("Yoga Mat", 900), ("Dumbbells", 1800), ("Skipping Rope", 200), ("Gym Bag", 1100)],
    "Books": [("Python Basics", 550), ("SQL Guide", 480), ("Data Stories", 650), ("Mystery Novel", 350)],
}

def random_date(rng, start, end):
    return start + timedelta(days=rng.randint(0, (end - start).days))

def build(path=DB_PATH, seed=42):
    rng = random.Random(seed)
    Path(path).unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(Path("src/schema.sql").read_text(encoding="utf-8"))

    signups = {}
    for customer_id in range(1, 501):
        signups[customer_id] = random_date(rng, START, date(2026, 10, 31))
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        db.execute("INSERT INTO customers VALUES (?, ?, ?, ?)",
                   (customer_id, name, rng.choice(CITIES), signups[customer_id].isoformat()))

    old_prices = {}
    for category, items in PRODUCTS.items():
        for name, old_price in items:
            product_id = len(old_prices) + 1
            old_prices[product_id] = old_price
            db.execute("INSERT INTO products VALUES (?, ?, ?, ?)",
                       (product_id, name, category, round(old_price * 1.1, 2)))

    buyers = [customer_id for customer_id in signups if rng.random() < 0.9]
    for order_id in range(1, 3001):
        customer_id = rng.choice(buyers)
        order_date = random_date(rng, signups[customer_id], END)
        status = rng.choices(["completed", "cancelled", "returned"], [85, 10, 5])[0]
        db.execute("INSERT INTO orders VALUES (?, ?, ?, ?)",
                   (order_id, customer_id, order_date.isoformat(), status))
        for product_id in rng.sample(list(old_prices), rng.randint(1, 4)):
            price = old_prices[product_id]
            if order_date >= PRICE_RISE:
                price = round(price * 1.1, 2)
            db.execute("INSERT INTO order_items VALUES (?, ?, ?, ?)",
                       (order_id, product_id, rng.randint(1, 5), price))
    db.commit()
    return db

if __name__ == "__main__":
    db = build()
    for table in ["customers", "products", "orders", "order_items"]:
        count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(table, count)
    print("statuses", db.execute("SELECT status, COUNT(*) FROM orders GROUP BY status").fetchall())
    db.close()