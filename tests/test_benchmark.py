"""Check the exam itself: a wrong answer key would make every score meaningless."""
from collections import Counter, defaultdict
from datetime import date

import pytest

from benchmark import GROUPS, load_questions
from compare import same_answer

QUESTIONS = load_questions()
WITH_SQL = [q for q in QUESTIONS if "sql" in q]
TRAPS = [q for q in QUESTIONS if q["group"] == "trap"]


def ids(questions):
    return [q["id"] for q in questions]


def test_exam_has_the_planned_shape():
    assert len(set(ids(QUESTIONS))) == 50
    assert Counter(q["split"] for q in QUESTIONS) == {"dev": 30, "holdout": 20}
    assert {q["group"] for q in QUESTIONS} == set(GROUPS)
    assert all(("sql" in q) != (q["group"] == "decline") for q in QUESTIONS)


@pytest.mark.parametrize("q", TRAPS, ids=ids(TRAPS))
def test_each_trap_catches_its_mistake(store, q):
    right = store.execute(q["sql"]).fetchall()
    wrong = store.execute(q["wrong_sql"]).fetchall()
    assert not same_answer(right, wrong)


# Every right answer, worked out again in plain Python without any SQL joins.

def rows(store, table):
    cursor = store.execute(f"SELECT * FROM {table}")
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


class Facts:
    def __init__(self, store):
        self.customers = {c["customer_id"]: c for c in rows(store, "customers")}
        self.products = {p["product_id"]: p for p in rows(store, "products")}
        self.orders = {o["order_id"]: o for o in rows(store, "orders")}
        self.items = rows(store, "order_items")
        self.payments = rows(store, "payments")
        self.shipments = rows(store, "shipments")
        self.returns = rows(store, "returns")
        self.reviews = rows(store, "reviews")
        self.done = {number for number, o in self.orders.items() if o["status"] == "completed"}
        self.sales = [i for i in self.items if i["order_id"] in self.done]

    def revenue(self, keep=lambda order: True):
        return sum(i["quantity"] * i["unit_price"] for i in self.sales if keep(self.orders[i["order_id"]]))

    def add_up(self, items, key, value):
        totals = defaultdict(float)
        for item in items:
            totals[key(item)] += value(item)
        return totals

    def category(self, item):
        return self.products[item["product_id"]]["category"]

    def customer(self, item):
        return self.orders[item["order_id"]]["customer_id"]

    def city(self, customer_id):
        return self.customers[customer_id]["city"].strip().title()

    def spent(self):
        return self.add_up(self.sales, self.customer, money)

    def months_of_2026(self):
        sales = [i for i in self.sales if self.orders[i["order_id"]]["ordered_at"][:4] == "2026"]
        return self.add_up(sales, lambda i: self.orders[i["order_id"]]["ordered_at"][:7], money)

    def buyers(self, year):
        return {self.orders[n]["customer_id"] for n in self.done if self.orders[n]["ordered_at"][:4] == year}

    def delivery_days(self, shipment):
        ordered = date.fromisoformat(self.orders[shipment["order_id"]]["ordered_at"][:10])
        return (date.fromisoformat(shipment["delivered_on"]) - ordered).days


def money(item):
    return item["quantity"] * item["unit_price"]


def units(item):
    return item["quantity"]


def biggest(totals):
    return max(totals, key=totals.get)


def percent(part, whole):
    return round(100 * part / whole, 2)


def best_sellers(f):
    sold = f.add_up(f.sales, lambda i: i["product_id"], units)
    best = {}
    for product_id in sold:
        category = f.products[product_id]["category"]
        if category not in best or sold[product_id] > sold[best[category]]:
            best[category] = product_id
    return [(category, f.products[product_id]["name"]) for category, product_id in best.items()]


def top_five(f):
    sold = f.add_up(f.sales, lambda i: i["product_id"], units)
    return [(f.products[p]["name"],) for p in sorted(sold, key=sold.get, reverse=True)[:5]]


def running_total(f):
    answer, total = [], 0
    for month, revenue in sorted(f.months_of_2026().items()):
        total += revenue
        answer.append((month, revenue, total))
    return answer


def growth(f):
    before = f.revenue(lambda o: "2025-01" <= o["ordered_at"][:7] <= "2025-11")
    after = f.revenue(lambda o: "2026-01" <= o["ordered_at"][:7] <= "2026-11")
    return [(percent(after - before, before),)]


def net_revenue(f):
    price = {(i["order_id"], i["product_id"]): i["unit_price"] for i in f.items}
    return [(f.revenue() - sum(r["quantity"] * price[r["order_id"], r["product_id"]] for r in f.returns),)]


def first_time_buyers(f):
    first = {}
    for number in f.done:
        order = f.orders[number]
        first[order["customer_id"]] = min(order["ordered_at"], first.get(order["customer_id"], "9"))
    return [(sum(day >= "2026" for day in first.values()),)]


def biggest_customer(f):
    spent = f.spent()
    top = biggest(spent)
    return [(top, f.customers[top]["name"], spent[top])]


