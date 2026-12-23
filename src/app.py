"""The web app: ask a question and watch the agent write, check and fix its query.

    python src/app.py            then open http://localhost:8000
"""
import argparse
import json
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent import Tools, agent, begin
from build_db import save
from llm import MODELS, FirstAvailable, LimitReached, Model, ModelProblem, OnlySaved
from present import answer, changes, definitions, marks
from safe_sql import DB_PATH, run_query

WEB = Path(__file__).resolve().parent.parent / "web"
MODEL_ORDER = ["gpt-oss-20b", "gpt-oss-120b", "qwen3.8-27b"]
QUESTIONS_PER_HOUR = 20      # for one visitor, so that nobody can use up the free AI requests alone


@asynccontextmanager
async def prepare(app):
    if not DB_PATH.exists():
        save(DB_PATH)
    yield


app = FastAPI(title="SQL Analyst", lifespan=prepare, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=WEB), name="static")
models = FirstAvailable([Model(name, keep=False) for name in MODEL_ORDER])
visits = defaultdict(list)      # when each visitor asked a new question


class Earlier(BaseModel):
    question: str = Field(max_length=300)
    sql: str = Field(max_length=5000)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300)
    earlier: list[Earlier] = Field([], max_length=3)      # for follow-ups: what was asked before
    only_saved: bool = False      # opening the page must never use up an AI request


@app.get("/")
def page():
    # The browser may only load files from this server, so text from the database can never run as code.
    return FileResponse(WEB / "index.html", headers={"Content-Security-Policy": "default-src 'self'"})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/store")
def store():
    """What the store contains, for the bottom of the page."""
    tables = ["customers", "products", "orders", "payments", "shipments", "returns", "reviews"]
    counts = {table: run_query(f"SELECT COUNT(*) FROM {table}", db_path=DB_PATH).rows[0][0] for table in tables}
    return {"counts": counts, "definitions": definitions()}


@app.post("/ask")
def ask(new: Question, request: Request):
    """Answer a question. Each step is sent as one line of JSON, as soon as it happens."""
    start = begin(new.question.strip(), [(before.question, before.sql) for before in new.earlier])
    if new.only_saved:
        steps = work(start, OnlySaved(models))
    elif models.knows(start["messages"]) or may_ask(request.client.host):
        steps = work(start, models)
    else:
        steps = [{"step": "stopped", "text": f"You have asked {QUESTIONS_PER_HOUR} questions in the last hour, and "
                                             "this free demo stops there. The example questions still work."}]
    return StreamingResponse((json.dumps(step) + "\n" for step in steps), media_type="application/x-ndjson")


def may_ask(visitor):
    hour_ago = time.monotonic() - 3600
    visits[visitor] = [when for when in visits[visitor] if when > hour_ago]
    if len(visits[visitor]) >= QUESTIONS_PER_HOUR:
        return False
    visits[visitor].append(time.monotonic())
    return True


def work(start, model):
    """Run the agent and describe every step for the page."""
    sql, attempt, result, problems = None, None, None, []
    try:
        for step in agent.stream(start, context=Tools(model, DB_PATH), stream_mode="updates"):
            for name, news in step.items():
                if name == "write":
                    attempt = news["attempt"]
                    if attempt.sql:
                        yield {"step": "write", "sql": attempt.sql, "changes": changes(sql, attempt.sql) if sql else []}
                        sql = attempt.sql
                else:
                    result, problems = news["result"], news["problems"]
                    yield {"step": "check", "problems": [{"text": problem, "marks": marks(sql or "", problem)}
                                                         for problem in problems]}
    except LimitReached as limit:
        yield {"step": "stopped", "text": "All the free AI requests are used up for now. The next one comes back in "
                                          f"{limit.minutes} minutes. The example questions still work."}
    except ModelProblem as problem:
        yield {"step": "stopped", "text": str(problem)}
    else:
        if attempt.declined:
            yield {"step": "declined", "text": attempt.declined}
        elif attempt.asked:
            yield {"step": "asked", "text": attempt.asked}
        elif not result:
            yield {"step": "failed"}
        else:
            yield {"step": "answer", "sure": not problems, **answer(result)}


def main():
    parser = argparse.ArgumentParser(description="Start the web app.")
    parser.add_argument("--model", choices=MODELS, default=MODEL_ORDER[0], help="the AI model to try first")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    models.models.sort(key=lambda model: model.name != options.model)
    print(f"\nOpen http://localhost:{options.port} in your browser. Press Ctrl+C here to stop.\n")
    uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
