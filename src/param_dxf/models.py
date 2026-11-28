"""Normalized data model produced by the XLSX parser.

No geometry or CAD output — this is the normalized input for the drawing stage.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SheetMeta:
    """Batch-level metadata read from the top of a sheet (rows 1-2)."""

    sheet_name: str
    batch_number: object | None
    order_date: object | None
    litera: object | None


@dataclass(frozen=True)
class Part:
    """One accepted order row, before any optional quantity expansion."""

    part_type: str  # ProductType.id, e.g. "otkos", "cassette_3", "cassette_4"
    row_number: int  # 1-based Excel row, for traceability/diagnostics
    position_in_group: int  # 1-based position within its `number` group (SPEC.md §7)

    dimensions: dict[str, float]  # canonical dimension letter -> resolved value

    number: object | None  # "№" (floor/group), after inheritance
    bs: object | None
    floor: object | None
    color: object | None
    side: object | None  # "Лев/Прав" raw value, mirrors geometry downstream
    qty: object  # normally int; blank cell resolves to 1 (SPEC.md §3)
    responsible: object | None
    marking: str | None = None  # AKP's on-part label, independent of the group number


@dataclass(frozen=True)
class RowWarning:
    row_number: int
    message: str


@dataclass(frozen=True)
class SheetResult:
    meta: SheetMeta
    product_type: str | None  # None: unrecognized column signature (sheet skipped)
    parts: list[Part] = field(default_factory=list)
    warnings: list[RowWarning] = field(default_factory=list)
    error: str | None = None  # set: sheet-level fatal error, `parts` is empty
    manufactured_skipped: int = 0
    has_area_column: bool = False


@dataclass(frozen=True)
class WorkbookResult:
    path: str
    sheets: list[SheetResult] = field(default_factory=list)
    error: str | None = None