def slowest_city(f):
    days = defaultdict(list)
    for s in f.shipments:
        if s["delivered_on"]:
            days[f.city(f.orders[s["order_id"]]["customer_id"])].append(f.delivery_days(s))
    return [(max(days, key=lambda city: sum(days[city]) / len(days[city])),)]


def return_rates(f):
    sold, returned = f.add_up(f.sales, f.category, units), f.add_up(f.returns, f.category, units)
    return [(category, percent(returned[category], sold[category])) for category in sold]


def top_hundred_share(f):
    spent = sorted(f.spent().values(), reverse=True)
    return [(percent(sum(spent[:100]), sum(spent)),)]


def reviews_per_book(f):
    counts = Counter(r["product_id"] for r in f.reviews)
    return [(p["name"], counts[p["product_id"]]) for p in f.products.values() if p["category"] == "Books"]


def most_orders(f):
    return Counter(o["customer_id"] for o in f.orders.values()).most_common(1)


ANSWERS = {
    "d01": lambda f: [(len(f.customers),)],
    "d02": lambda f: [(max(f.products.values(), key=lambda p: p["price"])["name"],)],
    "d03": lambda f: [(sum(c["signup_date"][:4] == "2026" for c in f.customers.values()),)],
    "d04": lambda f: list(Counter(r["reason"] for r in f.returns).items()),
    "d05": lambda f: [(biggest(f.add_up(f.sales, f.category, money)),)],
    "d06": top_five,
    "d07": lambda f: [(sum(f.orders[s["order_id"]]["channel"] == "app" and s["delivered_on"] is not None
                           and f.delivery_days(s) > 7 for s in f.shipments),)],
    "d08": lambda f: [(biggest(f.months_of_2026()),)],
    "d09": best_sellers,
    "d10": growth,
    "d11": net_revenue,
    "d12": first_time_buyers,
    "d13": running_total,
    "d14": lambda f: [(f.revenue(),)],
    "d15": lambda f: [(f.revenue(lambda o: o["ordered_at"][:4] == "2025"),)],
    "d16": lambda f: [(sum(money(i) for i in f.sales if f.products[i["product_id"]]["name"] == "Headphones"),)],
    "d17": lambda f: [(f.revenue(lambda o, failed={p["order_id"] for p in f.payments if p["status"] == "failed"}:
                                 o["order_id"] in failed),)],
    "d18": lambda f: [(len(f.customers.keys() - {o["customer_id"] for o in f.orders.values()}),)],
    "d19": lambda f: [(f.revenue(lambda o: o["ordered_at"][:7] == "2026-11"),)],
    "d20": lambda f: [(percent(sum(o["status"] == "cancelled" for o in f.orders.values()), len(f.orders)),)],
    "d21": biggest_customer,
    "d22": lambda f: [(sum(f.city(c) == "Hyderabad" for c in f.customers),)],
    "d23": lambda f: [(len(f.customers.keys() - {c["referred_by"] for c in f.customers.values()}),)],
    "d24": lambda f: [(sum(s["delivered_on"] is None for s in f.shipments),)],
    "d25": lambda f: [(round(f.revenue() / len(f.done), 2),)],
    "h01": lambda f: list(Counter(o["channel"] for o in f.orders.values()).items()),
    "h02": lambda f: [(sum(p["method"] == "UPI" and p["status"] == "failed" for p in f.payments),)],
    "h03": lambda f: [(round(sum(r["rating"] for r in f.reviews) / len(f.reviews), 2),)],
    "h04": slowest_city,
    "h05": lambda f: [(f.products[p]["name"],) for p in f.products.keys() - {i["product_id"] for i in f.items}],
    "h06": lambda f: [(len({f.orders[n]["customer_id"] for n in f.done
                            if f.orders[n]["ordered_at"] >= "2026-09-02"}),)],
    "h07": return_rates,
    "h08": top_hundred_share,
    "h09": lambda f: [(len(f.buyers("2025") - f.buyers("2026")),)],
    "h10": lambda f: [(sum(n >= 2 for n in Counter(f.orders[o]["customer_id"] for o in f.done).values()),)],
    "h11": lambda f: [(f.revenue(lambda o, returned={r["order_id"] for r in f.returns}: o["order_id"] in returned),)],
    "h12": reviews_per_book,
    "h13": lambda f: [(sum("2026-01" <= o["ordered_at"][:7] <= "2026-03" for o in f.orders.values()),)],
    "h14": lambda f: [(percent(sum(r["rating"] == 5 for r in f.reviews), len(f.reviews)),)],
    "h15": most_orders,
    "h16": lambda f: list(f.add_up(f.sales, lambda i: f.city(f.customer(i)), money).items()),
    "h17": lambda f: [(round(sum(map(units, f.sales)) / len(f.done), 2),)],
}


@pytest.fixture(scope="module")
def facts(store):
    return Facts(store)


@pytest.mark.parametrize("q", WITH_SQL, ids=ids(WITH_SQL))
def test_right_answer_agrees_with_plain_python(store, facts, q):
    assert same_answer(store.execute(q["sql"]).fetchall(), ANSWERS[q["id"]](facts))
