"""Normalized data model produced by the XLSX parser.

No geometry or CAD output — this is the normalized input for the drawing stage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

DrawingFormat = Literal["DWG", "DXF"]


@dataclass(frozen=True)
class Part:
    """One accepted order row."""

    row_number: int  # 1-based Excel row, for traceability/diagnostics
    dimensions: dict[str, float]
    side: str
    marking: str


@dataclass(frozen=True)
class RowWarning:
    row_number: int
    message: str


@dataclass(frozen=True)
class SheetResult:
    sheet_name: str
    product_type: str | None  # None: unrecognized column signature (sheet skipped)
    parts: list[Part] = field(default_factory=list)
    warnings: list[RowWarning] = field(default_factory=list)
    error: str | None = None  # set: sheet-level fatal error, `parts` is empty
    manufactured_skipped: int = 0


@dataclass(frozen=True)
class WorkbookResult:
    path: str
    sheets: list[SheetResult] = field(default_factory=list)
    error: str | None = None
