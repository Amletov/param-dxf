"""Per-product-type profile builders (SPEC.md §4).

v1 mode (§4.2): every type is treated as an already-flat pattern, dimension
values substituted directly into the profile with no bend-allowance
calculation. For `cassette_3`/`cassette_4` this is the confirmed interim
simplification of §4.4 — the profile is a single `L`-long rectangle, its
width the straight sum of the type's face dimensions in registry order
(`types_registry.py`), with one bend line at every running cumulative
offset except the last (N faces -> N-1 internal bends).

`otkos` (SPEC.md §4.3) is real flat-pattern geometry (not an approximation
like the cassette types), built from a technologist-supplied DXF + photos:
a stepped ("Г"-shaped) strip with a corner relief and a far-end insert
(SPEC.md §4.3.1), both sized from per-row input (`К`, `J`) rather than a
fixed config constant — confirmed by the technologist to vary per order.
"""

from __future__ import annotations

from param_dxf.bend_allowance import BendAllowanceMethod
from param_dxf.geometry import Profile

# Face order along the width axis, matching types_registry.py's column order
# for each type (confirmed against the embedded isometric PNGs — see the
# geometry plan). Bend lines sit at every cumulative offset except the last.
_CASSETTE_3_FACES = ("А", "Б", "В")
_CASSETTE_4_FACES = ("Г", "А", "Б", "В")


def _build_strip_profile(
    dims: dict[str, float], face_order: tuple[str, ...], bend: BendAllowanceMethod
) -> Profile:
    length = dims["L"]
    widths = [dims[face] for face in face_order]

    # Bend-allowance call site: v1 wires in NoBendAllowance, whose reduction
    # is always 0.0, so `widths` is used as-is (SPEC.md §4.2). A future real
    # method plugs in here without this loop's shape changing.
    reduced_widths = [
        w - bend.flange_reduction(outer_dim=w, thickness=0.0, radius=0.0)
        for w in widths
    ]

    offsets = [0.0]
    for w in reduced_widths:
        offsets.append(offsets[-1] + w)
    total_width = offsets[-1]

    contour: list[tuple[float, float]] = [
        (0.0, 0.0),
        (length, 0.0),
        (length, total_width),
        (0.0, total_width),
    ]
    bend_lines = [((0.0, y), (length, y)) for y in offsets[1:-1]]

    return Profile(contour=contour, bend_lines=bend_lines)


def build_cassette3_profile(dims: dict[str, float], bend: BendAllowanceMethod) -> Profile:
    return _build_strip_profile(dims, _CASSETTE_3_FACES, bend)


def build_cassette4_profile(dims: dict[str, float], bend: BendAllowanceMethod) -> Profile:
    return _build_strip_profile(dims, _CASSETTE_4_FACES, bend)


