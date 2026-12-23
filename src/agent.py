"""The agent: it writes a query, checks it against the real data, and fixes its own mistakes.

    write ----> check ----> finished
      ^           |
      +-----------+   something is wrong: tell the AI what, and let it try again

Only "write" uses the AI. "check" is ordinary code, so it's free, takes a few milliseconds
and always gives the same verdict.
"""
from dataclasses import dataclass
from operator import add
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from attempt import Attempt, read_reply
from baseline import SCHEMA
from checks import check_query
from llm import Model
from rules import RULES
from safe_sql import DB_PATH, QueryError, Result, run_query

MOST_REQUESTS = 4      # for one question

PROMPT = f"""You are the data analyst of an online store. You answer questions by writing SQLite queries.

{SCHEMA}
{RULES}
First find the columns that hold the facts the question needs. Then reply in one of these ways, with nothing else:

1. One SELECT query in a ```sql block.
2. DECLINE: and the reason, if a fact it needs isn't in any column, or if the question asks you to change data.
3. ASK: and your question, if all the facts are there but you can't tell what the question means.

If customers share a name, don't ask which one is meant. Show each of them with customer_id and city."""


class State(TypedDict, total=False):
    """What the agent knows while it works on one question. "add" means each step adds to what is there."""
    messages: Annotated[list, add]      # the conversation with the AI
    attempt: Attempt                    # its latest reply
    result: Result | None               # what its query found
    problems: list                      # what is wrong with the query, if anything
    requests: Annotated[int, add]
    tokens: Annotated[int, add]
    seconds: Annotated[float, add]


@dataclass
class Tools:
    """What the agent works with. This stays the same for the whole question."""
    model: Model
    db_path: Path = DB_PATH


def write(state: State, runtime: Runtime[Tools]):
    """Let the AI write a query, or a better one if the last query had problems."""
    reply = runtime.context.model.ask(state["messages"])
    attempt = read_reply(reply.text)
    said = f"```sql\n{attempt.sql}\n```" if attempt.sql else reply.text
    return {"messages": [{"role": "assistant", "content": said}], "attempt": attempt,
            "requests": 1, "tokens": reply.tokens, "seconds": reply.seconds}


def check(state: State, runtime: Runtime[Tools]):
    """Run the query and look for signs that its answer is wrong."""
    result, problems = find_problems(state["attempt"].sql, runtime.context.db_path)
    if result and set(problems) <= set(state.get("problems", [])):
        problems = []      # the query works, and the AI has heard these doubts before: it's sure
    return {"result": result, "problems": problems, "messages": [feedback(result, problems)] if problems else []}


def find_problems(sql, db_path):
    """Run a query and return (result, problems)."""
    if not sql:
        return None, ["It has no SQL query, no DECLINE: and no ASK:."]
    problems = check_query(sql, db_path)
    try:
        result = run_query(sql, db_path=db_path)
    except QueryError as error:
        return None, [f"It failed: {error}", *problems]
    if not problems and all(value in (None, 0) for row in result.rows for value in row):
        problems = ["It found nothing: no rows, or only empty values and zeros."]
    return result, problems


def feedback(result, problems):
    lines = ["Your reply has a problem:", *(f"- {problem}" for problem in problems), "", "Send a corrected query."]
    if result:
        lines.append("If you are sure that it is right, send the same query again.")
    return {"role": "user", "content": "\n".join(lines)}


def after_write(state: State):
    return END if state["attempt"].declined or state["attempt"].asked else "check"


def after_check(state: State):
    return "write" if state["problems"] and state["requests"] < MOST_REQUESTS else END


graph = StateGraph(State, context_schema=Tools)
graph.add_node(write)
graph.add_node(check)
graph.add_edge(START, "write")
graph.add_conditional_edges("write", after_write, ["check", END])
graph.add_conditional_edges("check", after_check, ["write", END])
agent = graph.compile()


def begin(question):
    return {"messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": question}]}


def solve(question, model, db_path=DB_PATH):
    """Take one exam question."""
    state = agent.invoke(begin(question), context=Tools(model, db_path))
    attempt = state["attempt"]
    attempt.requests, attempt.tokens, attempt.seconds = state["requests"], state["tokens"], state["seconds"]
    return attempt
