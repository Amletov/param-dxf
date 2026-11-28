"""Workbook drawing filenames and transliteration for profile labels."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

DrawingFormat = Literal["DWG", "DXF"]

_TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def transliterate(text: str) -> str:
    """Keep the existing Latin spelling of Cyrillic profile labels."""
    return "".join(_TRANSLIT.get(ch.lower(), ch) for ch in text)


def build_workbook_filename(
    input_path: Path, *, approx: bool = False, drawing_format: DrawingFormat = "DWG"
) -> str:
    """Name the drawing after the input workbook, not any part (§7, §13)."""
    suffix = "_approx" if approx else ""
    return f"{input_path.stem}{suffix}.{drawing_format.lower()}"
