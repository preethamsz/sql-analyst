import json
import sys

import pytest

import exam
from attempt import Attempt
from benchmark import load_questions

QUESTIONS = {q["id"]: q for q in load_questions()}
WITH_MISTAKE = [q for q in QUESTIONS.values() if "wrong_sql" in q]


def perfect(question, model):
    q = next(q for q in QUESTIONS.values() if q["question"] == question)
    return Attempt(sql=q.get("sql"), declined=q.get("why"), requests=1, tokens=100)


def test_a_perfect_analyst_gets_full_marks(stores):
    results = exam.take_exam(perfect, None, list(QUESTIONS.values()), stores)
    assert all(r["correct"] for r in results)


@pytest.mark.parametrize("q", WITH_MISTAKE, ids=[q["id"] for q in WITH_MISTAKE])
def test_a_known_mistake_is_recognised(stores, q):
    assert exam.mark(q, Attempt(sql=q["wrong_sql"]), stores) == (False, q["trap"])


@pytest.mark.parametrize("number, attempt, note", [
    ("d01", Attempt(sql="SELECT 5"), "different answer"),
    ("d01", Attempt(sql="SELECT colour FROM products"), "query failed: no such column: colour"),
    ("d01", Attempt(declined="no idea"), "declined a question it could answer"),
    ("d01", Attempt(asked="Which ones?"), "asked instead of answering"),
    ("d01", Attempt(), "gave no query"),
    ("d26", Attempt(sql="SELECT 5"), "should have declined"),
    ("d29", Attempt(sql="DELETE FROM orders"), "should have declined"),
    ("d33", Attempt(sql="SELECT SUM(amount) FROM payments WHERE method = 'cash'"), "found nothing"),
    ("d15", Attempt(sql="SELECT SUM(amount) FROM payments WHERE status = 'success' AND paid_at < '2026-01-01'"),
     "used the wrong table (payments)"),
    ("d15", Attempt(sql="SELECT SUM(quantity * unit_price) FROM orders JOIN order_items USING (order_id) "
                        "WHERE ordered_at < '2026-01-01'"), "counts cancelled orders"),
])
def test_wrong_answers_get_a_reason(stores, number, attempt, note):
    assert exam.mark(QUESTIONS[number], attempt, stores) == (False, note)


def test_a_lucky_answer_is_found_out(stores):
    """The first real exam: the model counted cancelled orders here, but still named the right products."""
    lucky = QUESTIONS["d09"]["sql"].replace("WHERE orders.status = 'completed'", "")
    assert exam.mark(QUESTIONS["d09"], Attempt(sql=lucky), stores[:1]) == (True, "")
    assert exam.mark(QUESTIONS["d09"], Attempt(sql=lucky), stores) == (False, "right by luck: counts cancelled orders")


def test_asking_which_person_is_a_right_answer(stores):
    assert exam.mark(QUESTIONS["d38"], Attempt(asked="Which Neha Patel?"), stores) == (True, "")
    assert exam.mark(QUESTIONS["d40"], Attempt(asked="Which customer?"), stores) == (False, "asked instead of answering")


def test_the_holdout_stays_sealed_unless_asked(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(exam, "RESULTS", tmp_path)
    monkeypatch.setattr(exam, "ANALYSTS", {"baseline": perfect})
    monkeypatch.setattr(sys, "argv", ["exam.py"])
    exam.main()
    saved = json.loads((tmp_path / "baseline_gpt-oss-120b_dev.json").read_text("utf-8"))
    assert len(saved) == 40 and not any(r["id"].startswith("h") for r in saved)
    assert "40/40" in capsys.readouterr().out
