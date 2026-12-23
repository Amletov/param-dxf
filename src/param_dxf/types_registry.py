"""Registry of recognized product types and their dimension-column signatures.

See SPEC.md §2.2: a product type is identified by the *set* of recognized
dimension-column names found in a sheet's header row, not by sheet name or
column order/position. Header text is normalized before matching.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Latin -> Cyrillic homoglyph folding for the fonts used in order sheets.
_HOMOGLYPH_FOLD: dict[str, str] = {
    "A": "А",
    "B": "В",
    "C": "С",
    "E": "Е",
    "H": "Н",
    "K": "К",
    "M": "М",
    "O": "О",
    "P": "Р",
    "T": "Т",
    "X": "Х",
    "Y": "У",
    "a": "а",
    "b": "в",
    "c": "с",
    "e": "е",
    "h": "н",
    "k": "к",
    "m": "м",
    "o": "о",
    "p": "р",
    "t": "т",
    "x": "х",
    "y": "у",
}


def fold_homoglyphs(text: str) -> str:
    return "".join(_HOMOGLYPH_FOLD.get(ch, ch) for ch in text)


def normalize_header(value: object) -> str:
    """Canonical form of a header cell for signature/alias matching."""
    return fold_homoglyphs(str(value).strip()).upper()


AKP_TYPE = "akp"
AKP_TOP_TYPE = "akp_top"
AKP_WINDOW_HEIGHT = "ВЫСОТА ОКНА"
AKP_FACE_HEIGHT = "F2"
_AKP_ANNOTATED_HEADER = re.compile(
    r"^(?:(?:([АВF])|ПРАВО-ЛЕВО (F)) ДЛИНА|([СDЕ]) ШИРИНА"
    r"|(?:Н )?(ВЫСОТА ОКНА)|(F2) ВЕРХ ЛИЦО)(?=\s|$)"
)


def normalize_column_header(value: object) -> str:
    """Fold ordinary headers; strip the source-formula notes on AKP headers."""
    text = " ".join(normalize_header(value).split())
    match = _AKP_ANNOTATED_HEADER.match(text)
    if match:
        return next(group for group in match.groups() if group is not None)
    return text


@dataclass(frozen=True)
class ProductType:
    id: str
    required_columns: frozenset[str]


_AKP_SIDE_COLUMNS = frozenset({"А", "В", "С", "D", "Е", "F", AKP_WINDOW_HEIGHT})
PRODUCT_TYPES: tuple[ProductType, ...] = (
    ProductType(id=AKP_TYPE, required_columns=_AKP_SIDE_COLUMNS),
    ProductType(id=AKP_TYPE, required_columns=_AKP_SIDE_COLUMNS | {AKP_FACE_HEIGHT}),
    ProductType(
        id=AKP_TOP_TYPE,
        required_columns=frozenset({"А", "D", "Е", "F"}),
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
    not subset: an unrecognized combination returns None (SPEC.md §2.2).
    """
    for product_type in PRODUCT_TYPES:
        if product_type.required_columns == dimension_columns:
            return product_type
    return None
