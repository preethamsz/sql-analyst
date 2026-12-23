"""Give the exam to an AI analyst and mark it.

    python src/exam.py --analyst agent
    python src/exam.py --analyst agent --missed-by rules     (only the questions that "rules" got wrong)
"""
import argparse
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

import agent
import baseline
import rules
from benchmark import GROUPS, load_questions
from build_db import save
from compare import same_answer
from llm import MODELS, LimitReached, Model, ModelProblem
from safe_sql import QueryError, run_query

RESULTS = Path(__file__).resolve().parent.parent / "eval" / "results"
ANALYSTS = {"baseline": baseline.solve, "rules": rules.solve, "agent": agent.solve}

# Every answer is marked on the main store (42) and on five other stores with
# different customers and orders. A wrong query can be right on one store by luck.
# These five were picked from 120: no question has a tie on them, and together
# they expose every known mistake (tests/test_benchmark.py checks both).
SEEDS = [42, 27, 38, 70, 79, 109]


def build_stores(folder):
    stores = [Path(folder) / f"store_{seed}.db" for seed in SEEDS]
    for store, seed in zip(stores, SEEDS):
        save(store, seed)
    return stores


def known_mistakes(question):
    """Wrong queries that can explain a wrong answer: (name of the mistake, query)."""
    if "wrong_sql" in question:
        yield question["trap"], question["wrong_sql"]
    only_completed = r"(orders\.)?status = 'completed'"
    if re.search(only_completed, question["sql"]):
        yield "counts cancelled orders", re.sub(only_completed, "1 = 1", question["sql"])
        yield "counts pending orders", re.sub(only_completed, "status <> 'cancelled'", question["sql"])


def always_agree(one, other, stores):
    """Do two queries give the same answer on every store?"""
    try:
        return all(same_answer(run_query(one, db_path=store).rows, run_query(other, db_path=store).rows)
                   for store in stores)
    except QueryError:
        return False


def find_mistake(question, sql, right, given, stores):
    """Say why an answer is wrong, as exactly as we can.

    One store isn't enough for this: two different mistakes can name the same product there.
    """
    for mistake, wrong_sql in known_mistakes(question):
        if always_agree(wrong_sql, sql, stores):
            return mistake
    if all(value in (None, 0) for row in given.rows for value in row):
        return "found nothing"
    if extra := given.tables - right.tables:
        return f"used the wrong table ({', '.join(sorted(extra))})"
    return "different answer"


def mark(question, attempt, stores):
    """Return (correct, note). The query must be right on every store."""
    if question["group"] == "decline":
        return (True, "") if attempt.declined else (False, "should have declined")
    if attempt.declined:
        return False, "declined a question it could answer"
    if attempt.asked:
        return (True, "") if question.get("ask") else (False, "asked instead of answering")
    if not attempt.sql:
        return False, "gave no query"
    if question["group"] == "people":
        stores = stores[:1]      # other stores have other customers
    for number, store in enumerate(stores):
        try:
            given = run_query(attempt.sql, db_path=store)
        except QueryError as error:
            return False, f"query failed: {str(error).split('. ')[0]}"
        right = run_query(question["sql"], db_path=store)
        if not same_answer(right.rows, given.rows):
            mistake = find_mistake(question, attempt.sql, right, given, stores)
            return False, mistake if number == 0 else f"right by luck: {mistake}"
    return True, ""


def take_exam(solve, model, questions, stores):
    results = []
    for number, question in enumerate(questions, start=1):
        attempt = solve(question["question"], model, stores[0])
        correct, note = mark(question, attempt, stores)
        print(f"{number:>2}/{len(questions)}  {'ok   ' if correct else 'WRONG'}  {question['question']}"
              + (f"\n              {note}" if note else ""), flush=True)
        results.append({"id": question["id"], "group": question["group"], "question": question["question"],
                        "correct": correct, "note": note, "sql": attempt.sql, "declined": attempt.declined,
                        "asked": attempt.asked, "requests": attempt.requests, "tokens": attempt.tokens,
                        "seconds": attempt.seconds})
    return results


def report(results):
    reasons = Counter(r["note"] for r in results if not r["correct"])
    if reasons:
        print("\nWhy it lost marks")
        for reason, times in reasons.most_common():
            print(f"   {times:>2} x {reason}")
    count = len(results)
    print(f"\nPer question: {sum(r['requests'] for r in results) / count:.1f} requests, "
          f"{sum(r['tokens'] for r in results) / count:,.0f} tokens, "
          f"{sum(r['seconds'] for r in results) / count:.1f} seconds")


def score(results):
    return f"{sum(r['correct'] for r in results)}/{len(results)}"


def scoreboard(split):
    """Compare every exam taken so far."""
    print(f"\n{'SCOREBOARD':24}" + "".join(f"{title:>9}" for title in [*GROUPS, "TOTAL"]))
    for analyst in ANALYSTS:
        for model in MODELS:
            file = RESULTS / f"{analyst}_{model}_{split}.json"
            if file.exists():
                results = json.loads(file.read_text(encoding="utf-8"))
                scores = [score([r for r in results if r["group"] == group]) for group in GROUPS]
                print(f"{analyst + '  ' + model:24}" + "".join(f"{s:>9}" for s in [*scores, score(results)]))


def missed_by(analyst, model):
    file = RESULTS / f"{analyst}_{model}_dev.json"
    if not file.exists():
        raise SystemExit(f"{analyst} hasn't taken this exam yet. Run: python src/exam.py --analyst {analyst}")
    return {r["id"] for r in json.loads(file.read_text(encoding="utf-8")) if not r["correct"]}


def main():
    parser = argparse.ArgumentParser(description="Give the exam to an AI analyst and mark it.")
    parser.add_argument("--analyst", choices=ANALYSTS, default="baseline")
    parser.add_argument("--model", choices=MODELS, default="gpt-oss-120b")
    questions = parser.add_mutually_exclusive_group()
    questions.add_argument("--missed-by", choices=ANALYSTS, help="practise only on questions this analyst got wrong")
    questions.add_argument("--final", action="store_true", help="open the sealed holdout questions")
    options = parser.parse_args()

    split = "holdout" if options.final else "dev"
    questions, model = load_questions(split), Model(options.model)
    if options.missed_by:
        missed = missed_by(options.missed_by, options.model)
        questions = [question for question in questions if question["id"] in missed]
        if not questions:
            raise SystemExit(f"{options.missed_by} didn't miss any questions.")
    print(f"Building {len(SEEDS)} stores to mark on ...\n", flush=True)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            results = take_exam(ANALYSTS[options.analyst], model, questions, build_stores(folder))
    except LimitReached as stop:
        raise SystemExit(f"\n{stop} Your progress is saved. Run the same command later to carry on.")
    except ModelProblem as problem:
        raise SystemExit(f"\n{problem}")

    report(results)
    if options.missed_by:
        print(f"\nPRACTICE: {score(results)} of the questions that {options.missed_by} got wrong")
    else:
        RESULTS.mkdir(parents=True, exist_ok=True)
        (RESULTS / f"{options.analyst}_{options.model}_{split}.json").write_text(
            json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
        scoreboard(split)
    if model.allowance:
        print(f"\n{model.allowance}")


if __name__ == "__main__":
    main()
