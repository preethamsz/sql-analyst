import json
import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

import app as web
from llm import LimitReached, ModelProblem, Reply


class Script:
    """A pretend AI that gives these replies in order, and has already saved the questions in "saved"."""

    def __init__(self, *replies, saved=()):
        self.replies, self.saved = list(replies), saved

    def knows(self, messages):
        return messages[-1]["content"] in self.saved

    def ask(self, messages):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Reply(reply, tokens=1000, seconds=0.5)


@pytest.fixture
def ask(monkeypatch, db_path):
    monkeypatch.setattr(web, "DB_PATH", db_path)
    monkeypatch.setattr(web, "visits", web.defaultdict(list))
    browser = TestClient(web.app)

    def ask(model, question="A question", address="1.1.1.1", **more):
        monkeypatch.setattr(web, "models", model)
        response = browser.post("/ask", json={"question": question, **more}, headers={"x-real-ip": address})
        assert response.status_code == 200
        return [json.loads(line) for line in response.text.splitlines()]

    ask.browser = browser
    return ask


def query(sql):
    return f"```sql\n{sql}\n```"


def test_the_page_hears_about_every_step(ask):
    steps = ask(Script(query("SELECT COUNT(*) AS found FROM payments WHERE method = 'cash'"),
                       query("SELECT SUM(amount) AS found FROM payments WHERE method = 'COD' AND status = 'success'")))
    assert [step["step"] for step in steps] == ["write", "check", "write", "check", "answer"]
    assert "payments.method is never 'cash'" in steps[1]["problems"][0]["text"] and steps[1]["problems"][0]["marks"]
    assert steps[2]["changes"] and steps[3]["problems"] == []
    assert steps[4]["rows"] == [[3221280.0]] and steps[4]["show"] == "facts" and steps[4]["sure"]


@pytest.mark.parametrize("reply, last_step", [
    ("DECLINE: no costs", {"step": "declined", "text": "no costs"}),
    ("ASK: which year?", {"step": "asked", "text": "which year?"}),
    (ModelProblem("Groq refused the request"), {"step": "stopped", "text": "Groq refused the request"}),
])
def test_other_endings(ask, reply, last_step):
    assert ask(Script(reply))[-1] == last_step


def test_it_admits_when_no_query_works(ask):
    assert ask(Script(*[query("SELECT colour FROM products")] * 4))[-1] == {"step": "failed"}


def test_it_says_when_it_is_not_certain(ask):
    unsure = [query(f"SELECT COUNT(*) FROM products WHERE category = 'Sports {number}'") for number in range(4)]
    assert ask(Script(*unsure))[-1]["sure"] is False


def test_the_limit_message_says_when_to_come_back(ask):
    assert "comes back in 12 minutes" in ask(Script(LimitReached("used up", minutes=12)))[-1]["text"]


def test_opening_the_page_never_uses_up_a_request(ask):
    """The page opens with an example. If its answer isn't saved, the AI must not be asked."""
    steps = ask(Script(), only_saved=True)      # this AI has no replies, so asking it would crash
    assert [step["step"] for step in steps] == ["stopped"]


@pytest.mark.parametrize("example", re.findall(r'data-question="(.+?)"', (web.WEB / "index.html").read_text("utf-8")))
def test_the_examples_are_free(ask, example):
    assert ask(web.models, example, only_saved=True)[-1]["step"] in ("answer", "declined")


def test_one_visitor_cannot_use_up_all_requests(ask, monkeypatch):
    monkeypatch.setattr(web, "address_header", "x-real-ip")      # as on Vercel
    for _ in range(web.QUESTIONS_PER_HOUR):
        ask(Script("DECLINE: no"))
    assert "in the last hour" in ask(Script())[-1]["text"]
    assert ask(Script("DECLINE: saved", saved=["A question"]))[-1]["step"] == "declined"      # saved answers stay free
    assert ask(Script("DECLINE: no"), address="2.2.2.2")[-1]["step"] == "declined"            # and so do other visitors


def test_away_from_vercel_a_false_address_does_not_help(ask):
    for number in range(web.QUESTIONS_PER_HOUR):
        ask(Script("DECLINE: no"), address=f"3.3.3.{number}")
    assert "in the last hour" in ask(Script(), address="4.4.4.4")[-1]["text"]


def test_vercel_can_start_the_app():
    """Vercel only loads index.py, from the project folder."""
    root = web.WEB.parent
    code = "import index; print(index.app.title, index.web.address_header)"
    started = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
    assert started.stdout.strip() == "SQL Analyst x-real-ip", started.stderr
    settings = json.loads((root / "vercel.json").read_text("utf-8"))
    assert list(settings["functions"]) == ["index.py"]


@pytest.mark.parametrize("body", [{"question": ""}, {"question": "x" * 301}, {},
                                  {"question": "Fine?", "earlier": [{"question": "a", "sql": "b"}] * 4}])
def test_odd_requests_are_refused(ask, body):
    assert ask.browser.post("/ask", json=body).status_code == 422


def test_the_page_and_its_files_load(ask):
    page = ask.browser.get("/")
    assert ask.browser.head("/").status_code == 200
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert not re.search(r"<script(?![^>]*src=)|\son\w+=|style=", page.text), "the browser would block these"
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert len(files) >= 5 and all(ask.browser.get(file).status_code == 200 for file in files)
    assert all(web.VERSION in file for file in files), "a browser could keep showing an old version of these"
    assert ask.browser.get("/health").json() == {"status": "ok"}


def test_the_store_describes_itself(ask):
    store = ask.browser.get("/store").json()
    assert store["counts"]["customers"] == 2000 and store["definitions"]
