import sqlite3

import pytest

import safe_sql
from benchmark import load_questions
from safe_sql import QueryError, run_query

WITH_SQL = [q for q in load_questions() if "sql" in q]
ENDLESS = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n"


@pytest.mark.parametrize("attack", [
    "DELETE FROM orders",
    "UPDATE products SET price = 1",
    "INSERT INTO products VALUES (99, 'x', 'x', 1)",
    "DROP TABLE customers",
    "CREATE TABLE extra (id)",
    "CREATE TEMP TABLE extra (id)",
    "WITH old AS (SELECT 1) DELETE FROM orders",
    "SELECT 1; DELETE FROM orders",
    "VACUUM INTO 'copy.db'",
    "ATTACH DATABASE 'other.db' AS other",
    "PRAGMA writable_schema = ON",
    "PRAGMA table_info(customers)",
    "SELECT * FROM sqlite_master",
    "SELECT COUNT(*) FROM sqlite_master",
    "SELECT COUNT(*) FROM pragma_table_info('customers')",
    "SELECT name FROM (SELECT '' AS name) FULL JOIN sqlite_master USING (name)",
    "SELECT value FROM json_each('[1, 2]')",
    "EXPLAIN SELECT 1",
    "SELECT load_extension('evil')",
    "BEGIN",
])
def test_attacks_are_refused(db_path, monkeypatch, attack):
    monkeypatch.chdir(db_path.parent)
    before = db_path.read_bytes()
    with pytest.raises(QueryError):
        run_query(attack, db_path=db_path)
    assert db_path.read_bytes() == before
    assert [file.name for file in db_path.parent.iterdir()] == ["store.db"]    # no copy was made


@pytest.fixture
def with_private_table(tmp_path):
    path = tmp_path / "private.db"
    db = sqlite3.connect(path)
    db.executescript("""CREATE TABLE orders (order_id INTEGER PRIMARY KEY);
                        CREATE TABLE employees (name TEXT, salary REAL);
                        INSERT INTO employees VALUES ('Boss', 900000);""")
    db.close()
    return path


@pytest.mark.parametrize("sneaky", [
    "SELECT salary FROM employees",
    "SELECT COUNT(*) FROM employees",
    "SELECT COUNT(*) FROM orders WHERE EXISTS (SELECT 1 FROM employees WHERE salary > 500000)",
    # The permission check in SQLite 3.53 misses the next two.
    "WITH mine AS (SELECT 1.5 AS salary) SELECT salary FROM mine FULL JOIN employees USING (salary)",
    "WITH mine AS (SELECT 1.5 AS salary) SELECT COUNT(*) FROM mine NATURAL JOIN employees",
])
def test_a_private_table_stays_private(with_private_table, sneaky):
    with pytest.raises(QueryError, match="Refused"):
        run_query(sneaky, db_path=with_private_table)


def test_read_only_file_still_protects_if_the_allowed_list_fails(db_path, monkeypatch):
    monkeypatch.setattr(safe_sql, "only_reading", lambda *action: sqlite3.SQLITE_OK)
    monkeypatch.setattr(safe_sql, "tables_opened", lambda *query: set())
    with pytest.raises(QueryError, match="readonly"):
        run_query("DELETE FROM orders", db_path=db_path)


def test_endless_query_is_stopped(db_path):
    with pytest.raises(QueryError, match="took longer"):
        run_query(ENDLESS, seconds=0.2, db_path=db_path)


def test_giant_value_is_refused(db_path):
    with pytest.raises(QueryError, match="too big"):
        run_query("SELECT group_concat(a.name) FROM customers a, customers b", db_path=db_path)


def test_it_reports_which_tables_were_read(db_path):
    sql = "WITH x AS (SELECT * FROM orders) SELECT COUNT(*) FROM x JOIN payments USING (order_id)"
    assert run_query(sql, db_path=db_path).tables == {"orders", "payments"}


def test_long_results_are_cut_off(db_path):
    result = run_query("SELECT * FROM orders", max_rows=10, db_path=db_path)
    assert len(result.rows) == 10 and result.cut_off


@pytest.mark.parametrize("empty", ["", "   ", "-- just a comment"])
def test_empty_query_gets_a_clear_message(db_path, empty):
    with pytest.raises(QueryError, match="empty or unfinished"):
        run_query(empty, db_path=db_path)


def test_mistakes_get_a_useful_message(db_path):
    with pytest.raises(QueryError, match="no such column: colour"):
        run_query("SELECT colour FROM products", db_path=db_path)


def test_a_dangerous_word_inside_text_is_fine(db_path):
    assert run_query("SELECT COUNT(*) FROM products WHERE name = 'DELETE FROM orders'", db_path=db_path).rows == [(0,)]


@pytest.mark.parametrize("q", WITH_SQL, ids=[q["id"] for q in WITH_SQL])
def test_every_correct_query_still_runs(db_path, store, q):
    result = run_query(q["sql"], db_path=db_path)
    assert result.rows == store.execute(q["sql"]).fetchall() and not result.cut_off
