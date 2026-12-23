from compare import same_answer


def test_order_of_rows_and_columns_does_not_matter():
    assert same_answer([("Pune", 5), ("Delhi", 3)], [(3, "Delhi"), (5, "Pune")])


def test_capitals_spaces_and_rounding_do_not_matter():
    assert same_answer([("Pune", 8.85)], [("PUNE ", 8.853)])


def test_numbers_written_as_text_count_as_numbers():
    assert same_answer([(8.85, 100464.0)], [("8.85%", "100,464")])
    assert not same_answer([("2026-11",)], [("2026-10",)])


def test_extra_columns_are_allowed():
    assert same_answer([("Notebook",)], [("Notebook", 1350)])


def test_wrong_value_fails():
    assert not same_answer([(2573.06,)], [(1334.77,)])


def test_missing_and_extra_rows_fail():
    assert not same_answer([("Pune",), ("Delhi",)], [("Pune",)])
    assert not same_answer([("Pune",)], [("Pune",), ("Delhi",)])
    assert not same_answer([("Pune",)], [])


def test_repeated_rows_are_counted():
    assert not same_answer([("a",), ("a",), ("b",)], [("a",), ("b",), ("b",)])


def test_empty_value_is_not_zero():
    assert not same_answer([(0,)], [(None,)])


def test_missing_column_fails():
    assert not same_answer([("Neha", 784)], [("Neha",)])
