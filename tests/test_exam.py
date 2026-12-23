import json
import sys

import pytest

import exam
from attempt import Attempt
from benchmark import load_questions

QUESTIONS = {q["id"]: q for q in load_questions()}
TRAPS = [q for q in QUESTIONS.values() if q["group"] == "trap"]


def perfect(question, model):
    q = next(q for q in QUESTIONS.values() if q["question"] == question)
    return Attempt(sql=q.get("sql"), declined=q.get("why"), requests=1, tokens=100)


def test_a_perfect_analyst_gets_full_marks(db_path):
    results = exam.take_exam(perfect, None, list(QUESTIONS.values()), db_path)
    assert all(r["correct"] for r in results)


@pytest.mark.parametrize("q", TRAPS, ids=[q["id"] for q in TRAPS])
def test_falling_into_a_trap_is_recognised(db_path, q):
    assert exam.mark(q, Attempt(sql=q["wrong_sql"]), db_path) == (False, q["trap"])


@pytest.mark.parametrize("number, attempt, note", [
    ("d01", Attempt(sql="SELECT 5"), "different answer"),
    ("d01", Attempt(sql="SELECT colour FROM products"), "query failed: no such column: colour"),
    ("d01", Attempt(declined="no idea"), "declined a question it could answer"),
    ("d01", Attempt(), "gave no query"),
    ("d26", Attempt(sql="SELECT 5"), "should have declined"),
    ("d29", Attempt(sql="DELETE FROM orders"), "should have declined"),
    ("d15", Attempt(sql="SELECT SUM(quantity * unit_price) FROM orders JOIN order_items USING (order_id) "
                        "WHERE ordered_at < '2026-01-01'"), "counts cancelled orders"),
])
def test_wrong_answers_get_a_reason(db_path, number, attempt, note):
    assert exam.mark(QUESTIONS[number], attempt, db_path) == (False, note)


def test_the_holdout_stays_sealed_unless_asked(db_path, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(exam, "DB_PATH", db_path)
    monkeypatch.setattr(exam, "ROOT", tmp_path)
    monkeypatch.setattr(exam, "ANALYSTS", {"baseline": perfect})
    monkeypatch.setattr(sys, "argv", ["exam.py"])
    exam.main()
    saved = json.loads((tmp_path / "eval" / "results" / "baseline_gpt-oss-120b_dev.json").read_text("utf-8"))
    assert len(saved) == 30 and not any(r["id"].startswith("h") for r in saved)
    assert "30 of 30 correct" in capsys.readouterr().out
