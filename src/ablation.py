"""An ablation study: take parts of the agent away, and see how far the score drops.

    python src/ablation.py

It replays the saved replies from the exams, so it needs no API key and costs no requests.
"""
import argparse
import json
import tempfile

from agent import Tools, agent, begin
from benchmark import load_questions
from exam import RESULTS, build_stores, mark
from llm import MODELS, Model, OnlySaved


def replay(question, model, store):
    """Repeat the agent's work on one question. Returns each try: (attempt, problems, did the query run?)."""
    tries = []
    for update in agent.stream(begin(question["question"]), context=Tools(model, store), stream_mode="updates"):
        if "write" in update:
            tries.append((update["write"]["attempt"], [], True))
        else:
            found = update["check"]
            tries[-1] = (tries[-1][0], found["problems"], found["result"] is not None)
    return tries


def study(questions, model, stores):
    """Replay a whole exam, and count what would have happened without the checker."""
    count = dict.fromkeys(["first try", "errors only", "checker", "wrong", "gave an error", "noticed", "fixed",
                           "false alarms"], 0)
    for question in questions:
        tries = replay(question, model, stores[0])
        first, problems, ran = tries[0]
        # A simpler agent only tries again when the database reports an error.
        simple = next((attempt for attempt, _, ran in tries if ran), tries[-1][0])
        right, right_simple, right_final = (mark(question, attempt, stores)[0]
                                            for attempt in (first, simple, tries[-1][0]))
        count["first try"] += right
        count["errors only"] += right_simple
        count["checker"] += right_final
        count["wrong"] += not right
        count["gave an error"] += not right and not ran
        count["noticed"] += not right and bool(problems)
        count["fixed"] += not right and right_final
        count["false alarms"] += right and bool(problems)
    return count


def saved_score(analyst, model, split):
    file = RESULTS / f"{analyst}_{model}_{split}.json"
    return sum(r["correct"] for r in json.loads(file.read_text(encoding="utf-8"))) if file.exists() else "-"


def scores(models, counts, split):
    """The score after adding each part."""
    return {
        "Only the table design": [saved_score("baseline", name, split) for name in models],
        "With the definitions": [saved_score("rules", name, split) for name in models],
        "With another try after an SQL error": [count["errors only"] for count in counts],
        "With the checker": [count["checker"] for count in counts],
    }


def table(title, rows, columns):
    print(f"\n{title:44}" + "".join(f"{column:>14}" for column in columns))
    for name, values in rows.items():
        print(f"{name:44}" + "".join(f"{value:>14}" for value in values))


def main():
    parser = argparse.ArgumentParser(description="Show what each part of the agent adds to the score.")
    parser.add_argument("--final", action="store_true", help="use the sealed holdout questions, after their exam")
    final = parser.parse_args().final
    split = "holdout" if final else "dev"

    models = [name for name in MODELS if (RESULTS / f"agent_{name}_{split}.json").exists()]
    if not models:
        raise SystemExit("The agent hasn't taken this exam yet. Run: python src/exam.py --analyst agent"
                         + (" --final" if final else ""))
    questions = load_questions(split)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        stores = build_stores(folder)
        counts = [study(questions, OnlySaved(Model(name, keep=False)), stores) for name in models]

    table(f"RIGHT ANSWERS OUT OF {len(questions)}", scores(models, counts, split), models)
    table("THE AGENT'S FIRST TRIES", {
        "Right": [count["first try"] for count in counts],
        "Wrong": [count["wrong"] for count in counts],
        "   gave an SQL error": [count["gave an error"] for count in counts],
        "   noticed by the checker": [count["noticed"] for count in counts],
        "   fixed in the end": [count["fixed"] for count in counts],
        "Right, but the checker doubted them": [count["false alarms"] for count in counts],
    }, models)


if __name__ == "__main__":
    main()
