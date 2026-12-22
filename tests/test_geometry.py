from param_dxf.geometry import bounding_box, point_in_polygon, row_offsets

_RECTANGLE = [(0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (0.0, 40.0)]


def test_point_in_polygon_rectangle() -> None:
    assert point_in_polygon((50.0, 20.0), _RECTANGLE) is True
    assert point_in_polygon((-1.0, 20.0), _RECTANGLE) is False


def test_bounding_box_of_rectangle() -> None:
    assert bounding_box(_RECTANGLE) == (0.0, 0.0, 100.0, 40.0)


def test_row_offsets_use_contour_bounds_not_the_first_vertex() -> None:
    first = [(20.0, 15.0), (20.0, -5.0), (-30.0, -5.0)]
    second = [(10.0, 3.0), (100.0, 30.0), (10.0, 30.0)]
    assert list(row_offsets([first, second], 10.0)) == [(30.0, 5.0), (50.0, -3.0)]
    assert list(row_offsets([], 10.0)) == []
