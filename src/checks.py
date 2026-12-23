"""Compare the words and dates in a query with the real data.

Cash on delivery is stored as COD, and Hyderabad is sometimes typed "HYDERABAD". A query that
uses the wrong word doesn't fail. It finds nothing and answers 0, which looks like a real answer.
Dates are just as risky: orders have a time too, so "up to 2026-11-30" misses the whole last day.

These messages go to an AI outside the company, so they only show category words such as 'COD'
or 'Fitness'. They never show names of customers or free text such as reviews.
"""
import logging
from functools import lru_cache

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from safe_sql import TABLES, QueryError, run_query

logging.getLogger("sqlglot").setLevel(logging.CRITICAL)      # no warnings about queries it can't read

MOST_VALUES = 50       # a column with more different values than this isn't a list of categories,
LONGEST_VALUE = 30     # and neither is one with longer values than this


def run_and_check(sql, db_path, max_rows=1000):
    """Run a query and look for signs that its answer is wrong. Returns (result, problems).

    The result is None if the query failed.
    """
    problems = check_query(sql, db_path)
    try:
        result = run_query(sql, max_rows=max_rows, db_path=db_path)
    except QueryError as error:
        return None, [f"It failed: {error}", *problems]
    if not problems and all(value in (None, 0) for row in result.rows for value in row):
        problems = ["It found nothing: no rows, or only empty values and zeros."]
    return result, problems


def check_query(sql, db_path):
    """Return a list of problems, worded so that the AI can act on them."""
    problems = []
    try:
        for part in traverse_scope(sqlglot.parse_one(sql, dialect="sqlite")):      # the query and each query inside it
            for expression, sign, word in comparisons(part):
                if table := use_real_column(expression, part, db_path):
                    problems.append(check_comparison(table, expression, sign, word, db_path))
            for expression in groups(part, db_path):
                if table := use_real_column(expression, part, db_path):
                    problems.append(check_group(table, expression, db_path))
            for expression, sign, day in day_limits(part):
                if table := use_real_column(expression, part, db_path):
                    problems.append(check_day(table, expression, sign, day, db_path))
    except (sqlglot.errors.SqlglotError, QueryError):
        pass      # some part can't be checked on its own, and running the query will show if it's wrong
    return list(dict.fromkeys(problem for problem in problems if problem))


# Step 1: find the places in the query that depend on how words and dates are written.

def comparisons(part):
    """Yield (expression, sign, word) wherever the query compares something with a fixed word or number."""
    for test in part.find_all(exp.EQ, exp.NEQ, exp.Like, exp.In):
        sides = [(test.this, word) for word in test.expressions]
        if not isinstance(test, exp.In):
            sides = [(test.this, test.expression), (test.expression, test.this)]
        for expression, word in sides:
            if not word.find(exp.Column, exp.Select) and word.name.strip():
                yield expression.copy(), "LIKE" if isinstance(test, exp.Like) else "=", word


def groups(part, db_path):
    """Yield every expression that decides which rows are counted together."""
    select = part.expression
    if not isinstance(select, exp.Select):
        return
    new_names = {column.alias: column for column in select.selects if column.alias}
    group = select.args.get("group")
    lists = [group.expressions if group else [], select.selects if select.args.get("distinct") else []]
    lists += [distinct.expressions for distinct in part.find_all(exp.Distinct)]
    for expressions in lists:
        if any(column.name.endswith("_id") for column in expressions):
            continue      # one row per customer or product, whatever else is listed
        for column in expressions:
            if column.is_int and 0 < int(column.name) <= len(select.selects):      # GROUP BY 1
                column = select.selects[int(column.name) - 1]
            elif isinstance(column, exp.Column) and column.name in new_names:
                if not origin(column.name, column.table, part, db_path)[0]:      # SQLite prefers a real column
                    column = new_names[column.name]
            yield column.unalias().copy()


def day_limits(part):
    """Yield (expression, sign, day) wherever the query says "up to" or "after" a fixed value."""
    for test in part.find_all(exp.LTE, exp.GT, exp.Between):
        sign, day = (">" if isinstance(test, exp.GT) else "<="), test.args.get("high") or test.expression
        if not day.find(exp.Column, exp.Select):
            yield test.this.copy(), sign, day


# Step 2: find out which table each of them reads.

def use_real_column(expression, part, db_path):
    """Return the store table that an expression reads, and use that table's own column name in it.

    Returns None if the expression doesn't read exactly one column of one table.
    """
    columns = [expression] if isinstance(expression, exp.Column) else list(expression.find_all(exp.Column))
    if len(columns) != 1 or expression.find(exp.AggFunc, exp.Window, exp.Select):
        return None
    table, name = origin(columns[0].name, columns[0].table, part, db_path)
    columns[0].set("this", exp.to_identifier(name))
    columns[0].set("table", None)
    return table


