"""Read order rows and apply the workbook, sheet and row rules in SPEC.md."""

from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

from param_dxf.models import Part, RowWarning, SheetResult, WorkbookResult
from param_dxf.types_registry import (
    AKP_TOP_TYPE,
    KNOWN_DIMENSION_LETTERS,
    detect_product_type,
    normalize_column_header,
    normalize_header,
)

HEADER_SCAN_ROWS = 10
_MARKING_HEADER = normalize_header("маркировка")
_MANUFACTURED_HEADER = normalize_header("изготовлено")
_MANUFACTURED_VALUES = {
    "true": True,
    "истина": True,
    "false": False,
    "ложь": False,
}


def is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def coerce_numeric(value: object) -> float | None:
    """Read a dimension as a number, leaving blank cells unset."""
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(
            f"boolean value where a dimension number was expected: {value!r}"
        )
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"non-numeric value {value!r}") from exc
    raise ValueError(f"non-numeric value {value!r}")


def find_header_row(ws: Worksheet) -> tuple[int | None, dict[int, str]]:
    """Find the first row with at least two known dimension headers (§2.2)."""
    last_row = min(HEADER_SCAN_ROWS, ws.max_row)
    for row_idx in range(1, last_row + 1):
        row_cells = next(ws.iter_rows(min_row=row_idx, max_row=row_idx))
        normalized = {
            col: normalize_column_header(cell.value)
            for col, cell in enumerate(row_cells)
            if not is_blank(cell.value)
        }
        dim_hits = sum(
            1 for text in normalized.values() if text in KNOWN_DIMENSION_LETTERS
        )
        if dim_hits >= 2:
            return row_idx, normalized
    return None, {}


def _akp_side(ws: Worksheet, header_row: int) -> str | None:
    if header_row <= 1:
        return None
    for row in ws.iter_rows(max_row=header_row - 1, values_only=True):
        values = [str(value).strip() for value in row if not is_blank(value)]
        if len(values) >= 2 and normalize_header(values[0]).split()[0] == "УЗЕЛ":
            return values[1]
    return None


def parse_sheet(ws: Worksheet) -> SheetResult:
    header_row, headers = find_header_row(ws)
    if header_row is None:
        return SheetResult(
            ws.title,
            product_type=None,
            error="no header row found in the first "
            f"{min(HEADER_SCAN_ROWS, ws.max_row)} rows (need >=2 known dimension columns)",
        )

    dimension_columns = {
        col: header
        for col, header in headers.items()
        if header in KNOWN_DIMENSION_LETTERS
    }
    dimensions_present = set(dimension_columns.values())
    product = detect_product_type(dimensions_present)
    if product is None:
        return SheetResult(
            ws.title,
            product_type=None,
            error=f"unrecognized column signature: {sorted(dimensions_present)}",
        )

    top = product.id == AKP_TOP_TYPE
    raw_side = _akp_side(ws, header_row)
    side = raw_side.casefold() if raw_side is not None else None
    allowed_sides = (None, "верхний") if top else ("правый", "левый")
    if side not in allowed_sides:
        expected = "'верхний' or no side" if top else "'правый' or 'левый'"
        return SheetResult(
            ws.title,
            product.id,
            error=f"АКП: expected {expected} in the Узел header (found {raw_side!r})",
        )
    if len(dimension_columns) != len(dimensions_present):
        return SheetResult(
            ws.title, product.id, error="АКП: duplicate dimension columns"
        )

    marking_columns = [
        col for col, header in headers.items() if header == _MARKING_HEADER
    ]
    manufactured_columns = [
        col for col, header in headers.items() if header == _MANUFACTURED_HEADER
    ]
    if len(manufactured_columns) > 1:
        return SheetResult(
            ws.title, product.id, error="duplicate 'изготовлено' columns"
        )

    first_row = header_row + 1
    if first_row <= ws.max_row:
        subheader = [
            "".join(normalize_header(value).split())
            for value in next(
                ws.iter_rows(min_row=first_row, max_row=first_row, values_only=True)
            )
            if not is_blank(value)
        ]
        if subheader == ["СТОЯК,ЭТАЖ"]:
            first_row += 1

    parts: list[Part] = []
    warnings: list[RowWarning] = []
    manufactured_skipped = 0
    for row_idx, row in enumerate(
        ws.iter_rows(min_row=first_row, values_only=True), first_row
    ):
        if all(is_blank(value) for value in row):
            break

        if manufactured_columns:
            raw_status = row[manufactured_columns[0]]
            status = raw_status
            if isinstance(raw_status, str):
                status = _MANUFACTURED_VALUES.get(raw_status.strip().casefold())
            if status is True:
                manufactured_skipped += 1
                continue
            if status is not False:
                warnings.append(
                    RowWarning(
                        row_idx,
                        "column 'изготовлено' requires TRUE, FALSE, ИСТИНА or ЛОЖЬ "
                        f"(got {raw_status!r}), row skipped",
                    )
                )
                continue

        dimensions: dict[str, float] = {}
        for col, key in dimension_columns.items():
            try:
                value = coerce_numeric(row[col])
            except ValueError as exc:
                return SheetResult(
                    ws.title,
                    product.id,
                    error=f"row {row_idx}, column {key}: {exc}",
                    manufactured_skipped=manufactured_skipped,
                )
            if value is not None:
                dimensions[key] = value

        missing = sorted(product.required_columns - dimensions.keys())
        if missing:
            warnings.append(
                RowWarning(
                    row_idx, f"missing required dimension(s) {missing}, row skipped"
                )
            )
            continue

        nonpositive = sorted(key for key, value in dimensions.items() if value <= 0)
        if nonpositive:
            warnings.append(
                RowWarning(
                    row_idx,
                    f"non-positive value for dimension(s) {nonpositive}, row skipped",
                )
            )
            continue

        marking = next(
            (
                str(row[col]).strip()
                for col in reversed(marking_columns)
                if not is_blank(row[col])
            ),
            None,
        )
        if marking is None:
            warnings.append(RowWarning(row_idx, "АКП: missing marking, row skipped"))
            continue

        parts.append(Part(row_idx, dimensions, raw_side or "верхний", marking))

    return SheetResult(
        ws.title,
        product.id,
        parts=parts,
        warnings=warnings,
        manufactured_skipped=manufactured_skipped,
    )


def parse_workbook(path: str | Path) -> WorkbookResult:
    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        if len(wb.sheetnames) != 1:
            return WorkbookResult(
                path=str(path),
                error=f"expected exactly one worksheet; found {len(wb.sheetnames)} sheet(s)",
            )
        if not wb.worksheets:
            return WorkbookResult(
                path=str(path), error="expected a worksheet, not a chart sheet"
            )
        return WorkbookResult(path=str(path), sheets=[parse_sheet(wb.worksheets[0])])
    finally:
        wb.close()
