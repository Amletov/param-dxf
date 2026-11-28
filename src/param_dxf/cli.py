"""Convert one XLSX order workbook to one DWG drawing (SPEC.md §12)."""

from __future__ import annotations

import argparse
from pathlib import Path

from param_dxf.conversion import (
    ConversionOutcome,
    export_order,
    gap_error,
    prepare_order,
)
from param_dxf.geometry import DEFAULT_GAP


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="param-dxf",
        description="Convert one XLSX order workbook to one DWG 2018 drawing.",
    )
    parser.add_argument(
        "input", type=Path, help="Path to a single-worksheet .xlsx order workbook"
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("."),
        help="Directory to write the drawing into (default: current directory)",
    )
    parser.add_argument(
        "--with-labels",
        action="store_true",
        help="Include optional откос and cassette labels. АКП markings are always written.",
    )
    parser.add_argument(
        "--multiply-qty",
        action="store_true",
        help="Place Кол-во copies in the same drawing for откос and cassette rows (ignored for АКП)",
    )
    parser.add_argument(
        "--gap",
        type=float,
        default=DEFAULT_GAP,
        help=f"Gap in mm between cut contour bounds (default: {DEFAULT_GAP:g})",
    )
    return parser


def _run(
    input_path: Path,
    output_dir: Path,
    with_labels: bool,
    *,
    multiply_qty: bool = False,
    gap: float = DEFAULT_GAP,
) -> ConversionOutcome:
    order = prepare_order(input_path, with_labels, multiply_qty=multiply_qty, gap=gap)
    return export_order(order, output_dir)


def convert(
    input_path: Path,
    output_dir: Path,
    with_labels: bool,
    *,
    multiply_qty: bool = False,
    gap: float = DEFAULT_GAP,
) -> str:
    """Write the workbook drawing and return the human-readable report."""
    return _run(
        input_path, output_dir, with_labels, multiply_qty=multiply_qty, gap=gap
    ).report


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    error = gap_error(args.gap)
    if error is not None:
        parser.error(error)
    outcome = _run(
        args.input,
        args.output_dir,
        args.with_labels,
        multiply_qty=args.multiply_qty,
        gap=args.gap,
    )
    print(outcome.report)
    return outcome.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