def origin(name, alias, part, db_path):
    """Follow a column back through the inner queries. Returns (table, column name), or (None, name)."""
    while part:
        for source_name, (_, source) in part.selected_sources.items():
            if alias and alias.lower() != source_name.lower():
                continue
            if isinstance(source, exp.Table):
                if source.name.lower() in TABLES and name.lower() in columns_of(source.name, db_path):
                    return source.name.lower(), name
                continue
            for made in source.expression.selects:      # the source is an inner query: look at what it selects
                if made.is_star:
                    table, real_name = origin(name, getattr(made, "table", None), source, db_path)
                    if table:
                        return table, real_name
                elif made.alias_or_name.lower() == name.lower():
                    column = made.unalias()
                    if isinstance(column, exp.Column):
                        return origin(column.name, column.table, source, db_path)
                    return None, name      # calculated, so it isn't in any table
        part = part.parent if part.is_subquery else None      # only these can see the query around them
    return None, name


@lru_cache
def columns_of(table, db_path):
    return [name.lower() for name in run_query(f"SELECT * FROM {table}", max_rows=0, db_path=db_path).columns]


# Step 3: ask the data.

def check_comparison(table, expression, sign, word, db_path):
    left = expression.sql("sqlite")
    exact = f"{left} {sign} {word.sql('sqlite')}"
    tidy = f"{tidied(expression)} {sign} {tidied(word)}"

    def count(condition):
        return run_query(f"SELECT COUNT(*) FROM {table} WHERE {condition}", db_path=db_path).rows[0][0]

    exact_count = count(exact)
    if "%" not in word.name and count(tidy) > exact_count:
        others = run_query(f"SELECT DISTINCT {left} FROM {table} WHERE {tidy} AND NOT ({exact}) ORDER BY 1",
                           db_path=db_path).rows
        return (f"{exact} misses rows of {table} where it is written as {in_quotes(other for other, in others[:3])}. "
                f"Use {tidy}.")
    if exact_count == 0:
        plain = unwrapped(expression)
        place = f"{table}.{plain.name}" if isinstance(plain, exp.Column) else f"{plain.sql('sqlite')} in {table}"
        problem = f"{place} is never {'like ' if sign == 'LIKE' else ''}{tidied(word)}."
        words, untidy = categories(table, expression.find(exp.Column).name, db_path)
        if words:
            problem += f" Its values are {in_quotes(words)}."
        if untidy:
            problem += f" Some are written with other capitals or extra spaces, so use {tidied(expression)}."
        if places := columns_with(word.name.strip("% ").lower(), db_path):
            problem += f" But {' and '.join(places)} does have it."
        return problem


def check_group(table, expression, db_path):
    left, tidy = expression.sql("sqlite"), tidied(expression)
    different, really = run_query(f"SELECT COUNT(DISTINCT {left}), COUNT(DISTINCT {tidy}) FROM {table}",
                                  db_path=db_path).rows[0]
    if really < different:
        return (f"{left} in {table} has {different} different values, but only {really} if you ignore capitals and "
                f"extra spaces. Write {tidy} in the GROUP BY or DISTINCT itself.")


def check_day(table, expression, sign, day, db_path):
    left, day = expression.sql("sqlite"), day.sql("sqlite")
    rows, next_day = run_query(f"SELECT COUNT(*), DATE({day}, '+1 day') FROM {table} WHERE LENGTH({day}) = 10 "
                               f"AND LENGTH({left}) > 10 AND SUBSTR({left}, 1, 10) = {day}", db_path=db_path).rows[0]
    if rows and next_day:
        return (f"{left} also has the time, so {left} {sign} {day} {'leaves out' if sign == '<=' else 'includes'} "
                f"the {rows} rows of {table} from that day. Use {left} {'<' if sign == '<=' else '>='} '{next_day}'.")


def columns_with(word, db_path):
    """List every column that has this word."""
    word = exp.Literal.string(word).sql("sqlite")
    looks = [f"SELECT '{table}.{column}' WHERE EXISTS (SELECT 1 FROM {table} WHERE LOWER(TRIM({column})) = {word})"
             for table in sorted(TABLES) for column in columns_of(table, db_path) if not column.endswith("_id")]
    return [place for place, in run_query(" UNION ALL ".join(looks), db_path=db_path).rows]


def categories(table, column, db_path):
    """Return the different words in a column, and whether some are written in more than one way."""
    rows = run_query(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL "
                     f"GROUP BY {column} ORDER BY COUNT(*) DESC, {column}",
                     max_rows=MOST_VALUES + 1, db_path=db_path).rows
    words = [word for word, in rows]
    if len(words) > MOST_VALUES or any(not isinstance(word, str) or len(word) > LONGEST_VALUE for word in words):
        return [], False
    spellings = {}
    for word in words:
        spellings.setdefault(word.strip().lower(), word)      # the most common spelling comes first
    return list(spellings.values()), len(spellings) < len(words)


def tidied(expression):
    """SQL for the same text without capitals and extra spaces."""
    expression = unwrapped(expression)
    if isinstance(expression, exp.Literal):
        return exp.Literal.string(expression.name.strip().lower()).sql("sqlite")
    return f"LOWER(TRIM({expression.sql('sqlite')}))"


def unwrapped(expression):
    while isinstance(expression, (exp.Lower, exp.Upper, exp.Trim, exp.Collate, exp.Paren)):
        expression = expression.this
    return expression


def in_quotes(words):
    return ", ".join(f"'{word}'" for word in words)
