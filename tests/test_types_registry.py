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
    assert fold_homoglyphs("K") == "К"  # otkos's corner-relief column (SPEC.md §4.3.1)
    assert fold_homoglyphs("L") == "L"  # no Cyrillic look-alike, left untouched
    assert fold_homoglyphs("J") == "J"  # otkos's insert-extent column, same reason


def test_normalize_header_trims_folds_and_uppercases():
    assert normalize_header(" a ") == "А"
    assert normalize_header("h") == "Н"
    assert normalize_header("Кол-во") == "КОЛ-ВО"


def test_known_dimension_letters_is_union_of_registry():
    expected = frozenset().union(*(pt.required_columns for pt in PRODUCT_TYPES))
    assert KNOWN_DIMENSION_LETTERS == expected
    assert {
        "А1", "В1", "В2", "L1", "L2", "L3", "К", "J",  # otkos (SPEC.md §4.3)
        "А", "Б", "В", "Г", "L",  # cassette_3 / cassette_4
        "С", "D", "Е", "F", "ВЫСОТА ОКНА",  # АКП (§4.5); А and В already listed
    } == expected


def test_detect_product_type_exact_match():
    assert detect_product_type({"А1", "В1", "В2", "L1", "L2", "L3", "К", "J"}).id == "otkos"
    assert detect_product_type({"А", "Б", "В", "L"}).id == "cassette_3"
    assert detect_product_type({"Г", "А", "Б", "В", "L"}).id == "cassette_4"


def test_detect_product_type_rejects_subset_or_superset():
    assert detect_product_type({"А"}) is None
    assert detect_product_type({"А1", "В1", "В2", "L1", "L2", "L3", "К"}) is None
    assert detect_product_type({"А", "Б", "В"}) is None
    assert detect_product_type(set()) is None
