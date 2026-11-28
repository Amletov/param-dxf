"""Report validation and the actual result of a workbook's drawing export."""

from __future__ import annotations

from dataclasses import dataclass

from param_dxf.models import WorkbookResult
from param_dxf.naming import DrawingFormat


@dataclass(frozen=True)
class DrawingOutput:
    filename: str
    instance_count: int


def workbook_report(
    result: WorkbookResult,
    *,
    output: DrawingOutput | None = None,
    export_error: str | None = None,
    drawing_format: DrawingFormat = "DWG",
) -> str:
    lines = [result.path]
    if result.error is not None:
        lines.append(f"WORKBOOK ERROR: {result.error}")

    warning_count = manufactured = 0
    for sheet in result.sheets:
        lines.append(f"Sheet {sheet.meta.sheet_name!r}:")
        if sheet.error is not None:
            lines.append(f"  SHEET SKIPPED — {sheet.error}")
        else:
            lines.append(
                f"  type={sheet.product_type}, {len(sheet.parts)} part row(s) parsed"
            )
        if sheet.manufactured_skipped:
            lines.append(
                "  Already manufactured (изготовлено=TRUE): "
                f"{sheet.manufactured_skipped} row(s) skipped"
            )
        for warning in sheet.warnings:
            lines.append(f"  ROW WARNING (row {warning.row_number}): {warning.message}")
        warning_count += len(sheet.warnings)
        manufactured += sheet.manufactured_skipped

    if output is not None:
        lines.append(f"  {output.filename}  ({output.instance_count} part instance(s))")
    if export_error is not None:
        lines.append(f"  {drawing_format} EXPORT ERROR: {export_error}")

    manufactured_note = (
        f", {manufactured} already manufactured row(s) skipped" if manufactured else ""
    )
    lines.append(
        f"Total: {int(output is not None)} {drawing_format} file(s) generated, "
        f"{output.instance_count if output else 0} part instance(s) written, "
        f"{warning_count} row warning(s){manufactured_note}."
    )
    return "\n".join(lines)
