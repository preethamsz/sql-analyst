"""Talk to AI models on Groq's free plan.

Every reply is saved, so asking the same thing twice costs nothing, and
anyone can repeat the exam without an API key.
"""
import hashlib
import json
import os
import threading
import time
from collections import deque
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
MINUTE = 61                 # one extra second, because Groq's clock isn't exactly ours
TRIES = 12


class ModelProblem(Exception):
    """The model can't be used. The message is safe to show to the user."""


class LimitReached(ModelProblem):
    """Groq won't take more requests for now. Everything so far is saved."""

    def __init__(self, message, minutes=0):
        super().__init__(message)
        self.minutes = minutes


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
    def __init__(self, name, client=None, folder=REPLIES, keep=True):
        self.name = name
        self.client = client
        self.file = folder / f"{name}.json"
        self.keep = keep            # write new replies to the file, or only remember them until the program stops
        self.saved = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}
        self.last_minute = deque()  # (when, tokens) for each request in the last minute
        self.used_up_until = 0      # when the daily limit gives the next request back
        self.allowance = ""         # how many more requests Groq allows, known after the first new request
        self.one_at_a_time = threading.Lock()

    def knows(self, messages):
        return key_of(messages) in self.saved

    def ask(self, messages):
        """Return the model's reply, from the saved replies if we have asked this before."""
        key = key_of(messages)
        with self.one_at_a_time:
            if key not in self.saved:
                reply = self.request(messages)
                self.saved[key] = {"asked": messages[-1]["content"], "text": reply.text,
                                   "tokens": reply.tokens, "seconds": reply.seconds}
                if self.keep:
                    self.save()
        saved = self.saved[key]
        return Reply(saved["text"], saved["tokens"], saved["seconds"])

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        unfinished = self.file.with_suffix(".tmp")      # stopping halfway can't damage the real file
        unfinished.write_text(json.dumps(self.saved, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
        unfinished.replace(self.file)

    def request(self, messages):
        if time.monotonic() < self.used_up_until:
            raise self.limit_reached(self.used_up_until - time.monotonic())
        self.client = self.client or connect()
        for _ in range(TRIES):
            self.wait_for_room()
            started = time.monotonic()
            try:
                answer = self.client.chat.completions.with_raw_response.create(
                    model=MODELS[self.name], messages=messages, temperature=0)
            except RateLimitError as error:
                wait = float(error.response.headers.get("retry-after", 30))
                if wait > 120:      # minutes, not seconds: the daily limit is used up
                    self.used_up_until = time.monotonic() + wait
                    raise self.limit_reached(wait) from None
                time.sleep(wait + 1)
            except (APIConnectionError, InternalServerError):
                time.sleep(10)
            except APIStatusError as error:      # a wrong key or an unknown model: trying again won't help
                raise ModelProblem(f"Groq refused the request: {error.message}") from None
            else:
                response = answer.parse()
                tokens = response.usage.total_tokens
                self.last_minute.append((started, tokens))
                if left := answer.headers.get("x-ratelimit-remaining-requests"):
                    a_day = int(answer.headers.get("x-ratelimit-limit-requests", 100))
                    self.allowance = (f"Groq allows {left} more requests for {self.name} now, "
                                      f"and gives one back every {24 * 60 / a_day:.0f} minutes.")
                if text := response.choices[0].message.content:
                    return Reply(text, tokens, round(time.monotonic() - started, 2))
        raise LimitReached(f"Groq didn't answer after {TRIES} tries.")

    def wait_for_room(self):
        """Wait until one more request fits inside both per-minute limits."""
        while self.last_minute:
            oldest, _ = self.last_minute[0]
            if oldest <= time.monotonic() - MINUTE:
                self.last_minute.popleft()
                continue
            tokens = [tokens for _, tokens in self.last_minute]
            if len(tokens) < REQUESTS_PER_MINUTE and sum(tokens) + max(tokens) <= TOKENS_PER_MINUTE:
                return      # the next request is probably no longer than the longest one so far
            time.sleep(max(0.1, oldest + MINUTE - time.monotonic()))

    def limit_reached(self, wait):
        minutes = max(1, round(wait / 60))
        return LimitReached(f"The daily limit for {self.name} is used up. "
                            f"The next request comes back in {minutes} minutes.", minutes)


class FirstAvailable:
    """Several models that act as one. If a model has no requests left today, the next one takes over."""

    def __init__(self, models):
        self.models = models

    def knows(self, messages):
        return any(model.knows(messages) for model in self.models)

    def ask(self, messages):
        for model in self.models:
            if model.knows(messages):      # a saved reply is free, whichever model gave it
                return model.ask(messages)
        limits = []
        for model in self.models:
            try:
                return model.ask(messages)
            except LimitReached as limit:
                limits.append(limit)
        raise min(limits, key=lambda limit: limit.minutes)


class OnlySaved:
    """A model that can only repeat its saved replies, so using it never costs a request."""

    def __init__(self, model):
        self.model = model

    def ask(self, messages):
        if not self.model.knows(messages):
            raise ModelProblem("This question has no saved answer.")
        return self.model.ask(messages)


def key_of(messages):
    return hashlib.sha256(json.dumps(messages).encode()).hexdigest()[:16]
