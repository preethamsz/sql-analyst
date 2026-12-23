"""Ask the agent a question and watch it work.

    python src/ask.py "How much money have we received from cash on delivery?"
"""
import argparse
import textwrap

from agent import Tools, agent, begin
from llm import MODELS, Model, ModelProblem
from safe_sql import DB_PATH


def show_table(result, most_rows=20):
    def text(value):
        return "-" if value is None else f"{value:,.2f}" if isinstance(value, float) else str(value)

    if not result.rows:
        return print("   No rows found.")
    lines = [result.columns] + [[text(value) for value in row] for row in result.rows[:most_rows]]
    widths = [max(map(len, column)) for column in zip(*lines)]
    lines.insert(1, ["-" * width for width in widths])
    for line in lines:
        print("   " + "  ".join(value.ljust(width) for value, width in zip(line, widths)).rstrip())
    if len(result.rows) > most_rows:
        print(f"   ... and {len(result.rows) - most_rows}{' or more' if result.cut_off else ''} more rows")


def main():
    parser = argparse.ArgumentParser(description="Ask the agent a question and watch it work.")
    parser.add_argument("question")
    parser.add_argument("--model", choices=MODELS, default="gpt-oss-120b")
    options = parser.parse_args()
    if not DB_PATH.exists():
        raise SystemExit("There is no store yet. Build it first: python src/build_db.py")

    model, state, number = Model(options.model), {}, 0
    try:
        for step in agent.stream(begin(options.question), context=Tools(model), stream_mode="updates"):
            for name, news in step.items():
                number += 1
                state |= news
                if name == "check":
                    print(f"\n{number}. CHECK: " + ("this isn't right yet" if state["problems"] else "looks right"))
                    for problem in state["problems"]:
                        print(textwrap.fill(problem, 110, initial_indent="   - ", subsequent_indent="     "))
                elif state["attempt"].sql:
                    print(f"\n{number}. WRITE a query\n" + textwrap.indent(state["attempt"].sql, "   "))
    except ModelProblem as problem:
        raise SystemExit(f"\n{problem}")

    attempt = state["attempt"]
    if attempt.declined:
        print(f"\nI CAN'T ANSWER THIS\n   {attempt.declined}")
    elif attempt.asked:
        print(f"\nI HAVE A QUESTION\n   {attempt.asked}")
    elif not state["result"]:
        print("\nI COULDN'T WRITE A QUERY THAT WORKS")
    else:
        print("\nANSWER" + (" (not certain, see the last check)" if state["problems"] else ""))
        show_table(state["result"])
    if model.allowance:
        print(f"\n{model.allowance}")


if __name__ == "__main__":
    main()
