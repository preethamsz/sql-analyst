"""The baseline plus the company's own definitions. Still one request."""
from pathlib import Path

import baseline

RULES = (Path(__file__).parent.parent / "knowledge" / "business_rules.md").read_text(encoding="utf-8")

PROMPT = f"""You write SQLite queries for an online store's database.

{baseline.SCHEMA}
{RULES}
Reply with one SELECT query in a ```sql block and nothing else.
If the database can't answer the question, or the question asks you to change data,
don't write a query. Reply with DECLINE: and the reason.
If you can't tell who or what the question means, don't guess. Reply with ASK: and your question."""


def solve(question, model, db_path=None):
    return baseline.solve(question, model, prompt=PROMPT)
