"""Golden tests for cassette_3/cassette_4 geometry against the real order
sheets in tests/fixtures/ (SPEC.md §4.2, §4.4).

Expected (length, total_width, bend_offsets) per row were computed by the
v1 "flat sum" profile builders, then reviewed row-by-row by the user against
the source spreadsheets — cross-checked as a rendered contact sheet plus a
readback of the actual APPROX text/layer/side-mirroring behavior of one
generated DXF — and confirmed correct before being locked in here. Do not
hand-edit expected values without a fresh review — see test_profiles.py for
synthetic/rule-level cases derived directly from the spec instead.

otkos's golden test is different in kind: SPEC.md §4.3's stepped profile was
fitted directly against a technologist-supplied reference DXF
(`tests/fixtures/otkos_reference.dxf`, copied byte-for-byte from
`input xlsx/new otkos data/exampledtf.dxf`), cross-checked with
`scripts/compare_dxf.py`. Rather than hardcode a snapshot of our own output
as "golden" (which a formula regression could drift away from unnoticed if
someone updated the snapshot alongside it), the test below reads that
reference file's `crop`/`dust` layers directly and compares our generated
profile against it, vertex-for-vertex and bend-segment-for-segment — with
one redundant collinear point (a CAD export artifact, not a real geometry
feature) explicitly excluded, not silently tolerated by a loose comparison.
What was originally a one-off 40x30 corner anomaly (SPEC.md §4.3 open
questions) is now modeled exactly, as a confirmed, parametrized far-end
insert (SPEC.md §4.3.1) — so it's no longer excluded here either.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf

from param_dxf.bend_allowance import NoBendAllowance
from param_dxf.parser import parse_workbook
from param_dxf.profiles import build_profile, build_otkos_profile

NO_BEND = NoBendAllowance()

# (length, total_width, bend_offsets), in sheet row order, for every row of
# tests/fixtures/298.xlsx (cassette_3: bends at y=А and y=А+Б).
_298_EXPECTED = [
    (1205.0, 390.0, [300.0, 340.0]),
    (600.0, 410.0, [320.0, 360.0]),
    (600.0, 410.0, [320.0, 360.0]),
    (1205.0, 400.0, [310.0, 350.0]),
    (595.0, 400.0, [310.0, 350.0]),
    (595.0, 400.0, [310.0, 350.0]),
    (1205.0, 400.0, [310.0, 350.0]),
    (1485.0, 400.0, [310.0, 350.0]),
    (1210.0, 380.0, [290.0, 330.0]),
    (595.0, 400.0, [310.0, 350.0]),
    (595.0, 400.0, [310.0, 350.0]),
    (1210.0, 400.0, [310.0, 350.0]),
    (1490.0, 405.0, [315.0, 355.0]),
    (1205.0, 390.0, [300.0, 340.0]),
    (1500.0, 405.0, [315.0, 355.0]),
    (1200.0, 400.0, [310.0, 350.0]),
    (600.0, 400.0, [310.0, 350.0]),
    (600.0, 400.0, [310.0, 350.0]),
]

# Same, for tests/fixtures/299.xlsx (cassette_4: bends at y=Г, y=Г+А, y=Г+А+Б).
_299_EXPECTED = [
    (1420.0, 590.0, [100.0, 390.0, 490.0]),
    (1710.0, 580.0, [100.0, 400.0, 500.0]),
    (1410.0, 585.0, [100.0, 390.0, 490.0]),
    (1420.0, 605.0, [100.0, 410.0, 510.0]),
    (1705.0, 585.0, [100.0, 400.0, 500.0]),
]


def _assert_matches(profile, length: float, width: float, bend_offsets: list[float]) -> None:
    assert profile.contour == [(0.0, 0.0), (length, 0.0), (length, width), (0.0, width)]
    assert [p1[1] for p1, _ in profile.bend_lines] == bend_offsets


def test_cassette3_profiles_match_reviewed_table_for_298xlsx(local_reference) -> None:
    result = parse_workbook(local_reference("298.xlsx"))
    parts = result.sheets[0].parts
    assert len(parts) == len(_298_EXPECTED)
    for part, (length, width, bend_offsets) in zip(parts, _298_EXPECTED):
        assert part.part_type == "cassette_3"
        profile = build_profile(part.part_type, part.dimensions, NO_BEND)
        _assert_matches(profile, length, width, bend_offsets)


def test_cassette4_profiles_match_reviewed_table_for_299xlsx(local_reference) -> None:
    result = parse_workbook(local_reference("299.xlsx"))
    parts = result.sheets[0].parts
    assert len(parts) == len(_299_EXPECTED)
    for part, (length, width, bend_offsets) in zip(parts, _299_EXPECTED):
        assert part.part_type == "cassette_4"
        profile = build_profile(part.part_type, part.dimensions, NO_BEND)
        _assert_matches(profile, length, width, bend_offsets)


# --- otkos: golden test against the reference DXF itself ---------------
# The reference file's raw X is our "width" axis and raw Y is our "length"
# axis (opposite of our (length, width) convention — see SPEC.md §4.3 §
# "Транспонирование") — so every point read from it is swapped to (y, x)
# before comparing against our own contour/bend-line coordinates.
_TOLERANCE_MM = 0.5

# One reference vertex is a redundant collinear point on the near edge (no
# direction change — sits exactly between two real vertices), a CAD export
# artifact rather than a geometry feature. The far-end insert vertices are
# no longer excluded: SPEC.md §4.3.1 models them exactly.
_EXCLUDED_REFERENCE_VERTICES = {
    (0.0, 145.0),
}


def _read_reference_otkos(
    path: Path,
) -> tuple[
    list[tuple[float, float]], list[tuple[tuple[float, float], tuple[float, float]]]
]:
    """(cut_vertices, bend_segments) from otkos_reference.dxf's `crop`/`dust`
    layers, transposed to our (length, width) axis convention and shifted so
    the near/В1 corner sits at (0, 0) — matching `build_otkos_profile`'s
    local coordinate system."""
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()

    raw_cut: list[tuple[float, float]] = []
    raw_bend_segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for entity in msp:
        if entity.dxftype() != "POLYLINE":
            continue
        points = [(v.dxf.location.x, v.dxf.location.y) for v in entity.vertices]
        if entity.dxf.layer == "crop":
            raw_cut = points
        elif entity.dxf.layer == "dust":
            raw_bend_segments.extend(zip(points, points[1:]))

    anchor_x = min(x for x, _ in raw_cut)
    anchor_y = min(y for _, y in raw_cut)

    def to_local(point: tuple[float, float]) -> tuple[float, float]:
        x, y = point
        return (y - anchor_y, x - anchor_x)  # transpose + shift to origin

    cut_vertices = [to_local(p) for p in raw_cut]
    bend_segments = [(to_local(p1), to_local(p2)) for p1, p2 in raw_bend_segments]
    return cut_vertices, bend_segments


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def test_otkos_profile_matches_reference_dxf_vertices(local_reference) -> None:
    ref_vertices, _ = _read_reference_otkos(local_reference("otkos_reference.dxf"))
    dims = {
        "А1": 165.0, "В1": 205.0, "В2": 330.0,
        "L1": 1675.0, "L2": 2000.0, "L3": 2000.0, "К": 40.0, "J": 30.0,
    }
    ours = build_otkos_profile(dims, NO_BEND).contour

    # The excluded point (one collinear artifact) is dropped from the
    # reference set entirely, in both directions — not just "reference
    # doesn't need a match", but also "candidate can't claim a match here
    # either". Without the second half, a bug that introduced a bogus vertex
    # of our own near that exact point would silently "match" it and pass —
    # this way it has nothing left to match against.
    real_ref_vertices = [
        ref for ref in ref_vertices
        if not any(_dist(ref, excluded) <= _TOLERANCE_MM for excluded in _EXCLUDED_REFERENCE_VERTICES)
    ]

    # Every one of our vertices must land on some *real* reference vertex.
    for point in ours:
        distances = [_dist(point, ref) for ref in real_ref_vertices]
        assert min(distances) <= _TOLERANCE_MM, f"{point} has no match in reference (closest {min(distances):.1f}mm)"

    # Every real reference vertex must be reproduced by our contour.
    for ref in real_ref_vertices:
        distances = [_dist(ref, point) for point in ours]
        assert min(distances) <= _TOLERANCE_MM, (
            f"reference vertex {ref} not reproduced (closest {min(distances):.1f}mm) — "
            "if this is a new, intentional simplification, add it to _EXCLUDED_REFERENCE_VERTICES "
            "with a SPEC.md §4.3 note; otherwise the formula regressed"
        )


def test_otkos_profile_matches_reference_dxf_bend_lines(local_reference) -> None:
    _, ref_segments = _read_reference_otkos(local_reference("otkos_reference.dxf"))
    ref_endpoints = [p for seg in ref_segments for p in seg]
    dims = {
        "А1": 165.0, "В1": 205.0, "В2": 330.0,
        "L1": 1675.0, "L2": 2000.0, "L3": 2000.0, "К": 40.0, "J": 30.0,
    }
    ours = build_otkos_profile(dims, NO_BEND).bend_lines

    for p1, p2 in ours:
        for point in (p1, p2):
            distances = [_dist(point, ref) for ref in ref_endpoints]
            assert min(distances) <= _TOLERANCE_MM, f"{point} has no reference bend endpoint nearby"
