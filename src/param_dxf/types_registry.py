"""Registry of recognized product types and their dimension-column signatures.

See SPEC.md §2.2: a product type is identified by the *set* of recognized
dimension-column names found in a sheet's header row, not by sheet name or
column order/position. Adding a new product type means adding one entry to
`PRODUCT_TYPES` below — nothing else in the parser needs to change.

Header text is normalized before matching (SPEC.md task: "normalize
Cyrillic/Latin homoglyphs in headers when matching a signature") because a
header typed on the wrong keyboard layout can silently swap a Cyrillic letter
for a visually identical Latin one (e.g. Cyrillic "Н" vs Latin "H").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Latin -> Cyrillic homoglyph folding. Only covers letter pairs that are
# visually indistinguishable in the fonts these sheets are authored in; "L"
# (used for the length column) has no Cyrillic look-alike and is left as-is.
_HOMOGLYPH_FOLD: dict[str, str] = {
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К",
    "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    "a": "а", "b": "в", "c": "с", "e": "е", "h": "н", "k": "к",
    "m": "м", "o": "о", "p": "р", "t": "т", "x": "х", "y": "у",
}


def fold_homoglyphs(text: str) -> str:
    return "".join(_HOMOGLYPH_FOLD.get(ch, ch) for ch in text)


def normalize_header(value: object) -> str:
    """Canonical form of a header cell for signature/alias matching."""
    return fold_homoglyphs(str(value).strip()).upper()


AKP_TYPE = "akp"
AKP_TOP_TYPE = "akp_top"
AKP_TYPES = frozenset({AKP_TYPE, AKP_TOP_TYPE})
AKP_WINDOW_HEIGHT = "ВЫСОТА ОКНА"
MANUFACTURED_FIELD = "manufactured"
_AKP_ANNOTATED_HEADER = re.compile(
    r"^(?:([АВF]) ДЛИНА|([СDЕ]) ШИРИНА|(ВЫСОТА ОКНА))(?=\s|$)"
)


def normalize_column_header(value: object) -> str:
    """Fold ordinary headers; strip the source-formula notes on AKP headers."""
    text = " ".join(normalize_header(value).split())
    match = _AKP_ANNOTATED_HEADER.match(text)
    if match:
        return next(group for group in match.groups() if group is not None)
    return text


@dataclass(frozen=True)
class DimensionColumn:
    letter: str  # canonical (post-normalize_header) column name, e.g. "А", "L"
    # Does a blank cell repeat the nearest non-blank value above it (SPEC.md
    # §3)? False means the column varies per row by construction, so a blank
    # cell means "missing", not "inherit".
    inheritable: bool
    # TODO(unconfirmed): True means `inheritable` was never verified against
    # real multi-row data or explicit user sign-off for THIS column — it was
    # only derived from the general {А, L} exclusion rule by elimination.
    # Get confirmation (or a real multi-row sample) before relying on it.
    unconfirmed: bool = False


@dataclass(frozen=True)
class ProductType:
    id: str
    name: str
    columns: tuple[DimensionColumn, ...]

    @property
    def required_columns(self) -> frozenset[str]:
        """Dimension-column names that must be present, as an exact set,
        for a header row to match this type."""
        return frozenset(c.letter for c in self.columns)

    @property
    def non_inheriting_columns(self) -> frozenset[str]:
        return frozenset(c.letter for c in self.columns if not c.inheritable)


PRODUCT_TYPES: tuple[ProductType, ...] = (
    ProductType(
        id="otkos",
        name="Откос",
        columns=(
            # SPEC.md §4.3: technologist-supplied 8-column parametrization of
            # a stepped ("Г"-shaped) flat pattern. Only one sample row exists
            # so far, so inheritance behavior for these six is unverified;
            # all marked non-inheritable (fail loudly on a blank cell rather
            # than risk silently wrong geometry for a per-row measurement).
            DimensionColumn("А1", inheritable=False, unconfirmed=True),
            DimensionColumn("В1", inheritable=False, unconfirmed=True),
            DimensionColumn("В2", inheritable=False, unconfirmed=True),
            DimensionColumn("L1", inheritable=False, unconfirmed=True),
            DimensionColumn("L2", inheritable=False, unconfirmed=True),
            DimensionColumn("L3", inheritable=False, unconfirmed=True),
            # `К` (corner relief) and `J` (far-end insert extent, SPEC.md
            # §4.3.1) replace the original signature's `А2`/`С` — the
            # technologist confirmed those two were non-geometric (a
            # duplicate of `В2` and a checksum of `L2 - L1`) and dropped them
            # from the sheet entirely. `К`/`J` were originally a single
            # fixed tooling constant; the technologist confirmed both vary
            # per order and inherit top-to-bottom like cassette's `Б`/`В`
            # (SPEC.md §3), so — unlike the six columns above — their
            # inheritance behavior *is* confirmed.
            DimensionColumn("К", inheritable=True),
            DimensionColumn("J", inheritable=True),
        ),
    ),
    ProductType(
        id="cassette_3",
        name="Кассета (3 грани)",
        columns=(
            DimensionColumn("А", inheritable=False),
            DimensionColumn("Б", inheritable=True),
            DimensionColumn("В", inheritable=True),
            DimensionColumn("L", inheritable=False),
        ),
    ),
    ProductType(
        id="cassette_4",
        name="Кассета (4 грани)",
        columns=(
            DimensionColumn("Г", inheritable=True),
            DimensionColumn("А", inheritable=False),
            DimensionColumn("Б", inheritable=True),
            DimensionColumn("В", inheritable=True),
            DimensionColumn("L", inheritable=False),
        ),
    ),
    ProductType(
        id=AKP_TYPE,
        name="АКП",
        columns=tuple(
            DimensionColumn(letter, inheritable=False)
            for letter in ("А", "В", "С", "D", "Е", "F", AKP_WINDOW_HEIGHT)
        ),
    ),
    ProductType(
        id=AKP_TOP_TYPE,
        name="АКП (верхний)",
        columns=tuple(
            DimensionColumn(letter, inheritable=False) for letter in ("А", "D", "Е", "F")
        ),
    ),
)

# Union of every dimension letter appearing in any registered signature.
# Derived from the registry so adding a new type never requires a second edit.
KNOWN_DIMENSION_LETTERS: frozenset[str] = frozenset().union(
    *(pt.required_columns for pt in PRODUCT_TYPES)
)


def detect_product_type(dimension_columns: set[str]) -> ProductType | None:
    """Match a header row's dimension-column set against the registry.

    `dimension_columns` must already be normalized. Matching is exact-set,
    not subset: an unrecognized combination returns None (SPEC.md §2.2 step 4).
    """
    for product_type in PRODUCT_TYPES:
        if product_type.required_columns == dimension_columns:
            return product_type
    return None


# Known non-dimension (metadata) column headers, normalized -> canonical field
# name on the Part model. Extend this table to recognize additional metadata
# columns without touching the parser.
METADATA_COLUMN_ALIASES: dict[str, str] = {
    normalize_header("№"): "number",
    normalize_header("БС"): "bs",
    normalize_header("Этаж"): "floor",
    normalize_header("Цвет"): "color",
    normalize_header("Лев/Прав"): "side",
    normalize_header("Кол-во"): "qty",
    normalize_header("Ответственный"): "responsible",
    normalize_header("маркировка"): "marking",
    normalize_header("изготовлено"): MANUFACTURED_FIELD,
}

# The one metadata column with bespoke blank-cell semantics (SPEC.md §3):
# blank means "1", and it does not inherit the previous row's quantity.
QTY_FIELD = "qty"
