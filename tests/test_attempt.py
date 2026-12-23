import pytest

from attempt import Attempt, read_reply


@pytest.mark.parametrize("reply, sql", [
    ("```sql\nSELECT 1\n```", "SELECT 1"),
    ("```sqlite\nSELECT 1\n```", "SELECT 1"),
    ("Here it is:\n```\nWITH a AS (SELECT 1) SELECT * FROM a\n```\nDone.", "WITH a AS (SELECT 1) SELECT * FROM a"),
    ("SELECT 1", "SELECT 1"),
    ("<think>Should I DECLINE? ```sql SELECT 2```</think>\n```sql\nSELECT 1\n```", "SELECT 1"),
])
def test_finds_the_sql(reply, sql):
    assert read_reply(reply) == Attempt(sql=sql)


@pytest.mark.parametrize("reply, reason", [
    ("DECLINE: there are no costs", "there are no costs"),
    ("**DECLINE:** there are no costs", "there are no costs"),
    ("I can't do that.\nDECLINE: there are no costs", "there are no costs"),
    ("DECLINE", "no reason given"),
])
def test_finds_a_refusal(reply, reason):
    assert read_reply(reply) == Attempt(declined=reason)


@pytest.mark.parametrize("reply", [
    "ASK: Which Neha Patel?",
    "**ASK:** Which Neha Patel?",
    "Hmm.\nASK: Which Neha Patel?",
])
def test_finds_a_question_for_the_user(reply):
    assert read_reply(reply) == Attempt(asked="Which Neha Patel?")


def test_a_reply_with_none_of_these_is_not_guessed_at():
    assert read_reply("I think the answer is about 500.") == Attempt()
