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
from param_dxf.area_writeback import write_areas
from param_dxf.bend_allowance import NoBendAllowance
from param_dxf.dwg_writer import build_akp_drawing, write_dwg
from param_dxf.geometry import (
    DEFAULT_GAP,
    Profile,
    polygon_area,
    row_offsets,
    translate_profile,
)
from param_dxf.models import Part, RowWarning, SheetResult, WorkbookResult
from param_dxf.naming import DrawingFormat, build_workbook_filename
from param_dxf.parser import parse_workbook
from param_dxf.profile_writer import build_profile_drawing, mirrored_for_side
from param_dxf.profiles import (
    APPROX_TYPES,
    PROFILE_BUILDERS,
    build_profile,
    total_width,
)
from param_dxf.report import DrawingOutput, workbook_report
from param_dxf.types_registry import AKP_TOP_TYPE, AKP_TYPES

_BEND_ALLOWANCE = NoBendAllowance()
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
        assert part.marking is not None  # required by the АКП parser
        if part.part_type == AKP_TOP_TYPE:
            build = build_top_akp
        elif isinstance(part.side, str) and part.side.casefold() == "левый":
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


def _prepare_profiles(
    sheet: SheetResult,
    *,
    gap: float,
    with_labels: bool,
    multiply_qty: bool,
    approx: bool,
) -> tuple[PreparedDrawing, dict[int, float]]:
    items: list[tuple[Profile, Part]] = []
    areas: dict[int, float] = {}
    for part in sheet.parts:
        profile = build_profile(part.part_type, part.dimensions, _BEND_ALLOWANCE)
        if sheet.has_area_column:
            areas[part.row_number] = polygon_area(profile.contour)
        width = total_width(part.part_type, part.dimensions)
        profile = mirrored_for_side(profile, part, width)
        qty = part.qty
        copies = qty if multiply_qty and isinstance(qty, int) and qty > 0 else 1
        items.extend([(profile, part)] * copies)

    offsets = row_offsets((profile.contour for profile, _ in items), gap)
    placed = [
        (translate_profile(profile, *offset), part)
        for (profile, part), offset in zip(items, offsets)
    ]
    doc = build_profile_drawing(placed, with_labels=with_labels, approx=approx)
    return PreparedDrawing(doc, len(placed)), areas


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
    approximate: bool = False
    already_done: bool = False
    areas: dict[int, float] | None = None
    source_revision: tuple[int, ...] | None = None

    def area_filename(self) -> str:
        return f"{self.input_path.stem}_with_area.xlsx"

    def intended_outputs(
        self, directory: Path, drawing_format: DrawingFormat = "DWG"
    ) -> tuple[Path, ...]:
        if self.drawing is None:
            return ()
        target = directory / build_workbook_filename(
            self.input_path, approx=self.approximate, drawing_format=drawing_format
        )
        return (target, directory / self.area_filename()) if self.areas else (target,)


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
    with_labels: bool,
    *,
    multiply_qty: bool = False,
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
    areas: dict[int, float] = {}
    approx = sheet.product_type in APPROX_TYPES
    _LOG.debug("Parsing complete in %.2fs", perf_counter() - start)
    if sheet.error is None and sheet.parts:
        if sheet.product_type in AKP_TYPES:
            sheet, prepared = _prepare_akp(sheet, gap)
            result = replace(result, sheets=[sheet])
        elif sheet.product_type in PROFILE_BUILDERS:
            prepared, areas = _prepare_profiles(
                sheet,
                gap=gap,
                with_labels=with_labels,
                multiply_qty=multiply_qty,
                approx=approx,
            )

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
        approximate=approx,
        already_done=already_done,
        areas=areas,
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
    target, *area_targets = order.intended_outputs(output_dir, drawing_format)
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
    files = [target]
    output = DrawingOutput(target.name, prepared.instance_count)
    report = workbook_report(result, output=output, drawing_format=drawing_format)
    if order.areas and area_targets:
        (sheet,) = result.sheets
        (area_path,) = area_targets
        try:
            if _revision(order.input_path) != order.source_revision:
                raise OSError(
                    "Input workbook changed during export; area workbook not written"
                )
            _LOG.debug("Writing area workbook")
            if write_areas(
                order.input_path, area_path, {sheet.meta.sheet_name: order.areas}
            ):
                files.append(area_path)
        except (OSError, BadZipFile, InvalidFileException) as exc:
            _LOG.warning("Area workbook write failed (%s)", type(exc).__name__)
            return ConversionOutcome(
                f"{report}\nAREA XLSX ERROR: {exc}", 1, tuple(files)
            )
    _LOG.info("Export complete in %.2fs: files=%d", perf_counter() - start, len(files))
    return ConversionOutcome(report, 0, tuple(files))
