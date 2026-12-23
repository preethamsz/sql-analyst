import json
import sys

import pytest

import exam
from attempt import Attempt
from benchmark import load_questions

QUESTIONS = {q["id"]: q for q in load_questions()}
WITH_MISTAKE = [q for q in QUESTIONS.values() if "wrong_sql" in q]


def perfect(question, model, db_path):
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


def test_it_does_not_name_the_wrong_mistake(stores):
    """From a real exam: this query adds up units instead of counting orders. On the second store, that
    names the same product as counting cancelled orders would, so one store can't tell the two apart."""
    units = QUESTIONS["d32"]["sql"].replace("COUNT(*)", "SUM(other_items.quantity)")
    assert exam.mark(QUESTIONS["d32"], Attempt(sql=units), stores) == (False, "right by luck: different answer")


def test_asking_which_person_is_a_right_answer(stores):
    asked = Attempt(asked="Which one?")
    assert exam.mark(QUESTIONS["d38"], asked, stores) == (True, "")
    assert exam.mark(QUESTIONS["d40"], asked, stores) == (False, "asked instead of answering")


@pytest.fixture
def results(monkeypatch, tmp_path, stores):
    monkeypatch.setattr(exam, "build_stores", lambda folder: stores)      # building them again takes seconds
    monkeypatch.setattr(exam, "RESULTS", tmp_path)
    monkeypatch.setattr(exam, "ANALYSTS", {"baseline": perfect, "agent": perfect})
    return tmp_path


def test_the_holdout_stays_sealed_unless_asked(monkeypatch, results, capsys):
    monkeypatch.setattr(sys, "argv", ["exam.py"])
    exam.main()
    saved = json.loads((results / "baseline_gpt-oss-120b_dev.json").read_text("utf-8"))
    assert len(saved) == 40 and not any(r["id"].startswith("h") for r in saved)
    assert "40/40" in capsys.readouterr().out


def test_practice_uses_only_the_missed_questions_and_saves_no_score(monkeypatch, results, capsys):
    earlier = [{"id": "d01", "correct": True}, {"id": "d02", "correct": False}, {"id": "d27", "correct": False}]
    (results / "baseline_gpt-oss-120b_dev.json").write_text(json.dumps(earlier), "utf-8")
    monkeypatch.setattr(sys, "argv", ["exam.py", "--analyst", "agent", "--missed-by", "baseline"])
    exam.main()
    assert "PRACTICE: 2/2" in capsys.readouterr().out
    assert not (results / "agent_gpt-oss-120b_dev.json").exists()
