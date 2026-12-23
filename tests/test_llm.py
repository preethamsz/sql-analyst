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


def different_questions(count):
    return [[{"role": "user", "content": f"Question {number}"}] for number in range(count)]


@pytest.mark.parametrize("tokens, without_waiting", [(1000, 8), (3000, 2), (100, 10)])
def test_it_waits_before_going_over_the_limits_of_one_minute(tmp_path, waits, tokens, without_waiting):
    """8,000 tokens and 10 requests a minute, whichever comes first."""
    model = llm.Model("gpt-oss-20b", pretend_groq(*[success(tokens=tokens)] * 20), tmp_path)
    questions = different_questions(without_waiting + 1)
    for question in questions[:-1]:
        model.ask(question)
    assert waits == []
    model.ask(questions[-1])
    assert waits == [llm.MINUTE]


def test_once_the_day_is_used_up_it_stops_asking_groq(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(too_many(864)), tmp_path)      # only one answer: a second would fail
    for question in different_questions(2):
        with pytest.raises(llm.LimitReached):
            model.ask(question)


def test_new_replies_can_stay_out_of_the_saved_file(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(success()), tmp_path, keep=False)
    assert model.ask(QUESTION) == model.ask(QUESTION)
    assert list(tmp_path.iterdir()) == []


def test_the_next_model_takes_over_when_one_is_used_up(tmp_path, waits):
    first = llm.Model("gpt-oss-20b", pretend_groq(success("from the first"), too_many(1200)), tmp_path)
    second = llm.Model("gpt-oss-120b", pretend_groq(success("from the second"), too_many(600)), tmp_path)
    both = llm.FirstAvailable([first, second])
    one, two, three = different_questions(3)
    assert both.ask(one).text == "from the first"
    assert both.ask(two).text == "from the second"
    assert both.knows(one) and both.knows(two) and not both.knows(three)
    with pytest.raises(llm.LimitReached) as limit:
        both.ask(three)
    assert limit.value.minutes == 10      # the shortest wait of the two


def test_only_saved_never_sends_a_request(tmp_path, waits):
    model = llm.Model("gpt-oss-20b", pretend_groq(success()), tmp_path)
    saved = llm.OnlySaved(model)
    with pytest.raises(llm.ModelProblem, match="no saved answer"):
        saved.ask(QUESTION)
    model.ask(QUESTION)
    assert saved.ask(QUESTION).text == "SELECT 1"


def test_missing_key_gives_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "ROOT", tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(llm.ModelProblem, match="No API key"):
        llm.connect()
