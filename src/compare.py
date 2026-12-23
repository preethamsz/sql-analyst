"""Decide whether two query results give the same answer."""
import re
from itertools import permutations

NUMBER = re.compile(r"-?[\d,]*\.?\d+%?")


def clean(value):
    """Ignore differences that don't matter: capital letters, spaces, 5 against 5.0 or "5%"."""
    if isinstance(value, str):
        text = value.strip().casefold()
        return float(text.replace(",", "").rstrip("%")) if NUMBER.fullmatch(text) else text
    if isinstance(value, (int, float)):
        return float(value)
    return value


def same_value(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 0.01
    return a == b


def same_rows(right, given):
    """True if every right row has its own partner among the given rows, in any order."""
    left_over = list(given)
    for row in right:
        partner = next((r for r in left_over if all(map(same_value, row, r))), None)
        if partner is None:
            return False
        left_over.remove(partner)
    return not left_over


def same_answer(right, given):
    """Compare two lists of rows.

    Row order, column order and extra columns are ignored. A missing row, an
    extra row or a wrong value is not.
    """
    if len(right) != len(given):
        return False
    if not right:
        return True
    right = [[clean(value) for value in row] for row in right]
    given = [[clean(value) for value in row] for row in given]
    return any(
        same_rows(right, [[row[column] for column in columns] for row in given])
        for columns in permutations(range(len(given[0])), len(right[0]))
    )
