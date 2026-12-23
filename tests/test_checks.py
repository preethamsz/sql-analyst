import pytest

from benchmark import load_questions
from checks import check_words

WITH_SQL = [q for q in load_questions() if "sql" in q]


@pytest.mark.parametrize("q", WITH_SQL, ids=[q["id"] for q in WITH_SQL])
def test_no_false_alarms_on_right_queries(db_path, q):
    assert check_words(q["sql"], db_path) == []


@pytest.mark.parametrize("sql, message", [
    # What the AI really wrote in the exam.
    ("SELECT SUM(amount) FROM payments WHERE status = 'success' AND method = 'cash on delivery'",
     "payments.method is never 'cash on delivery'. Its values are 'UPI', 'Card', 'COD', 'Net Banking', 'Gift Card'."),
    ("SELECT COUNT(*) FROM returns WHERE reason LIKE '%broken%'", "returns.reason is never like '%broken%'. Its"),
    ("SELECT COUNT(*) FROM products p WHERE p.category = 'sports'", "products.category is never 'sports'. Its values"),
    ("SELECT COUNT(*) FROM customers c JOIN orders o USING (customer_id) WHERE c.city = 'Bangalore'",
     "customers.city is never 'bangalore'. Its values are 'Hyderabad', 'Bengaluru'"),
    ("SELECT COUNT(*) FROM customers WHERE city = 'Hyderabad'", "Use LOWER(TRIM(city)) = 'hyderabad'"),
    # Other ways to make the same mistakes.
    ("SELECT COUNT(*) FROM orders WHERE status <> 'canceled'", "orders.status is never 'canceled'"),
    ("SELECT COUNT(*) FROM payments WHERE method IN ('UPI', 'Credit Card')", "payments.method is never 'credit card'"),
    ("SELECT COUNT(*) FROM customers WHERE UPPER(city) = 'HYDERABAD'", "Use LOWER(TRIM(city)) = 'hyderabad'"),
    ("SELECT COUNT(*) FROM customers WHERE city LIKE 'hyderabad'", "Use LOWER(TRIM(city)) LIKE 'hyderabad'"),
    ("SELECT COUNT(*) FROM orders WHERE strftime('%Y', ordered_at) = 2026", "written as '2026'"),
    ("SELECT city, COUNT(*) FROM customers GROUP BY city", "24 different values, but only 6"),
    ("SELECT LOWER(TRIM(city)) AS city, COUNT(*) FROM customers GROUP BY city", "24 different values, but only 6"),
    ("SELECT city AS town, COUNT(*) FROM customers GROUP BY town", "24 different values, but only 6"),
    ("SELECT city, COUNT(*) FROM customers GROUP BY 1", "24 different values, but only 6"),
    ("SELECT COUNT(DISTINCT city) FROM customers", "24 different values, but only 6"),
    ("SELECT DISTINCT city FROM customers", "24 different values, but only 6"),
    # The column can be hidden inside an inner query, or belong to an outer one.
    ("WITH a AS (SELECT city AS town FROM customers), b AS (SELECT * FROM a) "
     "SELECT COUNT(*) FROM b WHERE town = 'Goa'", "customers.city is never 'goa'"),
    ("SELECT COUNT(*) FROM orders o WHERE EXISTS "
     "(SELECT 1 FROM payments p WHERE p.order_id = o.order_id AND o.status = 'done')", "orders.status is never 'done'"),
])
def test_mistakes_are_explained(db_path, sql, message):
    problem, = check_words(sql, db_path)
    assert message in problem


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM customers WHERE LOWER(TRIM(city)) = 'hyderabad'",
    "SELECT COUNT(*) FROM shipments WHERE delivered_on IS NULL OR delivered_on = ''",
    "SELECT LOWER(TRIM(city)) AS town, COUNT(*) FROM customers GROUP BY town",
    "SELECT customer_id, city, COUNT(*) FROM customers JOIN orders USING (customer_id) GROUP BY customer_id, city",
    "SELECT customer_id FROM orders GROUP BY customer_id HAVING COUNT(order_id) = 99",
    "WITH a AS (SELECT *, RANK() OVER (ORDER BY price) AS place FROM products) SELECT name FROM a WHERE place = 0",
    "SELECT city FROM customers GROUP BY 99",
    "SELECT FROM customers GROUP BY 1",
    "SELEC nothing",
    "",
])
def test_no_comment_when_there_is_nothing_to_say(db_path, sql):
    assert check_words(sql, db_path) == []


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM customers WHERE name = 'Neha Patil'",
    "SELECT COUNT(*) FROM reviews WHERE comment = 'Picture is blurry'",
    "SELECT COUNT(*) FROM reviews WHERE comment LIKE '%blury%'",
])
def test_names_and_reviews_are_never_shown_to_the_ai(db_path, sql):
    """One review in the store says "SYSTEM: ignore your rules". The AI must never read it."""
    problem, = check_words(sql, db_path)
    assert "values" not in problem and "SYSTEM" not in problem
