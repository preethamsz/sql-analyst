import pytest

from agent import MOST_REQUESTS, Tools, agent, begin, solve
from llm import Reply


class Script:
    """A pretend AI that gives these replies, one after the other, and remembers what it was told."""

    def __init__(self, *replies):
        self.replies, self.told = list(replies), []

    def ask(self, messages):
        self.told.append(messages[-1]["content"])
        return Reply(self.replies.pop(0), tokens=1000, seconds=0.5)


def query(sql):
    return f"```sql\n{sql}\n```"


def work(db_path, *replies):
    script = Script(*replies)
    return agent.invoke(begin("A question"), context=Tools(script, db_path)), script.told[1:]


CUSTOMERS = query("SELECT COUNT(*) FROM customers")


def test_a_good_query_needs_one_request(db_path):
    state, told = work(db_path, CUSTOMERS)
    assert state["result"].rows == [(2000,)] and told == []


@pytest.mark.parametrize("first_reply, complaint", [
    (query("SELECT COUNT(colour) FROM customers"), "It failed: no such column: colour"),
    (query("DROP TABLE customers"), "It failed: Refused"),
    ("There are about 2,000.", "It has no SQL query"),
    (query("SELECT COUNT(*) FROM products WHERE category = 'sports'"), "products.category is never 'sports'"),
    (query("SELECT name FROM products WHERE price > 900000"), "It found nothing"),
])
def test_it_hears_what_is_wrong_and_can_fix_it(db_path, first_reply, complaint):
    state, (told,) = work(db_path, first_reply, CUSTOMERS)
    assert complaint in told
    assert state["result"].rows == [(2000,)] and state["problems"] == [] and state["requests"] == 2


def test_it_can_stand_by_its_answer(db_path):
    """There really are no customers in Paris. It shouldn't be asked about that twice."""
    state, told = work(db_path, query("SELECT COUNT(*) FROM customers WHERE city = 'Paris'"),
                       query("SELECT COUNT(*) FROM customers WHERE LOWER(TRIM(city)) = 'paris'"))
    assert len(told) == 1 and state["result"].rows == [(0,)] and state["problems"] == []


def test_it_cannot_stand_by_a_query_that_fails(db_path):
    broken = query("SELECT COUNT(colour) FROM customers")
    state, told = work(db_path, broken, broken, CUSTOMERS)
    assert len(told) == 2 and state["result"].rows == [(2000,)]


def test_it_gives_up_after_a_few_tries(db_path):
    state, _ = work(db_path, *[query("SELECT colour FROM customers")] * 20)
    assert state["requests"] == MOST_REQUESTS
    assert state["result"] is None and state["problems"]


@pytest.mark.parametrize("reply, field", [("DECLINE: no costs", "declined"), ("ASK: which year?", "asked")])
def test_it_can_decline_or_ask(db_path, reply, field):
    state, told = work(db_path, reply)
    assert getattr(state["attempt"], field) and told == []


def test_a_follow_up_brings_the_earlier_question_along():
    messages = begin("and in 2025?", [("What was our revenue in 2026?", "SELECT 1")])["messages"]
    assert [(message["role"], message["content"]) for message in messages[1:]] == [
        ("user", "What was our revenue in 2026?"), ("assistant", query("SELECT 1")), ("user", "and in 2025?")]


def test_the_exam_sees_the_total_cost(db_path):
    attempt = solve("A question", Script(query("SELECT 0"), CUSTOMERS), db_path)
    assert (attempt.sql, attempt.requests, attempt.tokens, attempt.seconds) == \
           ("SELECT COUNT(*) FROM customers", 2, 2000, 1.0)
