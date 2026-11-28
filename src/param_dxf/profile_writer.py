"""Draw already positioned откос and cassette profiles (SPEC.md §6.1)."""

from __future__ import annotations

from collections.abc import Sequence

from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Modelspace

from param_dxf.dwg_writer import label_style, new_drawing
from param_dxf.geometry import (
    Point,
    Profile,
    bounding_box,
    label_anchor,
    mirror_profile,
)
from param_dxf.models import Part
from param_dxf.naming import transliterate

CUT_LAYER = "CUT"
BEND_LAYER = "BEND"
TEXT_LAYER = "TEXT"

APPROX_LABEL = "APPROX - NO BEND ALLOWANCE"
TEXT_HEIGHT = 10.0
# The centered part-number label (SPEC.md §6/§7) is meant to be read at a
# glance on the physical part, not just in a data dump — much bigger than
# the stacked corner labels.
PART_NUMBER_TEXT_HEIGHT = 100.0

# `Лев/Прав` values observed/expected in the sheets (SPEC.md §6). Right-side
# parts get the geometry mirrored; left (or absent, i.e. no such column in
# this workbook's sheet) is the unmirrored default.
_RIGHT_SIDE_VALUES = {"прав", "право", "правый"}


def _is_right_side(side: object) -> bool:
    return isinstance(side, str) and side.strip().lower() in _RIGHT_SIDE_VALUES


def mirrored_for_side(profile: Profile, part: Part, width: float) -> Profile:
    """Apply SPEC.md §6 `Лев/Прав` mirroring before placing the profile."""
    if _is_right_side(part.side):
        return mirror_profile(profile, width)
    return profile


def build_profile_drawing(
    items: Sequence[tuple[Profile, Part]], *, with_labels: bool, approx: bool
) -> Drawing:
    """Draw all profiles in one modelspace, always marking approximate geometry."""
    doc = new_drawing(point for profile, _ in items for point in profile.contour)
    doc.layers.add(CUT_LAYER)
    doc.layers.add(BEND_LAYER)
    doc.layers.add(TEXT_LAYER)
    msp = doc.modelspace()

    for profile, part in items:
        _draw_part(msp, profile, part, with_labels=with_labels, approx=approx)
    return doc


def _draw_part(
    msp: Modelspace,
    profile: Profile,
    part: Part,
    *,
    with_labels: bool,
    approx: bool,
) -> None:
    msp.add_polyline2d(profile.contour, close=True, dxfattribs={"layer": CUT_LAYER})
    for p1, p2 in profile.bend_lines:
        msp.add_line(p1, p2, dxfattribs={"layer": BEND_LAYER})

    labels = [APPROX_LABEL] if approx else []
    if with_labels:
        labels.extend(_data_labels(part))

    # Anchor the text to this part after placement, not to the document origin.
    xmin, ymin, _, _ = bounding_box(profile.contour)
    text_y = ymin - TEXT_HEIGHT * 1.5
    for line in labels:
        text = msp.add_text(
            line,
            dxfattribs={
                "layer": TEXT_LAYER,
                "height": TEXT_HEIGHT,
                "style": label_style(line),
            },
        )
        text.set_placement((xmin, text_y))
        text_y -= TEXT_HEIGHT * 1.5

    if with_labels and part.part_type == "otkos" and part.number is not None:
        _add_centered_part_number(msp, profile.contour, part)


def _add_centered_part_number(
    msp: Modelspace, contour: list[Point], part: Part
) -> None:
    """SPEC.md §6.1: the part number and its position within the group."""
    label = f"{part.number}_{part.position_in_group:02d}"
    anchor = label_anchor(contour)
    text = msp.add_text(
        label,
        dxfattribs={
            "layer": TEXT_LAYER,
            "height": PART_NUMBER_TEXT_HEIGHT,
            "style": label_style(label),
        },
    )
    text.set_placement(anchor, align=TextEntityAlignment.MIDDLE_CENTER)


def _data_labels(part: Part) -> list[str]:
    dims = " ".join(
        f"{letter}={value:g}" for letter, value in sorted(part.dimensions.items())
    )
    lines = [
        transliterate(f"batch/pos {part.row_number}"),
        transliterate(dims),
    ]
    if part.side is not None:
        lines.append(transliterate(f"side={part.side}"))
    if part.color is not None:
        lines.append(transliterate(f"color={part.color}"))
    return lines