def build_otkos_profile(dims: dict[str, float], bend: BendAllowanceMethod) -> Profile:
    """SPEC.md §4.3: a stepped ("Г"-shaped) strip, fitted directly against a
    technologist-supplied reference DXF (`scripts/compare_dxf.py` against
    `input xlsx/new otkos data/exampledtf.dxf`). `bend` is accepted for a
    consistent builder signature but unused — otkos's dimensions are already
    a flat pattern (SPEC.md §4.2), unlike the cassette types' approximation.

    `К` (corner relief) and `J` (SPEC.md §4.3.1: the far-end insert's
    outward extent) are read from the row, not a config constant — the
    technologist confirmed both vary per order, unlike the pressing/tooling
    constants in SPEC.md §5. `L2` and `L3` are required to be equal; a
    diverging pair has no confirmed geometry (no second sample exists to
    derive it from) and is rejected as a row-level error by the parser
    (SPEC.md §8) before a part ever reaches this function — this builder
    does not re-check it.

    The second bend line's far end is rerouted through the insert too
    (SPEC.md §4.3.1) — confirmed against the reference DXF's `dust` layer,
    which the CUT-only fit against the reference didn't originally cover.
    Its *near* end runs flush to the length=0 edge (no `K` inset, unlike
    every other bend line) — confirmed by the technologist as a real rule
    for this part shape, not an export one-off (SPEC.md §10.1's former open
    question #2, now closed).
    """
    del bend  # otkos values are already a flat pattern; no reduction to apply
    b1 = dims["В1"]
    b2 = dims["В2"]
    a1 = dims["А1"]
    l1 = dims["L1"]
    l2 = dims["L2"]
    l3 = dims["L3"]
    k = dims["К"]
    j = dims["J"]

    width = b1 + b2 + k
    step_x = l1 + k
    main_bend_far_x = l2 + k
    second_bend_far_x = l3 + k
    # SPEC.md §4.3.1: a confirmed real part feature (not a drafting one-off)
    # replacing what used to be a single diagonal relief at
    # (second_bend_far_x, width - k) — a rectangular tab of width K and
    # length J, offset by another K beyond that point.
    insert_near_x = second_bend_far_x + k
    insert_far_x = insert_near_x + j

    contour: list[tuple[float, float]] = [
        (0.0, 0.0),
        (0.0, b1 - k),
        (k, b1),  # relief: main bend line reaching the near-end edge
        (0.0, b1 + k),
        (0.0, width),
        (k, width - k),  # relief: second bend line reaching the near-end edge
        (2 * k, width),
        (l3, width),
        (second_bend_far_x, width - k),  # mirror of the above, far end
        (insert_near_x, width),  # insert: back up to the top edge
        (insert_near_x, width - k),  # insert: down by K
        (insert_far_x, width - k),  # insert: out by J
        (insert_far_x, b1 + k),  # insert: down to the near-tab's relief level
        (insert_near_x, b1 + k),  # insert: back in by J
        (main_bend_far_x, b1),  # bridge over to the main bend line's far end
        (main_bend_far_x + k, a1),  # relief: main bend line reaching the tab edge
        (step_x, a1),  # down the tab's near edge to the step
        (step_x, 0.0),  # step down to the near/В1-side edge
    ]
    bend_lines = [
        ((k, b1), (main_bend_far_x, b1)),
        # SPEC.md §4.3.1: far end extended by K to insert_near_x (matching
        # the reference dust layer), and the near end runs flush to the
        # length=0 edge (0.0, not k) — both confirmed against/by the
        # technologist, unlike the main bend line's K-inset near end above.
        ((0.0, width - k), (insert_near_x, width - k)),
        ((k, 0.0), (k, width - k)),  # short cross-line at the near end
        ((main_bend_far_x, a1), (main_bend_far_x, width - k)),  # short cross-line, far end
        # SPEC.md §4.3.1: second bend line's continuation down through the
        # insert, to the same width level (B1 + K) the tab-side relief uses.
        ((insert_near_x, width - k), (insert_near_x, b1 + k)),
    ]
    return Profile(contour=contour, bend_lines=bend_lines)


PROFILE_BUILDERS = {
    "otkos": build_otkos_profile,
    "cassette_3": build_cassette3_profile,
    "cassette_4": build_cassette4_profile,
}

_FACE_ORDER = {
    "cassette_3": _CASSETTE_3_FACES,
    "cassette_4": _CASSETTE_4_FACES,
}

# Registered types whose output is currently an accepted approximation (no
# bend-allowance calc yet, SPEC.md §4.2/§5) rather than exact geometry.
# `otkos` is exact geometry from the table values (with the v1 simplifications
# noted in SPEC.md §4.3), so it is deliberately not in this set.
APPROX_TYPES = frozenset({"cassette_3", "cassette_4"})


def total_width(part_type: str, dims: dict[str, float]) -> float:
    """A part's total Y-extent (profile width) — what the profile writer needs to
    mirror correctly."""
    if part_type == "otkos":
        return dims["В1"] + dims["В2"] + dims["К"]
    faces = _FACE_ORDER.get(part_type)
    if faces is None:
        raise NotImplementedError(f"no face order registered for product type {part_type!r}")
    return sum(dims[face] for face in faces)


def build_profile(part_type: str, dims: dict[str, float], bend: BendAllowanceMethod) -> Profile:
    builder = PROFILE_BUILDERS.get(part_type)
    if builder is None:
        raise NotImplementedError(f"no profile builder registered for product type {part_type!r}")
    return builder(dims, bend)
