"""Generic, type-agnostic geometry primitives for the drawing stage.

No product-type knowledge here — see profiles.py for the per-type profile
builders that produce a `Profile` from a row's dimensions.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

Point = tuple[float, float]
DEFAULT_GAP = 10.0


@dataclass(frozen=True)
class Profile:
    """One part's flat-pattern geometry: a closed contour (CUT layer) plus
    the bend lines inside it (BEND layer)."""

    contour: list[Point]
    bend_lines: list[tuple[Point, Point]]


def polygon_area(contour: list[Point]) -> float:
    """Area of a simple (non-self-intersecting) closed polygon via the
    shoelace formula. Used for `otkos`'s "Площадь изделия" column (SPEC.md
    §4.3) — generic here since any future type could use it too."""
    total = 0.0
    n = len(contour)
    for i in range(n):
        x1, y1 = contour[i]
        x2, y2 = contour[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def polygon_centroid(contour: list[Point]) -> Point:
    """Area-weighted geometric centroid of a simple polygon (shoelace-based).

    Unlike a bounding-box center, this is weighted by the polygon's actual
    shape rather than its extent, so it stays meaningful for a concave
    contour (e.g. `otkos`'s "Г"-shaped strip, SPEC.md §4.3) where the bbox
    center can land outside the material — in the cut-away area a bbox
    would still cover but the part itself doesn't."""
    area2 = 0.0
    cx = 0.0
    cy = 0.0
    n = len(contour)
    for i in range(n):
        x0, y0 = contour[i]
        x1, y1 = contour[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area6 = area2 * 3.0  # 6 * signed area
    return (cx / area6, cy / area6)


def point_in_polygon(point: Point, contour: list[Point]) -> bool:
    """Standard ray-casting point-in-polygon test for a simple polygon."""
    x, y = point
    n = len(contour)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = contour[i]
        xj, yj = contour[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def label_anchor(contour: list[Point]) -> Point:
    """Point to center a text label on, for any simple polygon including a
    concave one: the area centroid (`polygon_centroid`), falling back to the
    bounding-box center on the rare shape where the centroid itself lands
    outside the contour (a deep enough concave notch can pull it out —
    doesn't happen for the one `otkos` sample this was checked against, but
    isn't guaranteed for every future one, so the fallback is cheap
    insurance rather than a case that's actually been observed)."""
    centroid = polygon_centroid(contour)
    if point_in_polygon(centroid, contour):
        return centroid
    xs = [p[0] for p in contour]
    ys = [p[1] for p in contour]
    return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)


def bounding_box(contour: Sequence[Point]) -> tuple[float, float, float, float]:
    """(xmin, ymin, xmax, ymax) of a contour."""
    xs = [p[0] for p in contour]
    ys = [p[1] for p in contour]
    return (min(xs), min(ys), max(xs), max(ys))


def row_offsets(contours: Iterable[Sequence[Point]], gap: float) -> Iterator[Point]:
    """Align the contours at Y=0, one after another along X (SPEC.md §12)."""
    x = 0.0
    for contour in contours:
        xmin, ymin, xmax, _ = bounding_box(contour)
        yield x - xmin, -ymin
        x += (xmax - xmin) + gap


def translate_profile(profile: Profile, dx: float, dy: float) -> Profile:
    """Shift every contour and bend point by `(dx, dy)`."""

    def shift(point: Point) -> Point:
        x, y = point
        return (x + dx, y + dy)

    return Profile(
        contour=[shift(p) for p in profile.contour],
        bend_lines=[(shift(p1), shift(p2)) for p1, p2 in profile.bend_lines],
    )


def mirror_profile(profile: Profile, width: float) -> Profile:
    """Reflect a profile across the vertical centerline of its width axis
    (SPEC.md §6: `Лев/Прав` mirrors both contour and bend lines).

    `y' = width - y` for every point. `width` is the profile's total Y-extent
    (the caller's `ΣWidths`), passed explicitly rather than recomputed from
    the contour so this stays a pure geometric transform with no assumption
    about how the contour was built.
    """

    def flip(point: Point) -> Point:
        x, y = point
        return (x, width - y)

    return Profile(
        contour=[flip(p) for p in profile.contour],
        bend_lines=[(flip(p1), flip(p2)) for p1, p2 in profile.bend_lines],
    )
