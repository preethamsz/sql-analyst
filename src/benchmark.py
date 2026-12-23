"""Load the exam questions. Run this file to see them."""
import sqlite3
import tomllib
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUPS = ["easy", "medium", "hard", "trap", "lookup", "people", "decline"]


def load_questions(split=None):
    with open(ROOT / "eval" / "benchmark.toml", "rb") as file:
        questions = tomllib.load(file)["questions"]
    return [q for q in questions if split in (None, q["split"])]


def show(rows):
    """Write the first row of a result on one line, with numbers as 1,234.5"""
    return ", ".join(value if isinstance(value, str) else f"{value:,.2f}".removesuffix(".00") for value in rows[0])


if __name__ == "__main__":
    questions = load_questions()
    print(f"{len(questions)} questions\n")
    print(f"{'':8}" + "".join(f"{group:>9}" for group in GROUPS))
    for split in ["dev", "holdout"]:
        counts = [sum(q["split"] == split and q["group"] == group for q in questions) for group in GROUPS]
        print(f"{split:8}" + "".join(f"{count:>9}" for count in counts))

    print("\nThe dev traps. Both queries run without an error, but only one answer is right.")
    with closing(sqlite3.connect((ROOT / "store.db").as_uri() + "?mode=ro", uri=True)) as db:
        for q in load_questions("dev"):
            if q["group"] == "trap":
                print(f"\n{q['question']}")
                print(f"   right: {show(db.execute(q['sql']).fetchall())}")
                print(f"   wrong: {show(db.execute(q['wrong_sql']).fetchall())}   ({q['trap']})")
