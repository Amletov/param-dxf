"""Writes computed `otkos` flat-pattern area back into an output copy of the
workbook's "Площадь изделия" column (SPEC.md §4.3 — the column is a computed
field, not an input; the user asked for it to be filled in automatically
where possible). Never mutates the input file.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

from param_dxf.types_registry import normalize_header

AREA_COLUMN_HEADER = "Площадь изделия"
HEADER_SCAN_ROWS = 10
MM2_PER_M2 = 1_000_000.0


def find_area_column(ws: Worksheet) -> int | None:
    target = normalize_header(AREA_COLUMN_HEADER)
    last_row = min(HEADER_SCAN_ROWS, ws.max_row)
    for row in ws.iter_rows(min_row=1, max_row=last_row):
        for column, cell in enumerate(row, start=1):
            if cell.value is not None and normalize_header(cell.value) == target:
                return column
    return None


def write_areas(
    input_path: str | Path,
    output_path: str | Path,
    areas_by_sheet: dict[str, dict[int, float]],
) -> bool:
    """`areas_by_sheet`: sheet name -> {1-based row number: area in mm²}.

    Returns True if at least one value was written (i.e. the output file is
    worth keeping), False otherwise — callers can skip saving in that case.
    """
    wb = openpyxl.load_workbook(input_path)
    wrote_anything = False
    try:
        for sheet_name, areas_by_row in areas_by_sheet.items():
            if not areas_by_row or sheet_name not in wb.sheetnames:
                continue
            ws = wb[sheet_name]
            if not isinstance(ws, Worksheet):
                continue
            column = find_area_column(ws)
            if column is None:
                continue
            for row_number, area_mm2 in areas_by_row.items():
                ws.cell(
                    row=row_number, column=column, value=round(area_mm2 / MM2_PER_M2, 3)
                )
                wrote_anything = True

        if wrote_anything:
            output = Path(output_path)
            with TemporaryDirectory(
                prefix=".param-dxf-", dir=output.parent
            ) as directory:
                staged = Path(directory) / "areas.xlsx"
                wb.save(staged)
                staged.replace(output)
    finally:
        wb.close()
    return wrote_anything
