import pytest

from checks import run_and_check
from present import answer, changes, definitions, marks


@pytest.mark.parametrize("sql, circled", [
    ("SELECT COUNT(*) FROM payments WHERE method = 'cash on delivery'", ["'cash on delivery'"]),
    ("SELECT COUNT(*) FROM returns WHERE reason LIKE '%broken%'", ["'%broken%'"]),
    ("SELECT COUNT(*) FROM customers WHERE city = 'Bangalore'", ["'Bangalore'"]),
    ("SELECT COUNT(*) FROM orders WHERE ordered_at BETWEEN '2025-01-01' AND '2025-11-30'", ["'2025-11-30'"]),
    ("SELECT c.city, COUNT(*) FROM customers c GROUP BY c.city", ["c.city", "c.city"]),
    ("SELECT colour FROM products", ["colour"]),
    ("SELECT name FROM products WHERE price > 900000", []),
])
def test_the_words_with_a_problem_are_circled(db_path, sql, circled):
    _, (problem,) = run_and_check(sql, db_path)
    assert [sql[start:end] for start, end in marks(sql, problem)] == circled


@pytest.mark.parametrize("before, after, new", [
    ("SELECT 1 WHERE method = 'cash'", "SELECT 1 WHERE method = 'COD'", ["'COD'"]),
    ("WHERE city = 'Pune'", "WHERE LOWER(TRIM(city)) = 'pune'", ["LOWER(TRIM(city)) = 'pune'"]),
    ("SELECT 1", "SELECT 1", []),
])
def test_what_changed_is_highlighted(before, after, new):
    assert [after[start:end] for start, end in changes(before, after)] == new


@pytest.mark.parametrize("sql, show", [
    ("SELECT COUNT(*) FROM customers", "facts"),
    ("SELECT name, price FROM products ORDER BY price DESC LIMIT 1", "facts"),
    ("SELECT comment FROM reviews WHERE comment LIKE '%SYSTEM%'", "table"),     # too long to print big
    ("SELECT channel, COUNT(*) AS orders FROM orders GROUP BY channel", "bars"),
    ("SELECT strftime('%Y', ordered_at) AS year, COUNT(*) AS orders FROM orders GROUP BY year", "bars"),
    ("SELECT substr(ordered_at, 1, 7) AS month, COUNT(*) AS orders FROM orders GROUP BY month", "line"),
    ("SELECT reviewed_on, rating, comment FROM reviews LIMIT 5", "table"),      # single reviews are not a trend
    ("SELECT name, price FROM products", "table"),                              # too many bars to read
    ("SELECT channel, status, COUNT(*) FROM orders GROUP BY channel, status", "table"),
    ("SELECT name FROM products LIMIT 5", "table"),
    ("SELECT 'a' AS word, -5 AS change UNION SELECT 'b', 5", "table"),
])
def test_the_chart_fits_the_answer(db_path, sql, show):
    result, _ = run_and_check(sql, db_path)
    assert answer(result)["show"] == show


def test_customers_with_the_same_name_are_told_apart_by_id(db_path):
    result, _ = run_and_check("SELECT customer_id, name, COUNT(*) AS orders FROM customers "
                              "JOIN orders USING (customer_id) WHERE name = 'Neha Patel' GROUP BY customer_id", db_path)
    shown = answer(result)
    assert shown["show"] == "bars" and shown["columns"][shown["label"]]["title"] == "Customer id"


def test_every_definition_is_shown():
    assert len(definitions()) == 13 and definitions()[1].startswith("**Revenue**")
