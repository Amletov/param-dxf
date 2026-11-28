"""SPEC.md §8 error-level tests (row/sheet/book), against synthetic xlsx
workbooks built in `tmp_path` with openpyxl — the three real sample files
in tests/fixtures/ are never touched or modified.

Layout mirrors the real fixtures closely enough for the parser's header/meta
detection to work: row 1 col B = "№ Партии" label, col D = batch value; row
3 = header row with the dimension-column names the parser scans for.
"""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from param_dxf.cli import main


def _new_workbook(sheet_name: str = "Sheet1"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    return wb, ws


def _set_batch(ws, batch: object) -> None:
    ws.cell(row=1, column=2, value="№ Партии")
    ws.cell(row=1, column=4, value=batch)


def _set_cassette3_header(ws, header_row: int = 3) -> None:
    ws.cell(row=header_row, column=6, value="А")
    ws.cell(row=header_row, column=7, value="Б")
    ws.cell(row=header_row, column=8, value="В")
    ws.cell(row=header_row, column=9, value="L")


def _set_cassette3_row(ws, row: int, а=None, б=None, в=None, length=None) -> None:
    ws.cell(row=row, column=6, value=а)
    ws.cell(row=row, column=7, value=б)
    ws.cell(row=row, column=8, value=в)
    ws.cell(row=row, column=9, value=length)


def test_row_level_missing_dimension_skips_only_that_row(
    tmp_path: Path, capsys, captured_dwgs
) -> None:
    wb, ws = _new_workbook()
    _set_batch(ws, 501)
    _set_cassette3_header(ws)
    _set_cassette3_row(ws, 4, а=300, б=40, в=50, length=1000)  # valid
    _set_cassette3_row(
        ws, 5, а=None, б=40, в=50, length=900
    )  # А missing, non-inheritable
    xlsx_path = tmp_path / "row_level.xlsx"
    wb.save(xlsx_path)

    out_dir = tmp_path / "out"
    exit_code = main([str(xlsx_path), "-o", str(out_dir)])
    report = capsys.readouterr().out

    assert exit_code == 0  # one row still generated, no sheet-level error
    assert "ROW WARNING (row 5): missing required dimension(s) ['А']" in report
    assert "row_level_approx.dwg  (1 part instance(s))" in report
    assert list(out_dir.iterdir()) == [out_dir / "row_level_approx.dwg"]


def test_row_level_nonpositive_dimension_skips_only_that_row(
    tmp_path: Path, capsys, captured_dwgs
) -> None:
    wb, ws = _new_workbook()
    _set_batch(ws, 502)
    _set_cassette3_header(ws)
    _set_cassette3_row(ws, 4, а=300, б=40, в=50, length=1000)  # valid
    _set_cassette3_row(ws, 5, а=310, б=0, в=50, length=900)  # Б=0, always an error (§8)
    xlsx_path = tmp_path / "row_level_zero.xlsx"
    wb.save(xlsx_path)

    out_dir = tmp_path / "out"
    exit_code = main([str(xlsx_path), "-o", str(out_dir)])
    report = capsys.readouterr().out

    assert exit_code == 0
    assert "ROW WARNING (row 5): non-positive value for dimension(s) ['Б']" in report
    assert list(out_dir.iterdir()) == [out_dir / "row_level_zero_approx.dwg"]


def test_sheet_level_non_numeric_value_aborts_whole_sheet(
    tmp_path: Path, capsys
) -> None:
    wb, ws = _new_workbook()
    _set_batch(ws, 503)
    _set_cassette3_header(ws)
    _set_cassette3_row(ws, 4, а=300, б=40, в=50, length=1000)  # would-be-valid row...
    _set_cassette3_row(
        ws, 5, а="oops", б=40, в=50, length=900
    )  # ...but corrupted below it
    xlsx_path = tmp_path / "sheet_level_corrupt.xlsx"
    wb.save(xlsx_path)

    out_dir = tmp_path / "out"
    exit_code = main([str(xlsx_path), "-o", str(out_dir)])
    report = capsys.readouterr().out

    assert exit_code == 1  # nothing generated + a fatal sheet error
    assert "SHEET SKIPPED — row 5, column А: non-numeric value" in report
    # Whole sheet aborts: even the earlier, individually-valid row 4 produces nothing.
    assert not out_dir.exists()


def test_sheet_level_unrecognized_signature_skips_sheet(tmp_path: Path, capsys) -> None:
    wb, ws = _new_workbook()
    _set_batch(ws, 504)
    # "А" + "Б" alone doesn't match any registered product-type signature.
    ws.cell(row=3, column=6, value="А")
    ws.cell(row=3, column=7, value="Б")
    ws.cell(row=4, column=6, value=300)
    ws.cell(row=4, column=7, value=40)
    xlsx_path = tmp_path / "sheet_level_unknown.xlsx"
    wb.save(xlsx_path)

    out_dir = tmp_path / "out"
    exit_code = main([str(xlsx_path), "-o", str(out_dir)])
    report = capsys.readouterr().out

    assert exit_code == 1
    assert "SHEET SKIPPED — unrecognized column signature: ['А', 'Б']" in report
    assert not out_dir.exists()


@pytest.mark.parametrize("second_dimension", ["broken", 320])
def test_book_level_multiple_sheets_are_rejected(
    tmp_path: Path, capsys, second_dimension
) -> None:
    wb, good = _new_workbook(sheet_name="Good")
    _set_batch(good, 505)
    _set_cassette3_header(good)
    _set_cassette3_row(good, 4, а=300, б=40, в=50, length=1000)
    _set_cassette3_row(good, 5, а=310, б=40, в=50, length=1100)

    bad = wb.create_sheet("Bad")
    _set_batch(bad, 506)
    _set_cassette3_header(bad)
    _set_cassette3_row(bad, 4, а=second_dimension, б=40, в=50, length=1000)

    xlsx_path = tmp_path / "book_level.xlsx"
    wb.save(xlsx_path)

    out_dir = tmp_path / "out"
    exit_code = main([str(xlsx_path), "-o", str(out_dir)])
    report = capsys.readouterr().out

    assert exit_code == 1
    assert "WORKBOOK ERROR: expected exactly one worksheet; found 2 sheet(s)" in report
    assert "Total: 0 DWG file(s) generated" in report
    assert not out_dir.exists()
