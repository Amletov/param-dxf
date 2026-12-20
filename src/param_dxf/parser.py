"""XLSX order sheet -> normalized part list.

Implements SPEC.md §2-§3, §8: header/type detection, top-to-bottom column
inheritance, end-of-data detection, and the row/sheet/workbook-level error rules.
No geometry or CAD output here.
"""

from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

from param_dxf.area_writeback import find_area_column
from param_dxf.models import Part, RowWarning, SheetMeta, SheetResult, WorkbookResult
from param_dxf.types_registry import (
    AKP_TOP_TYPE,
    AKP_TYPES,
    KNOWN_DIMENSION_LETTERS,
    MANUFACTURED_FIELD,
    METADATA_COLUMN_ALIASES,
    QTY_FIELD,
    detect_product_type,
    normalize_column_header,
    normalize_header,
)

HEADER_SCAN_ROWS = 10
BATCH_META_SCAN_ROWS = 5
BATCH_META_LABELS = ("№ Партии", "Дата заявки", "ЛИТЕР")


def is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def coerce_numeric(value: object) -> float | None:
    """Blank -> None. Numeric or numeric-looking string -> float.

    Anything else raises ValueError: SPEC.md §8 treats a non-numeric value in
    a dimension cell as a sign of a corrupted source file, handled by the
    caller as a whole-sheet fatal error.
    """
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"boolean value where a dimension number was expected: {value!r}")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"non-numeric value {value!r}") from exc
    raise ValueError(f"non-numeric value {value!r}")


def find_header_row(ws: Worksheet) -> tuple[int | None, dict[int, str]]:
    """First row (within the first HEADER_SCAN_ROWS) with >=2 known dimension
    columns, per SPEC.md §2.2 step 1. Returns (row_number, {col: normalized_text})."""
    last_row = min(HEADER_SCAN_ROWS, ws.max_row)
    for row_idx in range(1, last_row + 1):
        row_cells = next(ws.iter_rows(min_row=row_idx, max_row=row_idx))
        normalized = {
            col: normalize_column_header(cell.value)
            for col, cell in enumerate(row_cells, start=1)
            if not is_blank(cell.value)
        }
        dim_hits = sum(1 for text in normalized.values() if text in KNOWN_DIMENSION_LETTERS)
        if dim_hits >= 2:
            return row_idx, normalized
    return None, {}


def build_column_roles(header_cells: dict[int, str]) -> dict[int, tuple[str, str]]:
    """col -> ("dim", letter) | ("meta", field_name). Unrecognized headers are dropped."""
    roles: dict[int, tuple[str, str]] = {}
    for col, text in header_cells.items():
        if text in KNOWN_DIMENSION_LETTERS:
            roles[col] = ("dim", text)
        elif text in METADATA_COLUMN_ALIASES:
            roles[col] = ("meta", METADATA_COLUMN_ALIASES[text])
    return roles


def extract_sheet_meta(ws: Worksheet) -> SheetMeta:
    """Batch-level metadata from rows 1-2: label cell -> first non-blank cell
    to its right in the same row (SPEC.md §2.2, §7)."""
    label_keys = {normalize_header(label) for label in BATCH_META_LABELS}
    wanted = {key: None for key in label_keys}
    scan_rows = min(BATCH_META_SCAN_ROWS, ws.max_row)
    for row in ws.iter_rows(min_row=1, max_row=scan_rows):
        for idx, cell in enumerate(row):
            if is_blank(cell.value):
                continue
            key = normalize_header(cell.value)
            if key in wanted and wanted[key] is None:
                for after in row[idx + 1 :]:
                    if is_blank(after.value):
                        continue
                    # Stop without a value if the next non-blank cell is
                    # itself another label (this label's value is blank).
                    if normalize_header(after.value) not in label_keys:
                        wanted[key] = after.value
                    break
    return SheetMeta(
        sheet_name=ws.title,
        batch_number=wanted[normalize_header("№ Партии")],
        order_date=wanted[normalize_header("Дата заявки")],
        litera=wanted[normalize_header("ЛИТЕР")],
    )


