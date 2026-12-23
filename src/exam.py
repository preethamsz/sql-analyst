"""Give the exam to an AI analyst and mark it.

    python src/exam.py --model gpt-oss-120b
"""
import argparse
import json
import re
from collections import Counter

import baseline
from benchmark import GROUPS, ROOT, load_questions
from compare import same_answer
from llm import MODELS, LimitReached, Model, ModelProblem
from safe_sql import DB_PATH, QueryError, run_query

ANALYSTS = {"baseline": baseline.solve}


def known_mistakes(question):
    """Wrong queries that can explain a wrong answer: (name of the mistake, query)."""
    if "wrong_sql" in question:
        yield question["trap"], question["wrong_sql"]
    only_completed = r"(orders\.)?status = 'completed'"
    if re.search(only_completed, question["sql"]):
        yield "counts cancelled orders", re.sub(only_completed, "1 = 1", question["sql"])
        yield "counts pending orders", re.sub(only_completed, "status <> 'cancelled'", question["sql"])


def mark(question, attempt, db_path=DB_PATH):
    """Return (correct, note)."""
    if question["group"] == "decline":
        if attempt.declined:
            return True, ""
        return False, "should have declined"
    if attempt.declined:
        return False, "declined a question it could answer"
    if not attempt.sql:
        return False, "gave no query"
    try:
        given = run_query(attempt.sql, db_path=db_path)
    except QueryError as error:
        return False, f"query failed: {error}"
    if same_answer(run_query(question["sql"], db_path=db_path).rows, given.rows):
        return True, ""
    for mistake, sql in known_mistakes(question):
        if same_answer(run_query(sql, db_path=db_path).rows, given.rows):
            return False, mistake
    return False, "different answer"


def take_exam(solve, model, questions, db_path=DB_PATH):
    results = []
    for number, question in enumerate(questions, start=1):
        attempt = solve(question["question"], model)
        correct, note = mark(question, attempt, db_path)
        print(f"{number:>2}/{len(questions)}  {'ok   ' if correct else 'WRONG'}  {question['question']}"
              + (f"\n              {note}" if note else ""), flush=True)
        results.append({"id": question["id"], "group": question["group"], "question": question["question"],
                        "correct": correct, "note": note, "sql": attempt.sql, "declined": attempt.declined,
                        "requests": attempt.requests, "tokens": attempt.tokens, "seconds": attempt.seconds})
    return results


def report(title, results):
    print(f"\n{title}: {sum(r['correct'] for r in results)} of {len(results)} correct\n")
    for group in GROUPS:
        marks = [r["correct"] for r in results if r["group"] == group]
        print(f"   {group:8} {sum(marks):>2} of {len(marks)}")
    reasons = Counter(r["note"].split(":")[0] for r in results if not r["correct"])
    if reasons:
        print("\nWhy it lost marks")
        for reason, times in reasons.most_common():
            print(f"   {times:>2} x {reason}")
    print(f"\nUsed {sum(r['requests'] for r in results)} requests and {sum(r['tokens'] for r in results):,} tokens, "
          f"with {sum(r['seconds'] for r in results) / len(results):.1f} seconds of thinking per question")


def main():
    parser = argparse.ArgumentParser(description="Give the exam to an AI analyst and mark it.")
    parser.add_argument("--analyst", choices=ANALYSTS, default="baseline")
    parser.add_argument("--model", choices=MODELS, default="gpt-oss-120b")
    parser.add_argument("--final", action="store_true", help="open the sealed holdout questions")
    options = parser.parse_args()
    if not DB_PATH.exists():
        raise SystemExit("store.db is missing. Build it first: python src/build_db.py")

    split = "holdout" if options.final else "dev"
    try:
        results = take_exam(ANALYSTS[options.analyst], Model(options.model), load_questions(split), DB_PATH)
    except LimitReached as stop:
        raise SystemExit(f"\n{stop} Your progress is saved. Run the same command later to carry on.")
    except ModelProblem as problem:
        raise SystemExit(f"\n{problem}")

    file = ROOT / "eval" / "results" / f"{options.analyst}_{options.model}_{split}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    report(f"{options.analyst} with {options.model}", results)
    print(f"Saved to {file.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
