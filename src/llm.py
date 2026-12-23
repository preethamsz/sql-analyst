"""Talk to AI models on Groq's free plan.

Every reply is saved, so asking the same thing twice costs nothing, and
anyone can repeat the exam without an API key.
"""
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from groq import APIConnectionError, APIStatusError, Groq, InternalServerError, RateLimitError

ROOT = Path(__file__).resolve().parent.parent
REPLIES = ROOT / "eval" / "replies"
MODELS = {
    "gpt-oss-120b": "openai/gpt-oss-120b",
    "gpt-oss-20b": "openai/gpt-oss-20b",
    "qwen3.8-27b": "qwen/qwen3.8-27b",
}
REQUESTS_PER_MINUTE = 10    # Groq's free limits for one model, December 2026
TOKENS_PER_MINUTE = 8000


class ModelProblem(Exception):
    """The model can't be used. The message is safe to show to the user."""


class LimitReached(ModelProblem):
    """Groq won't take more requests for now. Everything so far is saved."""


@dataclass
class Reply:
    text: str
    tokens: int
    seconds: float


def connect():
    load_dotenv(ROOT / ".env")
    if not os.getenv("GROQ_API_KEY"):
        raise ModelProblem("No API key found. Add a line GROQ_API_KEY=your_key to the .env file.")
    return Groq(max_retries=0, timeout=90)


class Model:
    def __init__(self, name, client=None, folder=REPLIES):
        self.name = name
        self.client = client
        self.file = folder / f"{name}.json"
        self.saved = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}
        self.next_request_at = 0
        self.allowance = ""      # how many more requests Groq allows, known after the first new request

    def ask(self, messages):
        """Return the model's reply, from the saved file if we have asked this before."""
        key = hashlib.sha256(json.dumps(messages).encode()).hexdigest()[:16]
        if key not in self.saved:
            reply = self.request(messages)
            self.saved[key] = {"asked": messages[-1]["content"], "text": reply.text,
                               "tokens": reply.tokens, "seconds": reply.seconds}
            self.save()
        saved = self.saved[key]
        return Reply(saved["text"], saved["tokens"], saved["seconds"])

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        unfinished = self.file.with_suffix(".tmp")      # stopping halfway can't damage the real file
        unfinished.write_text(json.dumps(self.saved, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
        unfinished.replace(self.file)

    def request(self, messages):
        self.client = self.client or connect()
        for _ in range(6):
            time.sleep(max(0, self.next_request_at - time.monotonic()))
            started = time.monotonic()
            try:
                answer = self.client.chat.completions.with_raw_response.create(
                    model=MODELS[self.name], messages=messages, temperature=0)
            except RateLimitError as error:
                wait = float(error.response.headers.get("retry-after", 30))
                if wait > 120:      # minutes, not seconds: the daily limit is used up
                    raise LimitReached(f"The daily limit for {self.name} is used up. "
                                       f"The next request comes back in {wait / 60:.0f} minutes.") from None
                self.next_request_at = time.monotonic() + wait + 1
            except (APIConnectionError, InternalServerError):
                self.next_request_at = time.monotonic() + 10
            except APIStatusError as error:      # a wrong key or an unknown model: trying again won't help
                raise ModelProblem(f"Groq refused the request: {error.message}") from None
            else:
                response = answer.parse()
                tokens = response.usage.total_tokens
                if left := answer.headers.get("x-ratelimit-remaining-requests"):
                    a_day = int(answer.headers.get("x-ratelimit-limit-requests", 100))
                    self.allowance = (f"Groq allows {left} more requests for {self.name} now, "
                                      f"and gives one back every {24 * 60 / a_day:.0f} minutes.")
                # Wait long enough to stay inside both per-minute limits.
                self.next_request_at = started + 60 * max(1 / REQUESTS_PER_MINUTE, tokens / TOKENS_PER_MINUTE)
                if text := response.choices[0].message.content:
                    return Reply(text, tokens, round(time.monotonic() - started, 2))
        raise LimitReached("Groq didn't answer after 6 tries.")
