from param_dxf.types_registry import (
    KNOWN_DIMENSION_LETTERS,
    PRODUCT_TYPES,
    detect_product_type,
    fold_homoglyphs,
    normalize_header,
)


def test_fold_homoglyphs_maps_latin_lookalikes_to_cyrillic():
    assert fold_homoglyphs("A") == "А"
    assert fold_homoglyphs("H") == "Н"
    assert fold_homoglyphs("B") == "В"
    assert fold_homoglyphs("D") == "D"


def test_normalize_header_trims_folds_and_uppercases():
    assert normalize_header(" a ") == "А"
    assert normalize_header("h") == "Н"
    assert normalize_header("Кол-во") == "КОЛ-ВО"


def test_known_dimension_letters_is_union_of_registry():
    expected = frozenset().union(*(pt.required_columns for pt in PRODUCT_TYPES))
    assert KNOWN_DIMENSION_LETTERS == expected
    assert expected == {"А", "В", "С", "D", "Е", "F", "F2", "ВЫСОТА ОКНА"}


def test_detect_product_type_exact_match():
    side_columns = {"А", "В", "С", "D", "Е", "F", "ВЫСОТА ОКНА"}
    side = detect_product_type(side_columns)
    revised_side = detect_product_type(side_columns | {"F2"})
    top = detect_product_type({"А", "D", "Е", "F"})
    assert side is not None and side.id == "akp"
    assert revised_side is not None and revised_side.id == "akp"
    assert top is not None and top.id == "akp_top"


def test_detect_product_type_rejects_subset_or_superset():
    assert detect_product_type({"А"}) is None
    assert detect_product_type({"А", "D", "Е"}) is None
    assert detect_product_type({"А", "D", "Е", "F", "F2"}) is None
    assert detect_product_type({"А", "В", "D", "Е", "F"}) is None
    assert detect_product_type(set()) is None
