from pathlib import Path

import pytest

import ablation
from benchmark import load_questions
from llm import Model, OnlySaved
from test_agent import Script, query

README = (Path(__file__).resolve().parent.parent / "README.md").read_text("utf-8")
QUESTIONS = {q["id"]: q for q in load_questions()}
MODELS = ["gpt-oss-20b", "gpt-oss-120b"]


def right(number):
    return query(QUESTIONS[number]["sql"])


def test_it_counts_what_each_part_adds(stores):
    script = Script(
        right("d01"),                                                                      # right at once
        query("SELECT SUM(amount) FROM payments WHERE method = 'cash'"), right("d33"),     # a wrong word
        query("SELECT COUNT(colour) FROM customers"), right("d18"),                        # an SQL error
    )
    count = ablation.study([QUESTIONS[number] for number in ("d01", "d33", "d18")], script, stores)
    assert count == {"first try": 1, "errors only": 2, "checker": 3, "wrong": 2, "gave an error": 1,
                     "noticed": 2, "fixed": 2, "false alarms": 0}


def test_doubting_a_right_answer_is_a_false_alarm(stores):
    clumsy = query("SELECT COUNT(*) FROM customers WHERE city = 'Hyderabad' OR LOWER(TRIM(city)) = 'hyderabad'")
    count = ablation.study([QUESTIONS["d22"]], Script(clumsy, clumsy), stores)
    assert (count["first try"], count["checker"], count["false alarms"], count["wrong"]) == (1, 1, 1, 0)


@pytest.fixture(scope="module", params=["dev", "holdout"])
def study(request, stores):
    questions = load_questions(request.param)
    return request.param, [ablation.study(questions, OnlySaved(Model(name, keep=False)), stores) for name in MODELS]


def test_the_replay_gives_the_same_score_as_the_exam(study):
    split, counts = study
    assert [count["checker"] for count in counts] == [ablation.saved_score("agent", name, split) for name in MODELS]


def test_the_readme_shows_the_measured_numbers(study):
    split, counts = study
    table = README.split(f"| Right answers out of {len(load_questions(split))} ")[1].split("\n\n")[0]
    for part, (small, big) in ablation.scores(MODELS, counts, split).items():
        if small != "-":      # this exam has been taken
            assert f"| {part} | {small} | {big} |" in table
    if split == "holdout":
        total = {name: sum(count[name] for count in counts) for name in counts[0]}
        for claim in ("got {wrong} first tries wrong, and only {gave an error} of those gave an SQL error",
                      "noticed {noticed} of the {wrong}, and the AI then fixed {fixed}",
                      "doubted {false alarms} right answers"):
            assert claim.format(**total) in README
