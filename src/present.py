"""Prepare the agent's work for the web page: what to circle, what to highlight and which chart to draw.

Every number on the page comes straight from the database. The AI never writes or repeats one.
"""
import difflib
import re

from rules import RULES

MOST_BARS = 15


def marks(sql, problem):
    """Find the words in a query that a problem is about. Returns a list of (start, end)."""
    first_sentence = problem.split(". ")[0]
    words = [re.escape(word) for word in re.findall(r"'([^']+)'", first_sentence)][:1]
    if " different values" in problem:                      # the problem is a column, not a word
        words = [r"(?:\w+\.)?\b" + re.escape(problem.split(" in ")[0]) + r"\b"]
    if missing := re.search(r"no such (?:column|table|function): ([\w.]+)", problem):
        words = [r"\b" + re.escape(missing.group(1)) + r"\b"]
    return [found.span() for word in words for found in re.finditer(f"'{word}'|{word}", sql, re.IGNORECASE)]


def changes(before, after):
    """Find what is new in a corrected query. Returns a list of (start, end)."""
    pieces = re.compile(r"'[^']*'|\w+|[^\w\s]")
    old, new = pieces.findall(before), list(pieces.finditer(after))
    compared = difflib.SequenceMatcher(None, old, [piece.group() for piece in new], autojunk=False)
    spans = []
    for change, _, _, first, last in compared.get_opcodes():
        if change in ("replace", "insert"):
            start, end = new[first].start(), new[last - 1].end()
            between = after[spans[-1][1]:start] if spans else ""
            if spans and len(between) <= 8 and "\n" not in between:
                start = spans.pop()[0]      # a few characters apart: one highlight is easier to read than two
            spans.append((start, end))
    return spans


def answer(result):
    """Describe a result: its columns, its rows, and the best way to show it."""
    columns = [{"title": title(name), "kind": kind(name, [row[place] for row in result.rows])}
               for place, name in enumerate(result.columns)]
    return {"columns": columns, "rows": result.rows, "more": result.cut_off, **chart(columns, result.rows)}


def title(name):
    return name.replace("_", " ").strip().capitalize() if re.fullmatch(r"\w+", name) else name


def kind(name, values):
    """Tell apart numbers to compare, numbers that are only names, dates and text."""
    values = [value for value in values if value is not None]
    if re.search(r"(^|_)id$|year", name, re.IGNORECASE):
        return "name"
    if values and all(isinstance(value, (int, float)) for value in values):
        return "number"
    if values and all(re.fullmatch(r"\d{4}(-\d\d){0,2}", str(value)) for value in values):
        return "date"
    return "text"


def chart(columns, rows):
    """Choose between a few big facts, bars, a line, or only the table."""
    if len(rows) == 1 and len(columns) <= 4 and all(len(str(value)) <= 30 for value in rows[0]):
        return {"show": "facts"}
    numbers = [place for place, column in enumerate(columns) if column["kind"] == "number"]
    labels = [place for place, column in enumerate(columns) if column["kind"] != "number"
              and len({row[place] for row in rows}) == len(rows) and all(row[place] is not None for row in rows)]
    if len(rows) < 2 or not numbers or not labels:
        return {"show": "table"}
    label = min(labels, key=lambda place: columns[place]["kind"] == "name")      # a word says more than an id
    values = [row[numbers[0]] for row in rows]
    if None in values or min(values) < 0:
        return {"show": "table"}
    if columns[label]["kind"] == "date":
        if len(rows) > 2 and len(numbers) == len(columns) - 1:      # with other words it's a list, not a trend
            return {"show": "line", "label": label, "value": numbers[0]}
        return {"show": "table"}
    if len(rows) <= MOST_BARS:
        return {"show": "bars", "label": label, "value": numbers[0]}
    return {"show": "table"}


def definitions():
    """The company's own definitions, one line each. The words between ** are the ones being defined."""
    return re.findall(r"^- (.+)$", RULES, re.MULTILINE)
