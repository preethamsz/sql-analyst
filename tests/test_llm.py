"""These tests use a pretend Groq server, so they are free and work offline."""
import httpx
import pytest
from groq import Groq

import llm

QUESTION = [{"role": "user", "content": "How many customers?"}]


def pretend_groq(*answers):
    """A real Groq client whose requests are answered from this list instead of the internet."""
    waiting = list(answers)
    return Groq(api_key="test", max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(lambda request: waiting.pop(0))))


def success(text="SELECT 1", tokens=800):
    limits = {"x-ratelimit-remaining-requests": "42", "x-ratelimit-limit-requests": "100"}
    return httpx.Response(200, headers=limits, json={
        "id": "1", "object": "chat.completion", "created": 1, "model": "test",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 700, "completion_tokens": tokens - 700, "total_tokens": tokens}})


def too_many(retry_after):
    return httpx.Response(429, headers={"retry-after": str(retry_after)}, json={"error": {"message": "limit"}})


@pytest.fixture
def waits(monkeypatch):
    """Skip real waiting, and record how long we would have waited."""
    clock, waits = [0.0], []

    def sleep(seconds):
        waits.append(round(seconds))
        clock[0] += seconds

    monkeypatch.setattr(llm.time, "sleep", sleep)
    monkeypatch.setattr(llm.time, "monotonic", lambda: clock[0])
    return waits


def test_the_same_question_is_only_sent_once(tmp_path, waits):
    first = llm.Model("gpt-oss-20b", pretend_groq(success()), tmp_path).ask(QUESTION)
    again = llm.Model("gpt-oss-20b", pretend_groq(), tmp_path).ask(QUESTION)     # this server has no answers
    assert first == again
    assert first.text == "SELECT 1" and first.tokens == 800


def test_it_knows_how_many_requests_are_left(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(success()), tmp_path)
    model.ask(QUESTION)
    assert model.allowance == "Groq allows 42 more requests for gpt-oss-20b now, and gives one back every 14 minutes."


def test_short_limit_waits_and_tries_again(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(too_many(7), success()), tmp_path)
    assert model.ask(QUESTION).text == "SELECT 1"
    assert 8 in waits


def test_daily_limit_stops_with_a_clear_message(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(too_many(864)), tmp_path)
    with pytest.raises(llm.LimitReached, match="daily limit .* comes back in 14 minutes"):
        model.ask(QUESTION)


def test_server_trouble_is_retried(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(httpx.Response(503), success()), tmp_path)
    assert model.ask(QUESTION).text == "SELECT 1"


def test_empty_reply_is_asked_again(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(success(text=""), success()), tmp_path)
    assert model.ask(QUESTION).text == "SELECT 1"


def test_wrong_key_stops_with_a_clear_message(tmp_path, waits):
    wrong_key = httpx.Response(401, json={"error": {"message": "Invalid API Key"}})
    model = llm.Model("gpt-oss-20b", pretend_groq(wrong_key), tmp_path)
    with pytest.raises(llm.ModelProblem, match="Invalid API Key"):
        model.ask(QUESTION)


def test_long_answers_are_followed_by_a_longer_pause(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(success(tokens=4000), success()), tmp_path)
    model.ask(QUESTION)
    model.ask([{"role": "user", "content": "Another question"}])
    assert waits[-1] == 30       # 4,000 of the 8,000 tokens allowed each minute


def test_missing_key_gives_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "ROOT", tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(llm.ModelProblem, match="No API key"):
        llm.connect()
