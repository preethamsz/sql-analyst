"""What an AI analyst hands in for one question."""
import re
from dataclasses import dataclass


@dataclass
class Attempt:
    sql: str | None = None        # the query it wants to run
    declined: str | None = None   # or its reason for not answering
    requests: int = 0
    tokens: int = 0
    seconds: float = 0            # time spent waiting for the model


def read_reply(text):
    """Find the SQL or the DECLINE reason in a model's reply. Returns (sql, declined)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if refusal := re.match(r"\W*DECLINE\b\W*(.*)", text, flags=re.DOTALL | re.IGNORECASE):
        return None, refusal.group(1).strip() or "no reason given"
    if block := re.search(r"```(?:sqlite|sql)?\s*(.+?)```", text, flags=re.DOTALL | re.IGNORECASE):
        return block.group(1).strip(), None
    if re.match(r"(SELECT|WITH)\b", text, flags=re.IGNORECASE):
        return text, None
    if refusal := re.search(r"\bDECLINE\s*[:-]\s*(.+)", text, flags=re.DOTALL):
        return None, refusal.group(1).strip()
    return None, None
