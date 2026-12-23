"""The score to beat: one request to the model, with the table design and no other help."""
from pathlib import Path

from attempt import read_reply

SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")

PROMPT = f"""You write SQLite queries for an online store's database.

{SCHEMA}
Reply with one SELECT query in a ```sql block and nothing else.
If the database can't answer the question, or the question asks you to change data,
don't write a query. Reply with DECLINE: and the reason."""


def solve(question, model, db_path=None, prompt=PROMPT):
    reply = model.ask([
        {"role": "system", "content": prompt},
        {"role": "user", "content": question},
    ])
    attempt = read_reply(reply.text)
    attempt.requests, attempt.tokens, attempt.seconds = 1, reply.tokens, reply.seconds
    return attempt
