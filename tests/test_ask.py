import sys

import ask
from agent import Tools
from llm import Reply


def test_it_shows_every_step_and_the_answer(db_path, monkeypatch, capsys):
    replies = ["```sql\nSELECT COUNT(*) AS found FROM payments WHERE method = 'cash'\n```",
               "```sql\nSELECT SUM(amount) AS received FROM payments WHERE method = 'COD' AND status = 'success'\n```"]

    class PretendModel:
        allowance = "Groq allows 5 more requests."

        def __init__(self, name):
            pass

        def ask(self, messages):
            return Reply(replies.pop(0), tokens=1000, seconds=0.5)

    monkeypatch.setattr(ask, "Model", PretendModel)
    monkeypatch.setattr(ask, "Tools", lambda model: Tools(model, db_path))
    monkeypatch.setattr(ask, "DB_PATH", db_path)
    monkeypatch.setattr(sys, "argv", ["ask.py", "How much cash did we get on delivery?"])
    ask.main()
    screen = capsys.readouterr().out
    for step in ["1. WRITE", "2. CHECK: this isn't right yet", "payments.method is never 'cash'", "3. WRITE",
                 "4. CHECK: looks right", "ANSWER", "received", "3,221,280.00", "Groq allows 5 more"]:
        assert step in screen
        screen = screen[screen.index(step):]      # the next step has to come after this one
