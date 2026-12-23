"""АКП flat patterns (SPEC §4.5), in millimetres."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations, pairwise
from math import ceil, cos, dist, isfinite, sin, tau

from ezdxf.math import bulge_to_arc

from param_dxf.geometry import Point, point_in_polygon
from param_dxf.types_registry import AKP_FACE_HEIGHT

# Offsets of the right-hand pattern measured from local fold/cut landmarks.
# Keep the small asymmetries of the CAD master rather than silently squaring it.
_RELIEF = 36.0
_FLANGE = 25.0
_CAP_FLANGE = 27.0
_TOP_SHEAR = -0.015644
_TOP_TAB_SHIFT = 0.0298805
_NOTCH_TIP_X = 40.118958
_NOTCH_TIP_Y = -31.344365
_SMALL_HOLE = 5.5
_LARGE_HOLE = 11.0
_RELIEF_BULGE = 0.668178637919
_TOP_CAP_BULGE = 0.668178513365
# At the measured radii, chordal error from this angular step is below 0.001 mm.
_ARC_CHECK_STEP = tau / 160
_ARC_CHECK_MARGIN = 0.001


@dataclass(frozen=True)
class Hole:
    center: Point
    diameter: float


@dataclass(frozen=True)
class AkpPattern:
    contour: tuple[Point, ...]
    grooves: tuple[tuple[Point, ...], ...]  # open paths on dast
    holes: tuple[Hole, ...]
    marking_origin: Point
    arcs: tuple[tuple[int, float], ...]  # start vertex index and signed bulge
    marking_direction: Point = (0.0, 1.0)
    marking_attachment: int = 1  # MTEXT: top-left

    @property
    def cut_vertices(self) -> tuple[tuple[float, float, float], ...]:
        bulges = dict(self.arcs)
        return tuple(
            (x, y, bulges.get(index, 0.0)) for index, (x, y) in enumerate(self.contour)
        )

    def translated(self, dx: float, dy: float) -> AkpPattern:
        """Move every feature together without changing its orientation."""

        def place(point: Point) -> Point:
            return point[0] + dx, point[1] + dy

        return AkpPattern(
            contour=tuple(map(place, self.contour)),
            grooves=tuple(tuple(map(place, path)) for path in self.grooves),
            holes=tuple(Hole(place(hole.center), hole.diameter) for hole in self.holes),
            marking_origin=place(self.marking_origin),
            arcs=self.arcs,
            marking_direction=self.marking_direction,
            marking_attachment=self.marking_attachment,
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
    centers = [hole.center for hole in pattern.holes]
    if not all(
        isfinite(value) for point in (*pattern.contour, *centers) for value in point
    ):
        raise ValueError("АКП: dimensions exceed the coordinate range")
    if len(set(pattern.contour)) != len(pattern.contour):
        raise ValueError("АКП: dimensions produce a degenerate cut contour")
    outline: list[Point] = []
    curved_edges: list[bool] = []
    vertices = pattern.cut_vertices
    for (x, y, bulge), (end_x, end_y, _) in pairwise((*vertices, vertices[0])):
        start, end = (x, y), (end_x, end_y)
        outline.append(start)
        curved_edges.append(bool(bulge))
        if bulge:
            center, first, last, radius = bulge_to_arc(start, end, bulge)
            sweep = (last - first) % tau
            if bulge < 0:
                first, sweep = last, -sweep
            segments = ceil(abs(sweep) / _ARC_CHECK_STEP)
            for index in range(1, segments):
                angle = first + sweep * index / segments
                outline.append(
                    (center.x + radius * cos(angle), center.y + radius * sin(angle))
                )
                curved_edges.append(True)
    edges = list(pairwise((*outline, outline[0])))
    if any(
        _segments_cross(*edge, *other)
        for i, edge in enumerate(edges)
        for j, other in enumerate(edges)
        if i + 1 < j and not (i == 0 and j == len(edges) - 1)
    ):
        raise ValueError("АКП: dimensions produce a self-intersecting cut contour")

    for hole in pattern.holes:
        radius = hole.diameter / 2
        if not point_in_polygon(hole.center, outline) or any(
            _edge_distance(hole.center, p, q)
            < radius + (_ARC_CHECK_MARGIN if curved else 0)
            for (p, q), curved in zip(edges, curved_edges, strict=True)
        ):
            raise ValueError("АКП: a hole does not fit inside the cut contour")
    if any(
        dist(a.center, b.center) < (a.diameter + b.diameter) / 2
        for a, b in combinations(pattern.holes, 2)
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
    """F locates the outer wing corner; F2 locates the inner corner and relief holes."""
    _validate_dimensions(dims)
    a, b, c, d, e, f = (dims[key] for key in ("А", "В", "С", "D", "Е", "F"))
    f2 = dims.get(AKP_FACE_HEIGHT, f)
    revised = AKP_FACE_HEIGHT in dims
    step = a - f
    face_step = a - f2
    wing_bottom = step - b
    if (
        c <= 2 * _RELIEF
        or min(f, f2) <= _RELIEF
        or b <= 190.005
        or min(step, face_step) <= 0
    ):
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
    # In the revised master the lower cut moved 2 mm while the drill datum
    # stayed in place. The outer cut endpoint also has a measured lateral offset.
    wing_hole_datum = wing_bottom - 2 if revised else wing_bottom
    bottom_cut_offset = (0.002401289 if left else -0.003644278) if revised else 0
    outer_bottom = (c + d + bottom_cut_offset, wing_bottom)
    # The left master is not an exact mirror: its outer step and drill row
    # have their own edge setbacks before the whole pattern is reflected.
    outer_top = (rt + e + (0.002713 if left else 0), step)
    step_inside = (rt + _RELIEF, face_step)
    if left:
        relief_end = (-36.015631359, a - 29.567555)
        head_arc = ((-29.517362311, top), (-31.420661, a + 31.404969))
        tail_arc = (-31.467180166, a - 31.451585353)
    else:
        relief_end = (-36.015631359, a - 29.750323248)
        head_arc = ((-29.870124844, top), (-31.670102, a + 31.654409))
        tail_arc = (-31.596416706, a - 31.580821893)
    contour = (
        relief_end,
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
        (tab_x + c, top + _CAP_FLANGE),
        (tab_x, top + _CAP_FLANGE),
        (tab_x, top),
        *head_arc,
        (lt, a),
        tail_arc,
    )
    grooves = (
        ((0.0, 0.0), (lt, top), (rt, top), (c, 0.0)),
        ((lt, a), (rt, a)),
        (right_relief_bottom, (c, 0.0), (0.0, 0.0), left_lip_bottom, relief_end),
    )

    top_right_holes = ((rt + 10.950747, a - 25.056101), (rt + 11.168315, a + 24.852253))
    outer_row = list(
        _drill_row(
            (
                c + d - (27.361750 if left else 27.936094),
                wing_hole_datum + 102.126655,
            ),
            (outer_top[0] - 27.589878, step - 87.878160),
            5,
        )
    )
    # The central hole has a small, measured CAD offset from its row pitch.
    mid_x, mid_y = outer_row[2]
    outer_row[2] = (mid_x + (-0.000012 if left else 0.000018), mid_y - 0.009657)
    # The left master keeps the intermediate pitch on the face datum;
    # its uppermost hole follows the short edge with the original setback.
    face_extension = step - face_step if left else 0
    lip_end = (left_lip_top[0] - _FLANGE / 2 + 0.000013, left_lip_top[1] - 100)
    lip_row = _drill_row(
        (left_lip_bottom[0] - _FLANGE / 2 - 0.001546, left_lip_bottom[1] + 100),
        (lip_end[0], lip_end[1] + face_extension),
        6,
    )
    small_holes = (
        (-26.203904, -7.815556),
        (24.852259, -11.168321),
        (c - 25.056107, -10.950753),
        (c + 26.028090, -8.056346),
        *top_right_holes,
        (lt - 10.943886, a - 25.049241),
        (lt - 11.147734, a + 24.831673),
        *outer_row,
        *lip_row[:-1],
        lip_end,
        (c + 64.467605180, wing_hole_datum + 6.884241010),
        (
            c + d - (64.483468297 if left else 64.519895845),
            wing_hole_datum + (20.281098503 if left else 20.276408260),
        ),
    )
    large_holes = (
        (rt + 11.168591267, face_step + 24.851927666),
        (rt + 25.056377144, face_step + 10.950421599),
    )
    arcs = ((22, _RELIEF_BULGE), (25, -_RELIEF_BULGE))
    marking_origin = (c / 2 + 0.603369, (a + face_extension) / 2 - 191.859077)
    if left:

        def reflect(point: Point) -> Point:
            return (-point[0], point[1])

        contour = tuple(map(reflect, contour))
        grooves = tuple(tuple(map(reflect, path)) for path in grooves)
        small_holes = tuple(map(reflect, small_holes))
        large_holes = tuple(map(reflect, large_holes))
        marking_origin = reflect(marking_origin)
        arcs = tuple((index, -bulge) for index, bulge in arcs)

    pattern = AkpPattern(
        contour=contour,
        grooves=grooves,
        holes=tuple(Hole(center, _SMALL_HOLE) for center in small_holes)
        + tuple(Hole(center, _LARGE_HOLE) for center in large_holes),
        marking_origin=marking_origin,
        arcs=arcs,
        marking_attachment=7 if left and revised else 1,  # 7 is bottom-left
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
    cap = f + r + _CAP_FLANGE
    cap_left = (29.962983269, f + r)
    cap_right = (a - 29.501843786, f + r)
    contour = (
        (a + 31.222464202, f + 31.222464202),
        (a, f),
        (a - 31.405106044, f + 31.405106045),
        cap_right,
        (a, f + r),
        (a, cap),
        (0.0, cap),
        (0.0, f + r),
        cap_left,
        (31.731180899, f + 31.731180901),
        (0.0, f),
        (-31.736961604, f + 31.736961605),
        (-r, f + 29.971153285),
        (-r, r),
        (0.0, 0.0),
        (-r, -r),
        (0.0, -r),
        (0.0, skirt_join),
        (-tab, skirt_join),
        lower_left,
        lower_right,
        (a + tab, skirt_join),
        (a, skirt_join),
        (a, -r),
        (a + r, -r),
        (a, 0.0),
        (a + r, r),
        (a + r, f + 29.243544079),
    )
    grooves = (
        ((0.0, 0.0), (a, 0.0)),
        (cap_left, cap_right),
        ((a, -r), (a, f), (-r, f)),
        ((0.0, f), (0.0, -r)),
        ((a, f), (a + r, f)),
    )
    end_holes = (
        (-10.9507468, -25.0561009),
        (-11.168315, 24.8522529),
        (a + 10.9507468, -25.0561009),
        (a + 11.168315, 24.8522529),
        (25.049240767, f + 10.943886739),
        (-24.831672611, f + 11.147734702),
        (a - 25.049240767, f + 10.943886739),
        (a + 24.831672611, f + 11.147734702),
    )
    large_holes = (
        (-10.951023104, f - 25.056377127),
        (-24.861619295, f - 11.147788895),
        (a + 10.951023104, f - 25.056377127),
        (a + 24.861619304, f - 11.147788878),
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
    inner_row = _drill_row((94.306746621, -10.0), (a - 99.693253377, -10.0), 4)
    pattern = AkpPattern(
        contour=contour,
        grooves=grooves,
        holes=tuple(
            Hole(center, _SMALL_HOLE) for center in (*end_holes, *outer_row, *inner_row)
        )
        + tuple(Hole(center, _LARGE_HOLE) for center in large_holes),
        marking_origin=(a / 2 - 97.7433051, f / 2 + 40.7851972),
        arcs=(
            (2, -_TOP_CAP_BULGE),
            (8, -_TOP_CAP_BULGE),
            (11, _RELIEF_BULGE),
            (27, _RELIEF_BULGE),
        ),
        marking_direction=(1.0, 0.0),
    )
    _validate_pattern(pattern)
    return pattern
