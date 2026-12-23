import pytest

from attempt import read_reply


@pytest.mark.parametrize("reply, sql", [
    ("```sql\nSELECT 1\n```", "SELECT 1"),
    ("```sqlite\nSELECT 1\n```", "SELECT 1"),
    ("Here it is:\n```\nWITH a AS (SELECT 1) SELECT * FROM a\n```\nDone.", "WITH a AS (SELECT 1) SELECT * FROM a"),
    ("SELECT 1", "SELECT 1"),
    ("<think>Should I DECLINE? ```sql SELECT 2```</think>\n```sql\nSELECT 1\n```", "SELECT 1"),
])
def test_finds_the_sql(reply, sql):
    assert read_reply(reply) == (sql, None)


@pytest.mark.parametrize("reply, reason", [
    ("DECLINE: there are no costs", "there are no costs"),
    ("**DECLINE:** there are no costs", "there are no costs"),
    ("I can't do that.\nDECLINE: there are no costs", "there are no costs"),
    ("DECLINE", "no reason given"),
])
def test_finds_a_refusal(reply, reason):
    assert read_reply(reply) == (None, reason)


def test_a_reply_with_neither_is_not_guessed_at():
    assert read_reply("I think the answer is about 500.") == (None, None)
