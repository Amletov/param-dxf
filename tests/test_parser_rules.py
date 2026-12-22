"""Header matching and row boundaries for АКП worksheets."""

import pytest
from openpyxl import Workbook

from param_dxf.parser import parse_sheet


def test_partial_dimension_signature_is_not_a_supported_type():
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.append(["маркировка", "A", "D", "E"])
    sheet.append(["Л2/1,9", 2009.5, 235, 230])

    result = parse_sheet(sheet)
    assert result.product_type is None
    assert result.error == "unrecognized column signature: ['D', 'А', 'Е']"
    assert result.parts == []


def test_one_dimension_column_is_not_enough_to_find_a_header():
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.append(["маркировка", "A"])
    sheet.append(["Л2/1,9", 2009.5])

    result = parse_sheet(sheet)
    assert result.error is not None
    assert "no header row found" in result.error


def test_mixed_alphabets_and_reordered_headers_still_match():
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Произвольное имя"
    sheet.append(["f", "маркировка", " Е ", "a", "D"])
    sheet.append(["317,5", "Л2/1,9", 230, 2009.5, 235])

    result = parse_sheet(sheet)
    assert result.error is None
    assert result.product_type == "akp_top"
    (part,) = result.parts
    assert part.dimensions == {"А": 2009.5, "D": 235.0, "Е": 230.0, "F": 317.5}


def test_first_empty_row_ends_the_table():
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.append(["маркировка", "A", "D", "E", "F"])
    sheet.append(["Л2/1,9", 2009.5, 235, 230, 317.5])
    sheet.append([None, " "])
    sheet.append(["Л3/2", "not read", 235, 230, 317.5])

    result = parse_sheet(sheet)
    assert result.error is None
    assert [part.row_number for part in result.parts] == [2]


@pytest.mark.parametrize(
    ("extra_headers", "error"),
    [
        (["а"], "АКП: duplicate dimension columns"),
        (["изготовлено", " ИЗГОТОВЛЕНО "], "duplicate 'изготовлено' columns"),
    ],
)
def test_duplicate_recognized_headers_are_rejected(extra_headers, error):
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.append(["маркировка", "A", "D", "E", "F", *extra_headers])

    result = parse_sheet(sheet)
    assert result.error == error
    assert result.parts == []
