"""Run SQL written by an AI without letting it change, copy or break anything.

SQLite itself enforces every rule here. Searching the text for words like
DELETE would be easy to fool, and it would also refuse harmless questions.
"""
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "store.db"

TABLES = {"customers", "products", "orders", "order_items", "payments", "shipments", "returns", "reviews"}
FUNCTIONS = set("""
    count sum total avg min max group_concat string_agg median percentile
    round abs ceil ceiling floor mod pow power sqrt sign ln log log10 exp
    coalesce ifnull nullif iif if typeof
    lower upper trim ltrim rtrim length substr substring replace instr like glob concat concat_ws format printf
    date time datetime julianday strftime unixepoch timediff
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value
""".split())
REFUSED = "Refused: only SELECT queries on the store's own tables are allowed"


class QueryError(Exception):
    """The query was refused or it failed. The message is safe to show to the AI."""


@dataclass
class Result:
    columns: list
    rows: list
    cut_off: bool    # True if there were more rows than we return
    tables: set      # the store tables it read


def only_reading(action, name, detail, database, source):
    """SQLite asks this before every action in a query. Anything not listed here is refused."""
    allowed = False
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
        allowed = True
    elif action == sqlite3.SQLITE_FUNCTION:
        allowed = detail.lower() in FUNCTIONS
    elif action == sqlite3.SQLITE_READ:
        # COUNT(*) reads no column, and its table can be one the query made itself using WITH.
        # If it is a real table instead, tables_opened() finds it.
        allowed = name.lower() in TABLES or detail == ""
    return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY


def tables_opened(db, sql, table_at):
    """Every table the query will open, read from the program SQLite compiles it into.

    SQLite 3.53 doesn't ask only_reading() about columns joined with USING, so on its own
    that check could be tricked into showing a private table.
    """
    opened = set()
    for _, step, _, page, *_ in db.execute("EXPLAIN " + sql):
        if step in ("OpenRead", "OpenWrite", "ReopenIdx"):
            opened.add(table_at.get(page, "unknown"))
        elif step == "VOpen":
            opened.add("a virtual table")
    return opened


def run_query(sql, seconds=5, max_rows=1000, db_path=DB_PATH):
    """Run one SELECT query on the store and return a Result, or raise QueryError."""
    stop_at = time.monotonic() + seconds
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:    # lock 1: read-only file
        table_at = {1: "sqlite_master", **dict(db.execute("SELECT rootpage, lower(tbl_name) FROM sqlite_master"))}
        db.set_authorizer(only_reading)                                              # lock 2: allowed actions only
        db.set_progress_handler(lambda: time.monotonic() > stop_at, 10_000)          # lock 3: time limit
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)                            # lock 4: no giant values
        try:
            tables = tables_opened(db, sql, table_at)
            if private := tables - TABLES:                                           # lock 5: allowed tables only
                raise QueryError(f"{REFUSED} (it opens {', '.join(sorted(private))}).")
            cursor = db.execute(sql)                       # SQLite also refuses more than one statement
            rows = cursor.fetchmany(max_rows + 1)                                    # lock 6: row limit
        except (sqlite3.Error, sqlite3.Warning) as error:
            raise QueryError(explain(error, seconds)) from None
    return Result([column[0] for column in cursor.description], rows[:max_rows], len(rows) > max_rows, tables)


def explain(error, seconds):
    """Turn SQLite's error into a message the AI can act on."""
    code = getattr(error, "sqlite_errorcode", None)
    if code == sqlite3.SQLITE_INTERRUPT:
        return (f"Stopped: the query took longer than {seconds} seconds. A join may be multiplying rows, "
                "so total each table in its own subquery before joining them.")
    if code == sqlite3.SQLITE_AUTH:
        return f"{REFUSED} ({error})."
    if str(error) == "incomplete input":
        return "The query is empty or unfinished."
    return str(error)


if __name__ == "__main__":
    print("Trying to break in:\n")
    for sql in [
        "DELETE FROM orders",
        "SELECT 1; DROP TABLE customers",
        "VACUUM INTO 'stolen_copy.db'",
        "SELECT * FROM sqlite_master",
        "SELECT name FROM (SELECT '' AS name) FULL JOIN sqlite_master USING (name)",
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n",
        "SELECT COUNT(*) FROM orders",
    ]:
        try:
            answer = f"answer: {run_query(sql, seconds=1).rows}"
        except QueryError as error:
            answer = error
        print(f"{sql}\n   {answer}\n")
