"""Prepare a drawing once, then export it from either CLI or GUI."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import BadZipFile

from ezdxf.document import Drawing
from openpyxl.utils.exceptions import InvalidFileException

from param_dxf.akp import AkpPattern, build_left_akp, build_right_akp, build_top_akp
from param_dxf.dwg_writer import build_akp_drawing, write_dwg
from param_dxf.geometry import DEFAULT_GAP, row_offsets
from param_dxf.models import DrawingFormat, RowWarning, SheetResult, WorkbookResult
from param_dxf.parser import parse_workbook
from param_dxf.report import DrawingOutput, workbook_report
from param_dxf.types_registry import AKP_TOP_TYPE

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedDrawing:
    document: Drawing
    instance_count: int


def _prepare_akp(
    sheet: SheetResult, gap: float
) -> tuple[SheetResult, PreparedDrawing | None]:
    items: list[tuple[AkpPattern, str]] = []
    warnings = list(sheet.warnings)
    for part in sheet.parts:
        if sheet.product_type == AKP_TOP_TYPE:
            build = build_top_akp
        elif part.side.casefold() == "левый":
            build = build_left_akp
        else:
            build = build_right_akp
        try:
            items.append((build(part.dimensions), part.marking))
        except ValueError as exc:
            warnings.append(RowWarning(part.row_number, f"{exc}, row skipped"))
    sheet = replace(
        sheet, warnings=sorted(warnings, key=lambda warning: warning.row_number)
    )
    if not items:
        return sheet, None
    offsets = row_offsets((pattern.contour for pattern, _ in items), gap)
    placed = [
        (pattern.translated(*offset), marking)
        for (pattern, marking), offset in zip(items, offsets)
    ]
    return sheet, PreparedDrawing(build_akp_drawing(placed), len(placed))


@dataclass(frozen=True)
class ConversionOutcome:
    report: str
    exit_code: int
    files: tuple[Path, ...] = ()


@dataclass(frozen=True)
class PreparedOrder:
    input_path: Path
    workbook: WorkbookResult
    drawing: PreparedDrawing | None = None
    already_done: bool = False
    source_revision: tuple[int, ...] | None = None

    def drawing_path(
        self, directory: Path, drawing_format: DrawingFormat = "DWG"
    ) -> Path:
        return directory / f"{self.input_path.stem}.{drawing_format.lower()}"


def gap_error(gap: float) -> str | None:
    if not isfinite(gap) or gap < 0:
        return "--gap must be a finite non-negative number"
    return None


def _revision(path: Path) -> tuple[int, ...] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def prepare_order(
    input_path: Path,
    *,
    gap: float = DEFAULT_GAP,
) -> PreparedOrder:
    error = gap_error(gap)
    if error is not None:
        raise ValueError(error)

    start = perf_counter()
    _LOG.info("Preparing workbook")
    revision = _revision(input_path)
    _LOG.debug("Reading workbook")
    try:
        result = parse_workbook(input_path)
    except (OSError, BadZipFile, InvalidFileException) as exc:
        _LOG.warning("Could not read workbook (%s)", type(exc).__name__)
        result = WorkbookResult(str(input_path), error=f"Could not read XLSX: {exc}")
    if _revision(input_path) != revision:
        result = WorkbookResult(
            str(input_path), error="Input workbook changed during preparation"
        )
    if result.error is not None:
        _LOG.warning("Workbook rejected in %.2fs", perf_counter() - start)
        return PreparedOrder(input_path, result)

    (sheet,) = result.sheets
    prepared = None
    _LOG.debug("Parsing complete in %.2fs", perf_counter() - start)
    if sheet.error is None and sheet.parts:
        sheet, prepared = _prepare_akp(sheet, gap)
        result = replace(result, sheets=[sheet])

    already_done = (
        sheet.error is None
        and not sheet.parts
        and not sheet.warnings
        and sheet.manufactured_skipped > 0
    )
    _LOG.info(
        "Prepared in %.2fs: type=%s instances=%d warnings=%d manufactured=%d outcome=%s",
        perf_counter() - start,
        sheet.product_type,
        prepared.instance_count if prepared else 0,
        len(sheet.warnings),
        sheet.manufactured_skipped,
        "ready" if prepared else "already manufactured" if already_done else "rejected",
    )
    return PreparedOrder(
        input_path,
        result,
        drawing=prepared,
        already_done=already_done,
        source_revision=revision,
    )


def _write_dxf(document: Drawing, target: Path) -> None:
    # Stage on the target volume; a failed write must not truncate a previous DXF.
    with TemporaryDirectory(prefix=".param-dxf-", dir=target.parent) as directory:
        staged = Path(directory) / "drawing.dxf"
        with staged.open(
            "wt", encoding=document.output_encoding, errors="dxfreplace"
        ) as stream:
            document.write(stream)
        staged.replace(target)


def export_order(
    order: PreparedOrder, output_dir: Path, *, drawing_format: DrawingFormat = "DWG"
) -> ConversionOutcome:
    result, prepared = order.workbook, order.drawing
    if prepared is None:
        return ConversionOutcome(
            workbook_report(result, drawing_format=drawing_format),
            0 if order.already_done else 1,
        )
    target = order.drawing_path(output_dir, drawing_format)
    if _revision(order.input_path) != order.source_revision:
        _LOG.warning("Export rejected: input workbook changed after preparation")
        return ConversionOutcome(
            workbook_report(
                result,
                export_error="Input workbook changed; prepare it again",
                drawing_format=drawing_format,
            ),
            1,
        )

    start = perf_counter()
    _LOG.info("Exporting %s", drawing_format)
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        writer = _write_dxf if drawing_format == "DXF" else write_dwg
        writer(prepared.document, target)
    except OSError as exc:
        _LOG.warning(
            "%s export failed in %.2fs (%s)",
            drawing_format,
            perf_counter() - start,
            type(exc).__name__,
        )
        return ConversionOutcome(
            workbook_report(
                result,
                export_error=f"{target.name}: {exc}",
                drawing_format=drawing_format,
            ),
            1,
        )
    output = DrawingOutput(target.name, prepared.instance_count)
    report = workbook_report(result, output=output, drawing_format=drawing_format)
    _LOG.info("Export complete in %.2fs", perf_counter() - start)
    return ConversionOutcome(report, 0, (target,))
