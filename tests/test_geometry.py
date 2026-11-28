from param_dxf.geometry import (
    Profile,
    bounding_box,
    label_anchor,
    mirror_profile,
    point_in_polygon,
    polygon_centroid,
    row_offsets,
    translate_profile,
)


def _rect_profile() -> Profile:
    return Profile(
        contour=[(0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (0.0, 40.0)],
        bend_lines=[((0.0, 15.0), (100.0, 15.0)), ((0.0, 25.0), (100.0, 25.0))],
    )


# An "L" whose bbox center falls in the cut-away notch (SPEC.md §6's
# reasoning for otkos's on-part label placement): a 100x100 square with the
# top-right 60x60 quadrant removed.
_L_SHAPE = [
    (0.0, 0.0),
    (100.0, 0.0),
    (100.0, 40.0),
    (40.0, 40.0),
    (40.0, 100.0),
    (0.0, 100.0),
]

# A "C" (opening right) with a thin spike tacked onto the bottom-left corner
# purely to shift the bounding box: engineered so the centroid itself lands
# in the open notch (outside the material) while the bbox center — pulled
# left by the spike — happens to land back on the solid left spine. Exists
# to exercise label_anchor's fallback path, which nothing else here does.
_C_SHAPE_WITH_OFFCENTER_BBOX = [
    (0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (20.0, 20.0), (20.0, 80.0),
    (100.0, 80.0), (100.0, 100.0), (0.0, 100.0), (0.0, 1.0), (-80.0, 1.0), (-80.0, 0.0),
]


def test_mirror_profile_flips_y_coordinates() -> None:
    mirrored = mirror_profile(_rect_profile(), width=40.0)
    assert mirrored.contour == [(0.0, 40.0), (100.0, 40.0), (100.0, 0.0), (0.0, 0.0)]
    assert mirrored.bend_lines == [
        ((0.0, 25.0), (100.0, 25.0)),
        ((0.0, 15.0), (100.0, 15.0)),
    ]


def test_mirror_profile_twice_is_identity() -> None:
    original = _rect_profile()
    twice = mirror_profile(mirror_profile(original, width=40.0), width=40.0)
    assert twice == original


def test_polygon_centroid_of_rectangle_is_its_center() -> None:
    assert polygon_centroid(_rect_profile().contour) == (50.0, 20.0)


def test_point_in_polygon_rectangle() -> None:
    contour = _rect_profile().contour
    assert point_in_polygon((50.0, 20.0), contour) is True
    assert point_in_polygon((-1.0, 20.0), contour) is False


def test_bbox_center_of_l_shape_lands_outside_it() -> None:
    # The premise for preferring the centroid over a bbox center (SPEC.md §6).
    xs = [p[0] for p in _L_SHAPE]
    ys = [p[1] for p in _L_SHAPE]
    bbox_center = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
    assert point_in_polygon(bbox_center, _L_SHAPE) is False


def test_label_anchor_uses_centroid_when_it_lands_on_material() -> None:
    anchor = label_anchor(_L_SHAPE)
    assert anchor == polygon_centroid(_L_SHAPE)
    assert point_in_polygon(anchor, _L_SHAPE) is True


def test_label_anchor_falls_back_to_bbox_center_when_centroid_lands_outside() -> None:
    centroid = polygon_centroid(_C_SHAPE_WITH_OFFCENTER_BBOX)
    assert point_in_polygon(centroid, _C_SHAPE_WITH_OFFCENTER_BBOX) is False

    anchor = label_anchor(_C_SHAPE_WITH_OFFCENTER_BBOX)
    assert anchor != centroid
    assert point_in_polygon(anchor, _C_SHAPE_WITH_OFFCENTER_BBOX) is True


def test_bounding_box_of_rectangle() -> None:
    assert bounding_box(_rect_profile().contour) == (0.0, 0.0, 100.0, 40.0)


def test_translate_profile_shifts_every_point() -> None:
    translated = translate_profile(_rect_profile(), dx=5.0, dy=-2.0)
    assert translated.contour == [(5.0, -2.0), (105.0, -2.0), (105.0, 38.0), (5.0, 38.0)]
    assert translated.bend_lines == [
        ((5.0, 13.0), (105.0, 13.0)),
        ((5.0, 23.0), (105.0, 23.0)),
    ]


def test_row_offsets_use_contour_bounds_not_the_first_vertex() -> None:
    first = [(20.0, 15.0), (20.0, -5.0), (-30.0, -5.0)]
    second = [(10.0, 3.0), (100.0, 30.0), (10.0, 30.0)]
    assert list(row_offsets([first, second], 10.0)) == [(30.0, 5.0), (50.0, -3.0)]
    assert list(row_offsets([], 10.0)) == []
