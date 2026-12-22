"""Geometry primitives for contour validation and drawing placement."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence

Point = tuple[float, float]
DEFAULT_GAP = 10.0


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
