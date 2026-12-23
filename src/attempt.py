"""What an AI analyst hands in for one question."""
import re
from dataclasses import dataclass


@dataclass
class Attempt:
    sql: str | None = None        # the query it wants to run,
    declined: str | None = None   # or its reason for not answering,
    asked: str | None = None      # or a question for the user
    requests: int = 0
    tokens: int = 0
    seconds: float = 0            # time spent waiting for the model


def read_reply(text):
    """Turn a model's reply into an Attempt. It must hold SQL, DECLINE: or ASK:"""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if word := re.match(r"\W*(DECLINE|ASK)\b\W*(.*)", text, flags=re.DOTALL | re.IGNORECASE):
        return refuse_or_ask(*word.groups())
    if block := re.search(r"```(?:sqlite|sql)?\s*(.+?)```", text, flags=re.DOTALL | re.IGNORECASE):
        return Attempt(sql=block.group(1).strip())
    if re.match(r"(SELECT|WITH)\b", text, flags=re.IGNORECASE):
        return Attempt(sql=text)
    if word := re.search(r"\b(DECLINE|ASK)\s*:\s*(.+)", text, flags=re.DOTALL):
        return refuse_or_ask(*word.groups())
    return Attempt()


def refuse_or_ask(word, message):
    message = message.strip() or "no reason given"
    return Attempt(declined=message) if word.upper() == "DECLINE" else Attempt(asked=message)
