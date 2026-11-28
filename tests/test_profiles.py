"""Synthetic/rule-level cases for the profile builders (SPEC.md §4.2, §4.4).

Real-fixture-derived expected values are locked in tests/test_geometry_golden.py
instead — see that file's docstring for the review/freeze note.
"""

import pytest

from param_dxf.bend_allowance import NoBendAllowance
from param_dxf.profiles import (
    build_cassette3_profile,
    build_cassette4_profile,
    build_otkos_profile,
    build_profile,
)

NO_BEND = NoBendAllowance()


def test_build_cassette3_profile_synthetic() -> None:
    dims = {"А": 300.0, "Б": 40.0, "В": 50.0, "L": 1205.0}
    profile = build_cassette3_profile(dims, NO_BEND)
    assert profile.contour == [(0.0, 0.0), (1205.0, 0.0), (1205.0, 390.0), (0.0, 390.0)]
    assert profile.bend_lines == [
        ((0.0, 300.0), (1205.0, 300.0)),
        ((0.0, 340.0), (1205.0, 340.0)),
    ]


def test_build_cassette4_profile_synthetic() -> None:
    dims = {"Г": 100.0, "А": 290.0, "Б": 100.0, "В": 100.0, "L": 1420.0}
    profile = build_cassette4_profile(dims, NO_BEND)
    assert profile.contour == [(0.0, 0.0), (1420.0, 0.0), (1420.0, 590.0), (0.0, 590.0)]
    assert profile.bend_lines == [
        ((0.0, 100.0), (1420.0, 100.0)),
        ((0.0, 390.0), (1420.0, 390.0)),
        ((0.0, 490.0), (1420.0, 490.0)),
    ]


def test_build_otkos_profile_matches_reference_dxf() -> None:
    # SPEC.md §4.3/§4.3.1 example row. Every vertex/bend-line coordinate here
    # was verified with scripts/compare_dxf.py against the technologist's
    # real exampledtf.dxf (crop/dust layers) and matches exactly (0.0 mm),
    # including the far-end insert (once a one-off drafting anomaly, now
    # confirmed a real, parametrized part feature) — see
    # tests/test_geometry_golden.py's otkos section for the actual
    # against-the-DXF comparison.
    dims = {
        "А1": 165.0, "В1": 205.0, "В2": 330.0,
        "L1": 1675.0, "L2": 2000.0, "L3": 2000.0, "К": 40.0, "J": 30.0,
    }
    profile = build_otkos_profile(dims, NO_BEND)
    assert profile.contour == [
        (0.0, 0.0),
        (0.0, 165.0),
        (40.0, 205.0),
        (0.0, 245.0),
        (0.0, 575.0),
        (40.0, 535.0),
        (80.0, 575.0),
        (2000.0, 575.0),
        (2040.0, 535.0),
        (2080.0, 575.0),
        (2080.0, 535.0),
        (2110.0, 535.0),
        (2110.0, 245.0),
        (2080.0, 245.0),
        (2040.0, 205.0),
        (2080.0, 165.0),
        (1715.0, 165.0),
        (1715.0, 0.0),
    ]
    assert profile.bend_lines == [
        ((40.0, 205.0), (2040.0, 205.0)),
        ((0.0, 535.0), (2080.0, 535.0)),
        ((40.0, 0.0), (40.0, 535.0)),
        ((2040.0, 165.0), (2040.0, 535.0)),
        ((2080.0, 535.0), (2080.0, 245.0)),
    ]


def test_build_otkos_profile_k_and_j_are_read_per_row() -> None:
    # SPEC.md §4.3.1: К/J were a single fixed tooling constant before the
    # technologist confirmed both vary per order — this locks in that they
    # now come from `dims`, not a config default.
    dims = {
        "А1": 165.0, "В1": 205.0, "В2": 330.0,
        "L1": 1675.0, "L2": 2000.0, "L3": 2000.0, "К": 10.0, "J": 5.0,
    }
    profile = build_otkos_profile(dims, NO_BEND)
    assert profile.contour[2] == (10.0, 205.0)  # relief vertex moves with K
    assert profile.bend_lines[1][0] == (0.0, 205.0 + 330.0)  # (0, width - K): flush to the edge
    # insert vertices move with both K and J
    assert profile.contour[9] == (2000.0 + 10.0 + 10.0, 205.0 + 330.0 + 10.0)
    assert profile.contour[11] == (2000.0 + 10.0 + 10.0 + 5.0, 205.0 + 330.0 + 10.0 - 10.0)


def test_build_profile_unknown_type_raises_not_implemented() -> None:
    with pytest.raises(NotImplementedError):
        build_profile("mystery_type", {}, NO_BEND)
