from build_db import build


def count(store, sql):
    return store.execute(sql).fetchone()[0]


def test_same_seed_builds_the_same_store(store):
    again = build()
    assert list(again.iterdump()) == list(store.iterdump())
    again.close()


def test_every_link_points_to_a_real_row(store):
    assert store.execute("PRAGMA foreign_key_check").fetchall() == []


def test_every_link_has_an_index(store):
    """Without them, correct queries can be too slow and lose marks."""
    for table, in store.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        links = {}
        for number, _, _, column, *_ in store.execute(f"PRAGMA foreign_key_list({table})"):
            links.setdefault(number, set()).add(column)
        indexes = [[column for _, _, column in store.execute(f"PRAGMA index_info({name})")]
                   for _, name, *_ in store.execute(f"PRAGMA index_list({table})").fetchall()]
        indexes.append([column[1] for column in store.execute(f"PRAGMA table_info({table})") if column[5]])
        for columns in links.values():
            assert any(set(index[:len(columns)]) == columns for index in indexes), (table, columns)


def test_nobody_orders_before_signing_up(store):
    assert count(store, """SELECT COUNT(*) FROM orders JOIN customers USING (customer_id)
                           WHERE date(ordered_at) < signup_date""") == 0


def test_every_completed_order_is_fully_paid(store):
    assert count(store, """
        SELECT COUNT(*) FROM orders WHERE status = 'completed'
        AND (SELECT SUM(quantity * unit_price) FROM order_items WHERE order_id = orders.order_id)
         IS NOT (SELECT SUM(amount) FROM payments WHERE order_id = orders.order_id AND status = 'success')""") == 0


def test_nobody_returns_more_than_they_bought(store):
    assert count(store, """SELECT COUNT(*) FROM returns JOIN order_items USING (order_id, product_id)
                           WHERE returns.quantity > order_items.quantity""") == 0
