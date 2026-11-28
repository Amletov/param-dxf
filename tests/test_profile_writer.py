import pytest
from ezdxf.enums import TextEntityAlignment

from param_dxf.bend_allowance import NoBendAllowance
from param_dxf.geometry import label_anchor, translate_profile
from param_dxf.label_strokes import convert_labels_to_strokes
from param_dxf.models import Part
from param_dxf.profile_writer import build_profile_drawing
from param_dxf.profiles import build_otkos_profile


@pytest.mark.parametrize(
    ("with_labels", "number", "show_centered"),
    [(True, 8, True), (True, None, False), (False, 8, False)],
)
def test_otkos_labels_use_translated_geometry(with_labels, number, show_centered):
    dims = {
        "А1": 165.0,
        "В1": 205.0,
        "В2": 330.0,
        "L1": 1675.0,
        "L2": 2000.0,
        "L3": 2000.0,
        "К": 40.0,
        "J": 30.0,
    }
    part = Part(
        part_type="otkos",
        row_number=5,
        position_in_group=2,
        dimensions=dims,
        number=number,
        bs=None,
        floor=None,
        color=None,
        side=None,
        qty=1,
        responsible=None,
    )
    profile = build_otkos_profile(dims, NoBendAllowance())
    placed = translate_profile(profile, 2500, 0)
    doc = build_profile_drawing([(placed, part)], with_labels=with_labels, approx=False)
    texts = doc.modelspace().query('TEXT[layer=="TEXT"]')
    centered = [label for label in texts if label.dxf.text == "8_02"]
    assert bool(centered) is show_centered
    assert bool(texts) is with_labels
    assert all(doc.styles.get(text.dxf.style).dxf.font == "txt.shx" for text in texts)
    if show_centered:
        (label,) = centered
        assert label.get_align_enum() == TextEntityAlignment.MIDDLE_CENTER
        assert tuple(label.dxf.align_point)[:2] == pytest.approx(
            label_anchor(placed.contour)
        )

    convert_labels_to_strokes(doc)
    assert not doc.modelspace().query("TEXT")
    strokes = doc.modelspace().query('LWPOLYLINE[layer=="TEXT"]')
    assert bool(strokes) is with_labels
    # Only the centered number is inside the part. The stacked labels are below it.
    inside = [
        point for stroke in strokes for point in stroke.get_points("xy") if point[1] > 0
    ]
    assert bool(inside) is show_centered
    if inside:
        x, y = label_anchor(placed.contour)
        xs, ys = zip(*inside)
        assert min(xs) < x < max(xs)
        assert min(ys) < y < max(ys)
