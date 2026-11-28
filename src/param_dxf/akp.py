"""АКП flat patterns (SPEC §4.5), in millimetres."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations, pairwise
from math import dist, isfinite

from param_dxf.geometry import Point, point_in_polygon

# Offsets of the right-hand pattern measured from local fold/cut landmarks.
# Keep the small asymmetries of the CAD master rather than silently squaring it.
_RELIEF = 36.0
_FLANGE = 25.0
_TOP_SHEAR = -0.015644
_TOP_TAB_SHIFT = 0.0298805
_NOTCH_TIP_X = 40.118958
_NOTCH_TIP_Y = -31.344365
HOLE_RADIUS = 2.75
COUNTERSINK_RADIUS = 5.0


@dataclass(frozen=True)
class AkpPattern:
    contour: tuple[Point, ...]
    grooves: tuple[tuple[Point, ...], ...]  # open paths on dast
    holes: tuple[Point, ...]
    countersinks: tuple[Point, ...]  # a subset of the hole centers
    marking_origin: Point
    marking_direction: Point = (0.0, 1.0)

    def translated(self, dx: float, dy: float) -> AkpPattern:
        """Move every feature together without changing its orientation."""

        def place(point: Point) -> Point:
            return point[0] + dx, point[1] + dy

        return AkpPattern(
            contour=tuple(map(place, self.contour)),
            grooves=tuple(tuple(map(place, path)) for path in self.grooves),
            holes=tuple(map(place, self.holes)),
            countersinks=tuple(map(place, self.countersinks)),
            marking_origin=place(self.marking_origin),
            marking_direction=self.marking_direction,
        )


def _drill_row(start: Point, end: Point, count: int) -> tuple[Point, ...]:
    """Divide the available span, preserving the number and end setbacks."""
    return tuple(
        (
            start[0] + (end[0] - start[0]) * i / (count - 1),
            start[1] + (end[1] - start[1]) * i / (count - 1),
        )
        for i in range(count)
    )


def _edge_distance(point: Point, start: Point, end: Point) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return dist(point, (start[0] + t * dx, start[1] + t * dy))


def _segments_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    def side(p: Point, q: Point, r: Point) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    if any(
        min(max(a[i], b[i]), max(c[i], d[i])) < max(min(a[i], b[i]), min(c[i], d[i]))
        for i in range(2)
    ):
        return False
    return side(a, b, c) * side(a, b, d) <= 0 and side(c, d, a) * side(c, d, b) <= 0


def _validate_pattern(pattern: AkpPattern) -> None:
    outline = list(pattern.contour)
    if not all(
        isfinite(value) for point in (*outline, *pattern.holes) for value in point
    ):
        raise ValueError("АКП: dimensions exceed the coordinate range")
    edges = list(pairwise((*outline, outline[0])))
    if len(set(outline)) != len(outline) or any(
        _segments_cross(*edge, *other)
        for i, edge in enumerate(edges)
        for j, other in enumerate(edges)
        if i + 1 < j and not (i == 0 and j == len(edges) - 1)
    ):
        raise ValueError("АКП: dimensions produce a self-intersecting cut contour")

    radii = {
        center: COUNTERSINK_RADIUS if center in pattern.countersinks else HOLE_RADIUS
        for center in pattern.holes
    }
    for center, radius in radii.items():
        if not point_in_polygon(center, outline) or any(
            _edge_distance(center, p, q) < radius for p, q in edges
        ):
            raise ValueError(
                "АКП: a hole or countersink does not fit inside the cut contour"
            )
    if len(radii) != len(pattern.holes) or any(
        dist(p, q) < radii[p] + radii[q] for p, q in combinations(radii, 2)
    ):
        raise ValueError("АКП: holes overlap for these dimensions")


def build_right_akp(dims: dict[str, float]) -> AkpPattern:
    return _build_side_akp(dims, left=False)


def build_left_akp(dims: dict[str, float]) -> AkpPattern:
    return _build_side_akp(dims, left=True)


def _validate_dimensions(dims: dict[str, float]) -> None:
    if any(not isfinite(value) or value <= 0 for value in dims.values()):
        raise ValueError("АКП: all dimensions must be finite and positive")


def _build_side_akp(dims: dict[str, float], *, left: bool) -> AkpPattern:
    """A/B/F control the three longitudinal spans; neither side has a window cut."""
    _validate_dimensions(dims)
    a, b, c, d, e, f = (dims[key] for key in ("А", "В", "С", "D", "Е", "F"))
    step = a - f
    wing_bottom = step - b
    if c <= 2 * _RELIEF or f <= _RELIEF or b <= 190.005 or step <= 0:
        raise ValueError(
            "АКП: dimensions are too small for the fixed reliefs or drill rows"
        )

    lt = _TOP_SHEAR
    rt = c + lt
    tab_x = lt + _TOP_TAB_SHIFT
    top = a + _RELIEF
    left_lip_top = (lt - _RELIEF, a + _FLANGE)
    left_lip_bottom = (-35.999988, 4.428118)
    right_relief_bottom = (c + 35.730716, 4.394996)
    outer_bottom = (c + d, wing_bottom)
    # The left master is not an exact mirror: its outer step and drill row
    # have their own edge setbacks before the whole pattern is reflected.
    outer_top = (rt + e + (0.002713 if left else 0), step)
    step_inside = (rt + _RELIEF, step)
    contour = (
        (tab_x + c, top + _FLANGE),
        (tab_x, top + _FLANGE),
        (tab_x, top),
        (lt - _RELIEF, top),
        (lt, a),
        (lt - _RELIEF, a - _RELIEF),
        left_lip_top,
        (left_lip_top[0] - _FLANGE, left_lip_top[1]),
        (left_lip_bottom[0] - _FLANGE, left_lip_bottom[1]),
        left_lip_bottom,
        (-_NOTCH_TIP_X, _NOTCH_TIP_Y),
        (0.0, 0.0),
        (_RELIEF, -_RELIEF),
        (c - _RELIEF, -_RELIEF),
        (c, 0.0),
        (c + _NOTCH_TIP_X, _NOTCH_TIP_Y),
        right_relief_bottom,
        outer_bottom,
        outer_top,
        step_inside,
        (rt + _RELIEF, a - _RELIEF),
        (rt, a),
        (rt + _RELIEF, top),
        (tab_x + c, top),
    )
    grooves = (
        ((0.0, 0.0), (lt, top), (rt, top), (c, 0.0)),
        ((lt, a), (rt, a)),
        (right_relief_bottom, (c, 0.0), (0.0, 0.0), left_lip_bottom, contour[5]),
    )

    top_right_holes = ((rt + 10.950747, a - 25.056101), (rt + 11.168315, a + 24.852253))
    outer_row = list(
        _drill_row(
            (
                outer_bottom[0] - (27.361750 if left else 27.936094),
                wing_bottom + 102.126655,
            ),
            (outer_top[0] - 27.589878, step - 87.878160),
            5,
        )
    )
    # The central pair have a small, measured CAD offset from their row pitch.
    mid_x, mid_y = outer_row[2]
    outer_row[2] = (mid_x + (-0.000012 if left else 0.000018), mid_y - 0.009657)
    inner_x = step_inside[0] + 29
    inner_row = list(
        _drill_row((inner_x, wing_bottom + 102.5), (inner_x, step - 87.5), 5)
    )
    mid_x, mid_y = inner_row[2]
    inner_row[2] = (mid_x, mid_y - 0.009657)
    left_row = _drill_row(
        (left_lip_bottom[0] - _FLANGE / 2 - 0.001546, left_lip_bottom[1] + 100),
        (left_lip_top[0] - _FLANGE / 2 + 0.000013, left_lip_top[1] - 100),
        6,
    )
    holes = (
        (-26.203904, -7.815556),
        (24.852259, -11.168321),
        (c - 25.056107, -10.950753),
        (c + 26.028090, -8.056346),
        *top_right_holes,
        (lt - 10.943886, a - 25.049241),
        (lt - 11.147734, a + 24.831673),
        *outer_row,
        (c + 127.5, wing_bottom + 15),
        *inner_row,
        *left_row,
    )
    marking_origin = (c / 2 + 0.603369, a / 2 - 191.859077)
    if left:

        def reflect(point: Point) -> Point:
            return (-point[0], point[1])

        contour = tuple(map(reflect, contour))
        grooves = tuple(tuple(map(reflect, path)) for path in grooves)
        holes = tuple(map(reflect, holes))
        marking_origin = reflect(marking_origin)

    pattern = AkpPattern(
        contour=contour,
        grooves=grooves,
        holes=holes,
        countersinks=(),
        marking_origin=marking_origin,
    )
    _validate_pattern(pattern)
    return pattern


def _top_drill_row_x(first: float, last: float, correction: float) -> tuple[float, ...]:
    """Six holes; the first interval is longer than the four following it."""
    second = first + (last - first) / 5 + correction
    return (first, *(second + (last - second) * index / 4 for index in range(5)))


def build_top_akp(dims: dict[str, float]) -> AkpPattern:
    """Build with X along A, Y along F, the lower left groove end at (0, 0)."""
    _validate_dimensions(dims)
    a, d, e, f = (dims[key] for key in ("А", "D", "Е", "F"))
    if a <= 201 or f <= 2 * _RELIEF or min(d, e) <= 40:
        raise ValueError(
            "АКП: dimensions are too small for the fixed reliefs or drill rows"
        )

    tab = 3.0
    skirt_join = -40.0
    # The dimension D uses a datum ~0.202 mm below the actual cut endpoint.
    lower_left = (-tab, -e)
    lower_right = (a + tab, -d + 0.2023878)
    r = _RELIEF
    cap = f + r + _FLANGE
    contour = (
        lower_left,
        lower_right,
        (a + tab, skirt_join),
        (a, skirt_join),
        (a, -r),
        (a + r, -r),
        (a, 0.0),
        (a + r, r),
        (a + r, f - r),
        (a, f),
        (a + r, f + r),
        (a, f + r),
        (a, cap),
        (0.0, cap),
        (0.0, f + r),
        (-r, f + r),
        (0.0, f),
        (-r, f - r),
        (-r, r),
        (0.0, 0.0),
        (-r, -r),
        (0.0, -r),
        (0.0, skirt_join),
        (-tab, skirt_join),
    )
    grooves = (
        ((0.0, 0.0), (a, 0.0)),
        ((0.0, f), (a, f)),
        ((a, -r), (a, f + r), (0.0, f + r), (0.0, -r)),
    )
    end_holes = (
        (-10.9507592, f - 25.0560885),
        (-11.1683274, f + 24.8522653),
        (-10.9507468, -25.0561009),
        (-11.168315, 24.8522529),
        (a + 10.9507468, f - 25.0561009),
        (a + 11.168315, f + 24.8522529),
        (a + 10.9507468, -25.0561009),
        (a + 11.168315, 24.8522529),
    )
    outer_row = tuple(
        (
            x,
            lower_left[1]
            + (lower_right[1] - lower_left[1]) * (x + tab) / (a + 2 * tab)
            + 27.4939086,
        )
        for x in _top_drill_row_x(97.6504871, a - 96.3546562, 7.6022622)
    )
    inner_row = tuple(
        (x, -65.0) for x in _top_drill_row_x(94.3067466, a - 99.6932534, 7.6022837)
    )
    pattern = AkpPattern(
        contour=contour,
        grooves=grooves,
        holes=(*end_holes, *outer_row, *inner_row),
        countersinks=(),
        marking_origin=(a / 2 - 97.7433051, f / 2 + 40.7851972),
        marking_direction=(1.0, 0.0),
    )
    _validate_pattern(pattern)
    return pattern
