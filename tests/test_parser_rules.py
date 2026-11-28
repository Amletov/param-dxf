"""Synthetic edge-case tests for the row/sheet-level rules in SPEC.md §2-§3, §8.

These build minimal in-memory workbooks with known, hand-picked values, so the
expected outcome is derived from the spec text, not from real order data.
Most use `cassette_3`'s signature (А, Б, В, L) as a convenient stand-in
whenever the rule under test isn't specific to any one product type — it used
to be `otkos`'s old (А, Н) signature, but that was replaced by a richer
8-column signature (SPEC.md §4.3), so a 2-column stand-in no longer exists.
Golden tests against the real fixtures live in test_parser_golden.py.
"""

from pathlib import Path

import openpyxl

from param_dxf.parser import parse_workbook


def _make_workbook(tmp_path: Path, rows: list[list[object]]) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    path = tmp_path / "sheet.xlsx"
    wb.save(path)
    return path


def _sheet(tmp_path, rows):
    path = _make_workbook(tmp_path, rows)
    return parse_workbook(path).sheets[0]


def test_unrecognized_column_signature_skips_sheet_not_workbook(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "Цвет", "Ширина", "Высота"],  # no known dimension letters
        [1, "чер", 100, 200],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.product_type is None
    assert sheet.error is not None
    assert sheet.parts == []


def test_fewer_than_two_dimension_columns_means_no_header_row(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "Б", "Цвет"],  # only one known dimension letter present
        [1, 40, "чер"],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.product_type is None
    assert "no header row" in sheet.error


def test_homoglyph_headers_still_match_a_signature(tmp_path):
    # Latin A/B standing in for Cyrillic А/В (cassette_3's signature).
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "A", "Б", "B", "L"],
        [1, 100, 40, 50, 300],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.product_type == "cassette_3"
    assert len(sheet.parts) == 1
    assert sheet.parts[0].dimensions == {"А": 100.0, "Б": 40.0, "В": 50.0, "L": 300.0}


def test_non_numeric_dimension_aborts_whole_sheet(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [1, 100, 40, 50, 300],
        [2, "oops", 40, 50, 300],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.product_type == "cassette_3"
    assert sheet.error is not None
    assert sheet.parts == []  # nothing generated, not even the earlier valid row


def test_zero_or_negative_dimension_skips_only_that_row(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [1, 100, 40, 50, 300],
        [2, 0, 40, 50, 300],
        [3, -5, 40, 50, 300],
        [4, 150, 40, 50, 300],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.error is None
    assert [p.row_number for p in sheet.parts] == [4, 7]
    assert len(sheet.warnings) == 2


def test_missing_required_dimension_with_nothing_to_inherit_skips_row(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [1, None, 40, 50, 300],  # А is non-inheriting; blank with nothing above -> missing
        [2, 100, 40, 50, 350],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.error is None
    assert [p.row_number for p in sheet.parts] == [5]
    assert len(sheet.warnings) == 1
    assert "missing required dimension" in sheet.warnings[0].message


def test_end_of_data_is_first_fully_blank_row_even_if_more_data_follows(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [1, 100, 40, 50, 300],
        [None, None, None, None, None],
        [2, 150, 40, 50, 350],
    ]
    sheet = _sheet(tmp_path, rows)
    assert [p.row_number for p in sheet.parts] == [4]


def test_otkos_l2_ne_l3_skips_only_that_row(tmp_path):
    # SPEC.md §4.3.1: no confirmed far-end geometry for a diverging L2/L3
    # pair, and no second sample is coming to derive one — v1 rejects it as
    # a row-level error rather than guessing at a diagonal.
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А1", "В1", "В2", "L1", "L2", "L3", "К", "J"],
        [1, 165, 205, 330, 1675, 2000, 2000, 40, 30],
        [2, 165, 205, 330, 1675, 2000, 1900, 40, 30],  # L2 != L3
        [3, 165, 205, 330, 1675, 2000, 2000, 40, 30],
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.error is None
    assert [p.row_number for p in sheet.parts] == [4, 6]
    assert len(sheet.warnings) == 1
    assert sheet.warnings[0].row_number == 5
    assert "L2" in sheet.warnings[0].message and "L3" in sheet.warnings[0].message


def test_qty_blank_defaults_to_one_and_does_not_inherit(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L", "Кол-во"],
        [1, 100, 40, 50, 300, 5],
        [2, 150, 40, 50, 350, None],
    ]
    sheet = _sheet(tmp_path, rows)
    qty_by_row = {p.row_number: p.qty for p in sheet.parts}
    assert qty_by_row == {4: 5, 5: 1}


def test_non_dimension_metadata_column_inherits_blank_from_above(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L", "Цвет"],
        [1, 100, 40, 50, 300, "чер"],
        [2, 150, 40, 50, 350, None],
    ]
    sheet = _sheet(tmp_path, rows)
    colors = [p.color for p in sheet.parts]
    assert colors == ["чер", "чер"]


def test_group_number_column_blank_with_nothing_above_stays_none(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [None, 100, 40, 50, 300],
        [None, 150, 40, 50, 350],
    ]
    sheet = _sheet(tmp_path, rows)
    assert [p.number for p in sheet.parts] == [None, None]
    # Blank-number rows still form their own sequential group.
    assert [p.position_in_group for p in sheet.parts] == [1, 2]


def test_cassette_4_blank_v_mid_sheet_inherits_across_number_change(tmp_path):
    rows = [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "Г", "А", "Б", "В", "L"],
        [1, 100, 290, 100, 100, 1420],  # group №=1, В filled
        [2, 100, 300, 100, None, 1710],  # group №=2 (number changed), В blank
    ]
    sheet = _sheet(tmp_path, rows)
    assert sheet.error is None
    assert sheet.warnings == []
    assert [p.row_number for p in sheet.parts] == [4, 5]
    assert sheet.parts[1].dimensions == {
        "Г": 100.0,
        "А": 300.0,
        "Б": 100.0,
        "В": 100.0,
        "L": 1710.0,
    }


def test_multiple_sheets_are_rejected_before_parsing_any_sheet(tmp_path):
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "good"
    for row in [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [1, 100, 40, 50, 300],
    ]:
        ws1.append(row)

    ws2 = wb.create_sheet("bad")
    for row in [
        [None, "№ Партии", None, 1],
        [None],
        ["№", "А", "Б", "В", "L"],
        [1, "garbage", 40, 50, 300],
    ]:
        ws2.append(row)

    path = tmp_path / "multi.xlsx"
    wb.save(path)
    result = parse_workbook(path)

    assert result.error == "expected exactly one worksheet; found 2 sheet(s)"
    assert result.sheets == []
