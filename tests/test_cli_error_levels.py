"""CLI row, sheet and workbook error handling on valid АКП input."""

import openpyxl
import pytest

from param_dxf.cli import main


@pytest.mark.parametrize(
    ("dimension", "warning"),
    [
        (None, "missing required dimension(s) ['А']"),
        (0, "non-positive value for dimension(s) ['А']"),
        (-5, "non-positive value for dimension(s) ['А']"),
    ],
)
def test_row_error_skips_only_that_row(
    tmp_path, capsys, akp_workbook, captured_dwgs, dimension, warning
):
    book = openpyxl.load_workbook(akp_workbook)
    book.worksheets[0].append(["Л3/2", dimension, 1655, 302, 233, 230, 317.5, 1635])
    book.save(akp_workbook)
    book.close()

    output = tmp_path / "output"
    assert main([str(akp_workbook), "-o", str(output)]) == 0
    report = capsys.readouterr().out
    assert f"ROW WARNING (row 4): {warning}" in report
    assert "akp_r.dwg  (1 part instance(s))" in report
    assert list(output.iterdir()) == [output / "akp_r.dwg"]


def test_non_numeric_value_aborts_the_whole_sheet(tmp_path, capsys, akp_workbook):
    book = openpyxl.load_workbook(akp_workbook)
    book.worksheets[0].append(["Л3/2", "oops", 1655, 302, 233, 230, 317.5, 1635])
    book.save(akp_workbook)
    book.close()

    output = tmp_path / "output"
    assert main([str(akp_workbook), "-o", str(output)]) == 1
    assert (
        "SHEET SKIPPED — row 4, column А: non-numeric value" in capsys.readouterr().out
    )
    assert not output.exists()


@pytest.mark.parametrize("second_dimension", ["broken", 2009.5])
def test_multiple_sheets_are_rejected(tmp_path, capsys, akp_workbook, second_dimension):
    book = openpyxl.load_workbook(akp_workbook)
    second = book.create_sheet("Other")
    second.append(["маркировка", "A", "D", "E", "F"])
    second.append(["Л3/2", second_dimension, 235, 230, 317.5])
    book.save(akp_workbook)
    book.close()

    output = tmp_path / "output"
    assert main([str(akp_workbook), "-o", str(output)]) == 1
    report = capsys.readouterr().out
    assert "WORKBOOK ERROR: expected exactly one worksheet; found 2 sheet(s)" in report
    assert "Total: 0 DWG file(s) generated" in report
    assert not output.exists()