def resolve_qty(value: object) -> object:
    if is_blank(value):
        return 1
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(str(value).strip())
    except ValueError:
        return value


def _akp_side(ws: Worksheet, header_row: int) -> str | None:
    if header_row <= 1:
        return None
    for row in ws.iter_rows(max_row=header_row - 1, values_only=True):
        values = [str(value).strip() for value in row if not is_blank(value)]
        if len(values) >= 2 and normalize_header(values[0]).split()[0] == "УЗЕЛ":
            return values[1]
    return None


def parse_sheet(ws: Worksheet) -> SheetResult:
    meta = extract_sheet_meta(ws)

    header_row, header_cells = find_header_row(ws)
    if header_row is None:
        return SheetResult(
            meta=meta,
            product_type=None,
            error="no header row found in the first "
            f"{min(HEADER_SCAN_ROWS, ws.max_row)} rows (need >=2 known dimension columns)",
        )

    column_roles = build_column_roles(header_cells)
    dims_present = {letter for kind, letter in column_roles.values() if kind == "dim"}
    product_type = detect_product_type(dims_present)
    if product_type is None:
        return SheetResult(
            meta=meta,
            product_type=None,
            error=f"unrecognized column signature: {sorted(dims_present)}",
        )

    non_inheriting = product_type.non_inheriting_columns
    akp = product_type.id in AKP_TYPES
    top = product_type.id == AKP_TOP_TYPE
    akp_side = _akp_side(ws, header_row) if akp else None
    side = akp_side.casefold() if akp_side is not None else None
    allowed_sides = (None, "верхний") if top else ("правый", "левый")
    if akp and side not in allowed_sides:
        expected = "'верхний' or no side" if top else "'правый' or 'левый'"
        return SheetResult(
            meta=meta,
            product_type=product_type.id,
            error=f"АКП: expected {expected} in the Узел header (found {akp_side!r})",
        )
    if akp and sum(kind == "dim" for kind, _ in column_roles.values()) != len(dims_present):
        return SheetResult(
            meta=meta, product_type=product_type.id, error="АКП: duplicate dimension columns"
        )
    manufactured_columns = [
        col for col, (_, key) in column_roles.items() if key == MANUFACTURED_FIELD
    ]
    if len(manufactured_columns) > 1:
        return SheetResult(
            meta=meta, product_type=product_type.id, error="duplicate 'изготовлено' columns"
        )

    parts: list[Part] = []
    warnings: list[RowWarning] = []
    last_seen: dict[int, object] = {}
    group_counts: dict[object, int] = {}
    manufactured_skipped = 0

    row_idx = header_row + 1
    if akp and row_idx <= ws.max_row:
        subheader = [
            "".join(normalize_header(cell.value).split())
            for cell in next(ws.iter_rows(min_row=row_idx, max_row=row_idx))
            if not is_blank(cell.value)
        ]
        if subheader == ["СТОЯК,ЭТАЖ"]:
            row_idx += 1
    while row_idx <= ws.max_row:
        row_cells = next(ws.iter_rows(min_row=row_idx, max_row=row_idx))
        if all(is_blank(cell.value) for cell in row_cells):
            break  # end of data (SPEC.md §2.4): checked on raw, pre-inheritance cells

        if manufactured_columns:
            raw_status = row_cells[manufactured_columns[0] - 1].value
            status = raw_status
            if isinstance(raw_status, str):
                status = {
                    "true": True,
                    "истина": True,
                    "false": False,
                    "ложь": False,
                }.get(raw_status.strip().casefold())
            if status is True:
                manufactured_skipped += 1
                row_idx += 1
                continue
            if status is not False:
                warnings.append(
                    RowWarning(
                        row_idx,
                        "column 'изготовлено' requires TRUE, FALSE, ИСТИНА or ЛОЖЬ "
                        f"(got {raw_status!r}), row skipped",
                    )
                )
                row_idx += 1
                continue

        row_dims: dict[str, float] = {}
        row_meta: dict[str, object] = {}
        fatal: str | None = None

        for col, cell in enumerate(row_cells, start=1):
            role = column_roles.get(col)
            if role is None:
                continue
            kind, key = role
            value = cell.value

            if kind == "dim":
                try:
                    numeric = coerce_numeric(value)
                except ValueError as exc:
                    fatal = f"row {row_idx}, column {key}: {exc}"
                    break
                if numeric is not None:
                    last_seen[col] = numeric
                    row_dims[key] = numeric
                elif key not in non_inheriting:
                    inherited = last_seen.get(col)
                    if inherited is not None:
                        row_dims[key] = inherited
                # else: blank in a non-inheriting column -> stays missing
            else:  # metadata
                if key == MANUFACTURED_FIELD:
                    continue  # already checked on the raw cell, never inherited
                if key == QTY_FIELD:
                    row_meta[key] = resolve_qty(value)
                elif key == "marking":
                    if not is_blank(value):
                        row_meta[key] = str(value).strip()
                elif not is_blank(value):
                    last_seen[col] = value
                    row_meta[key] = value
                else:
                    row_meta[key] = last_seen.get(col)

        if fatal is not None:
            return SheetResult(
                meta=meta,
                product_type=product_type.id,
                error=fatal,
                manufactured_skipped=manufactured_skipped,
            )

        missing = sorted(product_type.required_columns - row_dims.keys())
        if missing:
            warnings.append(
                RowWarning(row_idx, f"missing required dimension(s) {missing}, row skipped")
            )
            row_idx += 1
            continue

        nonpositive = sorted(letter for letter, v in row_dims.items() if v <= 0)
        if nonpositive:
            warnings.append(
                RowWarning(
                    row_idx,
                    f"non-positive value for dimension(s) {nonpositive}, row skipped",
                )
            )
            row_idx += 1
            continue

        # otkos-specific, but still a SPEC.md §8 row-level rule (not a
        # geometry concern hidden in profiles.py): L2 != L3 has no confirmed
        # far-end geometry (SPEC.md §4.3.1) and the technologist won't be
        # supplying a second sample to derive one, so v1 rejects it outright
        # rather than guessing at a diagonal.
        if product_type.id == "otkos" and row_dims["L2"] != row_dims["L3"]:
            warnings.append(
                RowWarning(
                    row_idx,
                    "otkos: L2 != L3 is not supported in v1 "
                    f"(L2={row_dims['L2']!r}, L3={row_dims['L3']!r}), row skipped",
                )
            )
            row_idx += 1
            continue

        marking = row_meta.get("marking")
        if akp and not isinstance(marking, str):
            warnings.append(RowWarning(row_idx, "АКП: missing marking, row skipped"))
            row_idx += 1
            continue

        number = row_meta.get("number")
        group_counts[number] = group_counts.get(number, 0) + 1
        parts.append(
            Part(
                part_type=product_type.id,
                row_number=row_idx,
                position_in_group=group_counts[number],
                dimensions=row_dims,
                number=number,
                bs=row_meta.get("bs"),
                floor=row_meta.get("floor"),
                color=row_meta.get("color"),
                side=(akp_side or "верхний") if akp else row_meta.get("side"),
                qty=row_meta.get("qty", 1),
                responsible=row_meta.get("responsible"),
                marking=marking if isinstance(marking, str) else None,
            )
        )
        row_idx += 1

    return SheetResult(
        meta=meta,
        product_type=product_type.id,
        parts=parts,
        warnings=warnings,
        manufactured_skipped=manufactured_skipped,
        has_area_column=product_type.id == "otkos" and find_area_column(ws) is not None,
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
            return WorkbookResult(path=str(path), error="expected a worksheet, not a chart sheet")
        return WorkbookResult(path=str(path), sheets=[parse_sheet(wb.worksheets[0])])
    finally:
        wb.close()
