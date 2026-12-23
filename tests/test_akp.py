"""АКП parsing, measured-geometry comparison, and DWG round trip."""

from __future__ import annotations

import json
from collections import Counter
from math import dist
from pathlib import Path

import pytest
from ezdxf import units
from ezdxf.addons import odafc
from openpyxl import Workbook

from param_dxf import dwg_writer
from param_dxf.akp import build_left_akp, build_right_akp, build_top_akp
from param_dxf.cli import main
from param_dxf.parser import parse_workbook

_FIXTURES = Path(__file__).parent / "fixtures"
_TOL = 0.0001
_DIMS = {
    "А": 2002.5,
    "В": 1655,
    "С": 302,
    "D": 233,
    "Е": 230,
    "F": 317.5,
    "ВЫСОТА ОКНА": 1635,
}
_RIGHT_DIMS = dict(_DIMS, В=1653, F2=317.5)
_LEFT_DIMS = dict(_RIGHT_DIMS, А=1992.5, Е=235, F=307.5)
_TOP_DIMS = {"А": 2009.5, "D": 235, "Е": 230, "F": 317.5}


def _book(side="правый"):
    book = Workbook()
    sheet = book.active
    sheet.append(["Узел 5", side])
    sheet.append(
        [
            "маркировка",
            "A длина E6+C4:E4+22.5",
            "B длина I4+20",
            "C ширина (B8:F8-D7)/2-21",
            "D ширина E7+50",
            "E ширина E5+50",
            "F длина C4:E4-22.5",
            "высота окна E6 - 5",
        ]
    )
    sheet.append(["стояк , этаж"])
    sheet.append(["Л2/1,9", "2002.5", 1655, 302, 233, 230, "317,5", 1635])
    return book


def _save(book, directory: Path) -> Path:
    path = directory / "akp_r.xlsx"
    book.save(path)
    return path


def _top_book(side=None):
    book = Workbook()
    sheet = book.active
    sheet.append([None, "Узел 5", side])
    sheet.append(
        [
            "изготовлено",
            "маркировка",
            "A длина D7-14.5",
            "F длина C4:E4-22.5",
            "E ширина E5+50",
            "D ширина C5+50",
        ]
    )
    sheet.append(["стояк , этаж"])
    sheet.append([False, "Л2/1,9", "2009.5", "317.5", 230, 235])
    return book


def _revised_book(variant):
    if variant == "top":
        book = _top_book("Верхний")
        book.active["B1"] = "Узел"
        book.active["D2"] = "право-лево F длина B4: F4-25 ( большее из B4 и F4)"
        return book

    left = variant == "left"
    book = _book("левый" if left else "правый")
    sheet = book.active
    sheet.insert_cols(1)
    sheet["B1"] = "Узел"
    sheet["A2"] = "изготовлено"
    sheet["I2"] = "H высота окна E6 - 5"
    sheet["J2"] = "F2 Верх лицо"
    sheet["A4"] = False
    sheet["D4"] = 1653
    sheet["J4"] = "317.5"
    if left:
        sheet["C4"] = "1992.5"
        sheet["G4"] = 235
        sheet["H4"] = "307.5"
    return book


def _assert_points(actual, expected, *, ordered=True):
    assert len(actual) == len(expected)
    if ordered:
        for a, b in zip(actual, expected):
            assert dist(a, b) <= _TOL, (a, b)
    else:
        unmatched = list(expected)
        for point in actual:
            nearest = min(unmatched, key=lambda other: dist(point, other))
            assert dist(point, nearest) <= _TOL, (point, nearest)
            unmatched.remove(nearest)


def _check_document(doc, variant="right", *, placed=False):
    ref = json.loads((_FIXTURES / f"akp_{variant}_reference.json").read_text())
    assert doc.units == units.MM
    assert doc.header["$MEASUREMENT"] == 1
    assert doc.viewports.get("*Active")[0].dxf.height > 2100
    space = doc.modelspace()
    assert Counter((e.dxf.layer, e.dxftype()) for e in space) == {
        ("crop", "LWPOLYLINE"): 1,
        ("dast", "LWPOLYLINE"): 1 if variant == "top" else 2,
        ("dast", "LINE"): 4 if variant == "top" else 1,
        ("hole", "CIRCLE"): 22 if variant == "top" else 23,
        ("text", "MTEXT"): 1,
    }
    (crop,) = space.query('LWPOLYLINE[layer=="crop"]')
    assert crop.closed
    xs, ys, bulges = zip(*ref["crop"])
    dx, dy = (-min(xs), -min(ys)) if placed else (0, 0)

    def shift(point):
        return point[0] + dx, point[1] + dy

    _assert_points(list(crop.get_points("xy")), list(map(shift, ref["crop"])))
    assert [bulge for _, _, bulge in crop.get_points("xyb")] == pytest.approx(
        bulges, abs=1e-8
    )
    for entity, path in zip(
        space.query('LWPOLYLINE LINE[layer=="dast"]'), ref["dast"], strict=True
    ):
        if entity.dxftype() == "LWPOLYLINE":
            assert not entity.closed
            points = list(entity.get_points("xy"))
        else:
            points = [tuple(entity.dxf.start)[:2], tuple(entity.dxf.end)[:2]]
        _assert_points(points, list(map(shift, path)))
    circles = list(space.query('CIRCLE[layer=="hole"]'))
    assert Counter(c.dxf.radius * 2 for c in circles) == Counter(
        diameter for _, _, diameter in ref["hole"]
    )
    _assert_points(
        [(*tuple(c.dxf.center)[:2], c.dxf.radius * 2) for c in circles],
        [(*shift(hole), hole[2]) for hole in ref["hole"]],
        ordered=False,
    )
    (label,) = space.query('MTEXT[layer=="text"]')
    assert label.plain_text() == "Л2/1.9"
    assert doc.styles.get(label.dxf.style).dxf.font.lower() == "txt.shx"
    assert label.dxf.char_height == 30
    assert label.dxf.attachment_point == ref.get("text_attachment", 1)
    direction = (1, 0, 0) if variant == "top" else (0, 1, 0)
    assert tuple(label.dxf.text_direction) == pytest.approx(direction)
    _assert_points([tuple(label.dxf.insert)[:2]], [shift(ref["text"])])


def test_parses_akp_sample_layout_and_skips_subheader(tmp_path):
    path = _save(_book(side=" ПРАВЫЙ "), tmp_path)
    (sheet,) = parse_workbook(path).sheets
    assert sheet.error is None
    assert sheet.product_type == "akp"
    assert not sheet.warnings
    (part,) = sheet.parts
    assert part.dimensions == _DIMS
    assert part.row_number == 4
    assert part.side == "ПРАВЫЙ"
    assert part.marking == "Л2/1,9"


def test_akp_requires_dimensions_and_marking_per_row(tmp_path):
    book = _book()
    book.active.append(["Л2/2", None, 1655, 302, 233, 230, 317.5, 1635])
    book.active.append([None, 2002.5, 1655, 302, 233, 230, 317.5, 1635])
    (sheet,) = parse_workbook(_save(book, tmp_path)).sheets
    assert [part.row_number for part in sheet.parts] == [4]
    assert [warning.row_number for warning in sheet.warnings] == [5, 6]
    assert "missing marking" in sheet.warnings[1].message


@pytest.mark.parametrize("side", ["верхний", None])
def test_akp_unsupported_side_has_no_output(side, tmp_path, capsys):
    path = _save(_book(side), tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 1
    assert not output.exists()
    assert "expected 'правый' or 'левый'" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("variant", "build", "dims"),
    [
        ("right", build_right_akp, _RIGHT_DIMS),
        ("left", build_left_akp, _LEFT_DIMS),
        ("top", build_top_akp, _TOP_DIMS),
    ],
)
def test_akp_writer_geometry_matches_measured_reference(variant, build, dims):
    _check_document(dwg_writer.build_akp_document(build(dims), "Л2/1,9"), variant)


def test_revised_side_requires_f2_on_each_pending_row(tmp_path):
    book = _revised_book("left")
    book.active["J4"] = None
    (sheet,) = parse_workbook(_save(book, tmp_path)).sheets
    assert sheet.error is None
    assert not sheet.parts
    (warning,) = sheet.warnings
    assert warning.row_number == 4
    assert "missing required dimension(s) ['F2']" in warning.message


@pytest.mark.parametrize(
    ("marking", "font"), [("Ёж/ёлка", "geniso.shx"), ("№ 2", "arial.ttf")]
)
def test_akp_label_fallback_keeps_characters(marking, font):
    doc = dwg_writer.build_akp_document(build_right_akp(_DIMS), marking)
    (label,) = doc.modelspace().query('MTEXT[layer=="text"]')
    assert label.plain_text() == marking
    assert doc.styles.get(label.dxf.style).dxf.font.lower() == font


@pytest.mark.parametrize("side", [None, "верхний"])
def test_top_signature_is_detected_without_a_filename_hint(tmp_path, side):
    (sheet,) = parse_workbook(_save(_top_book(side), tmp_path)).sheets
    assert sheet.error is None
    assert sheet.product_type == "akp_top"
    (part,) = sheet.parts
    assert part.dimensions == _TOP_DIMS
    assert part.side == "верхний"


@pytest.mark.parametrize(
    ("made", "pending"), [(True, False), ("TRUE", "FALSE"), (" ИстинА ", " лОжЬ ")]
)
def test_manufactured_status_checked_before_dimensions(tmp_path, made, pending):
    book = _book(side=" ЛЕВЫЙ ")
    sheet = book.active
    sheet.insert_cols(1)
    sheet["A2"] = "Изготовлено"
    sheet["A4"] = made
    sheet["C4"] = "unusable, but already made"
    for status in (None, "нет", 0, 1, pending):
        sheet.append([status, "Л2/1,8", 1982.5, 1655, 304, 235, 230, 297.5, 1635])
    (result,) = parse_workbook(_save(book, tmp_path)).sheets
    assert result.error is None
    assert result.manufactured_skipped == 1
    assert [warning.row_number for warning in result.warnings] == [5, 6, 7, 8]
    assert all("изготовлено" in warning.message for warning in result.warnings)
    (part,) = result.parts
    assert part.row_number == 9 and part.side == "ЛЕВЫЙ"


def test_all_manufactured_is_a_successful_noop(tmp_path, capsys):
    book = _top_book()
    book.active["A4"] = True
    path = _save(book, tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 0
    assert not output.exists()
    report = capsys.readouterr().out
    assert "изготовлено=TRUE): 1 row(s) skipped" in report
    assert "Total: 0 DWG file(s) generated" in report


@pytest.mark.parametrize(("variant", "hole_count"), [("left", 23), ("top", 22)])
def test_akp_variants_export_remaining_manufacturing_rows(
    tmp_path, capsys, captured_dwgs, variant, hole_count
):
    if variant == "top":
        book = _top_book()
        book.active["A4"] = True
        book.active.append([False, "Л2/1,8", 2005.5, 297.5, 240, 230])
    else:
        book = _book("левый")
        book.active["I2"] = "изготовлено"
        book.active["I4"] = True
        book.active.append(["Л2/1,8", 1982.5, 1655, 304, 235, 230, 297.5, 1635, False])
    path = _save(book, tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 0
    (target,) = output.iterdir()
    assert target.name == "akp_r.dwg"
    space = captured_dwgs[target].modelspace()
    (label,) = space.query("MTEXT")
    assert label.plain_text() == "Л2/1.8"
    assert label.get_rotation() == pytest.approx(0 if variant == "top" else 90)
    assert len(space.query('CIRCLE[layer=="hole"]')) == hole_count
    assert not space.query('CIRCLE[layer=="potay"]')
    assert "изготовлено=TRUE): 1 row(s) skipped" in capsys.readouterr().out


def test_akp_uses_changed_sizes_and_keeps_edge_setbacks():
    changed = dict(_DIMS, А=2300, В=1870, С=322, D=245, Е=235, F=381)
    pattern = build_right_akp(changed)
    wing_bottom, wing_top = pattern.contour[12:14]
    assert wing_top[1] - wing_bottom[1] == 1870
    assert pattern.grooves[1][0][1] == 2300
    assert pattern.grooves[1][0][1] - wing_top[1] == 381
    assert pattern.grooves[0][2][0] - pattern.grooves[0][1][0] == 322
    assert wing_bottom[0] - pattern.grooves[0][3][0] == 245
    assert wing_top[0] - pattern.grooves[0][2][0] == pytest.approx(235)
    base = build_right_akp(_DIMS)
    assert tuple(
        p - edge for p, edge in zip(pattern.holes[8].center, wing_bottom)
    ) == pytest.approx(
        tuple(p - edge for p, edge in zip(base.holes[8].center, base.contour[12]))
    )
    assert len(pattern.holes) == 23
    assert all(
        (hole.center[0] - pattern.grooves[0][2][0], hole.center[1] - wing_top[1])
        == pytest.approx(
            (old.center[0] - base.grooves[0][2][0], old.center[1] - base.contour[13][1])
        )
        for hole, old in zip(pattern.holes[-2:], base.holes[-2:], strict=True)
    )
    assert build_right_akp(dict(changed, **{"ВЫСОТА ОКНА": 1700})) == pattern


@pytest.mark.parametrize(
    ("build", "dims"), [(build_right_akp, _RIGHT_DIMS), (build_left_akp, _LEFT_DIMS)]
)
def test_f2_moves_inner_step_and_relief_holes_independently_of_outer_step(build, dims):
    base = build(dims)
    pattern = build(dict(dims, F2=dims["F2"] + 8))
    assert pattern.contour[12:14] == base.contour[12:14]
    assert pattern.contour[14][1] == pytest.approx(base.contour[14][1] - 8)
    assert pattern.grooves == base.grooves
    for hole, original in zip(pattern.holes[-2:], base.holes[-2:], strict=True):
        x, y = original.center
        assert hole.center == pytest.approx((x, y - 8))


def test_akp_bad_geometry_skips_row_before_conversion(tmp_path, capsys):
    book = _book()
    book.active["E4"] = 50  # D: the lower wing is too narrow for the hole layout
    path = _save(book, tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 1
    report = capsys.readouterr().out
    assert "ROW WARNING (row 4)" in report
    assert "does not fit inside the cut contour" in report
    assert not output.exists()


def test_converter_invalid_output_does_not_replace_existing_file(tmp_path, monkeypatch):
    target = tmp_path / "akp_r.dwg"
    target.write_bytes(b"prior drawing")
    monkeypatch.setattr(dwg_writer, "configure_oda", lambda: True)

    def wrong_format(_doc, staged, **_kwargs):
        staged.write_bytes(b"not a DWG")

    monkeypatch.setattr(odafc, "export_dwg", wrong_format)
    doc = dwg_writer.build_akp_document(build_right_akp(_DIMS), "Л2/1,9")
    with pytest.raises(OSError, match="did not produce a DWG"):
        dwg_writer.write_dwg(doc, target)
    assert target.read_bytes() == b"prior drawing"
    assert list(tmp_path.iterdir()) == [target]


def test_oda_error_is_reported_and_leaves_previous_dwg(tmp_path, capsys, monkeypatch):
    path = _save(_book(), tmp_path)
    output = tmp_path / "out"
    output.mkdir()
    target = output / "akp_r.dwg"
    target.write_bytes(b"previous production file")
    monkeypatch.setattr(dwg_writer, "configure_oda", lambda: True)

    def fail(_doc, staged, **_kwargs):
        staged.write_bytes(b"partial output")
        raise odafc.UnknownODAFCError("test converter failure")

    monkeypatch.setattr(odafc, "export_dwg", fail)
    assert main([str(path), "-o", str(output)]) == 1
    assert list(output.iterdir()) == [target]
    assert target.read_bytes() == b"previous production file"
    report = capsys.readouterr().out
    assert (
        "DWG EXPORT ERROR: akp_r.dwg: ODA File Converter failed: test converter failure"
        in report
    )
    assert "Total: 0 DWG file(s) generated" in report


@pytest.mark.parametrize("gap", [0, 14])
def test_akp_uses_one_part_per_row_and_keeps_gap(tmp_path, capsys, captured_dwgs, gap):
    book = _book()
    book.active["I2"] = "Кол-во"
    book.active["I4"] = 7
    book.active.append(["Л2/1,8", 1982.5, 1655, 304, 235, 240, 297.5, 1635, 3])
    path = _save(book, tmp_path)
    output = tmp_path / "out"
    args = [str(path), "-o", str(output), "--gap", str(gap), "--multiply-qty"]
    assert main(args) == 0
    (target,) = output.iterdir()
    assert target.name == "akp_r.dwg"
    report = capsys.readouterr().out
    assert "akp_r.dwg  (2 part instance(s))" in report
    assert "Total: 1 DWG file(s) generated, 2 part instance(s) written" in report
    doc = captured_dwgs[target]
    assert doc.units == units.MM
    space = doc.modelspace()
    assert Counter(e.dxf.layer for e in space) == {
        "crop": 2,
        "dast": 6,
        "hole": 46,
        "text": 2,
    }
    assert [e.plain_text() for e in space.query("MTEXT")] == ["Л2/1.9", "Л2/1.8"]
    first, second = space.query('LWPOLYLINE[layer=="crop"]')
    assert first.closed and second.closed
    first_x, first_y = zip(*first.get_points("xy"))
    second_x, second_y = zip(*second.get_points("xy"))
    assert (min(first_x), min(first_y)) == pytest.approx((0, 0))
    assert (min(second_x) - max(first_x), min(second_y)) == pytest.approx((gap, 0))


def test_akp_moves_cuts_grooves_holes_and_marking_together_without_rotation(
    tmp_path, captured_dwgs
):
    book = _book()
    # Wider than stock sheets used in the old mode; still exported unchanged.
    book.active["D4"] = 2240
    path = _save(book, tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 0
    (doc,) = captured_dwgs.values()
    space = doc.modelspace()
    original = build_right_akp(dict(_DIMS, С=2240))
    xs, ys = zip(*original.contour)

    def translated(p):
        return (p[0] - min(xs), p[1] - min(ys))

    (outline,) = space.query('LWPOLYLINE[layer=="crop"]')
    _assert_points(
        list(outline.get_points("xy")), list(map(translated, original.contour))
    )
    assert [b for _, _, b in outline.get_points("xyb")] == pytest.approx(
        [b for _, _, b in original.cut_vertices]
    )
    for path, groove in zip(
        original.grooves, space.query('LWPOLYLINE LINE[layer=="dast"]'), strict=True
    ):
        points = (
            list(groove.get_points("xy"))
            if groove.dxftype() == "LWPOLYLINE"
            else [tuple(groove.dxf.start)[:2], tuple(groove.dxf.end)[:2]]
        )
        _assert_points(points, list(map(translated, path)))
    _assert_points(
        [
            (*tuple(c.dxf.center)[:2], c.dxf.radius * 2)
            for c in space.query('CIRCLE[layer=="hole"]')
        ],
        [(*translated(hole.center), hole.diameter) for hole in original.holes],
        ordered=False,
    )
    assert not space.query('*[layer=="potay"]')
    (label,) = space.query("MTEXT")
    _assert_points([tuple(label.dxf.insert)[:2]], [translated(original.marking_origin)])
    assert label.dxf.char_height == 30
    assert label.get_rotation() % 360 == pytest.approx(90)


def test_akp_skips_bad_geometry_without_dropping_other_rows(
    tmp_path, capsys, captured_dwgs
):
    book = _book()
    sheet = book.active
    sheet.append(["Не проходит", 2002.5, 1655, 302, 50, 230, 317.5, 1635])
    sheet.append(["Л2/1,8", 1982.5, 1655, 304, 235, 240, 297.5, 1635])
    path = _save(book, tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 0
    (target,) = output.iterdir()
    space = captured_dwgs[target].modelspace()
    assert len(space.query('LWPOLYLINE[layer=="crop"]')) == 2
    assert [label.plain_text() for label in space.query("MTEXT")] == [
        "Л2/1.9",
        "Л2/1.8",
    ]
    report = capsys.readouterr().out
    assert "ROW WARNING (row 5)" in report
    assert "1 DWG file(s) generated, 2 part instance(s) written" in report


def test_akp_duplicate_marking_and_dimensions_keep_both_rows(tmp_path, captured_dwgs):
    book = _book()
    book.active.append(["Л2/1,9", 2002.5, 1655, 302, 233, 230, 317.5, 1635])
    path = _save(book, tmp_path)
    output = tmp_path / "out"

    assert main([str(path), "-o", str(output)]) == 0
    (target,) = output.iterdir()
    assert target.name == "akp_r.dwg"
    space = captured_dwgs[target].modelspace()
    assert len(space.query('LWPOLYLINE[layer=="crop"]')) == 2
    assert [label.plain_text() for label in space.query("MTEXT")] == ["Л2/1.9"] * 2


@pytest.mark.parametrize("variant", ["right", "left", "top"])
def test_akp_real_dwg_round_trip(tmp_path, capsys, variant):
    if not dwg_writer.configure_oda():
        pytest.skip("requires ODA File Converter")
    path = _save(_revised_book(variant), tmp_path)
    output = tmp_path / "out"
    assert main([str(path), "-o", str(output)]) == 0
    dwg = output / "akp_r.dwg"
    assert list(output.iterdir()) == [dwg]
    assert dwg.read_bytes()[:6] == b"AC1032"
    assert "Total: 1 DWG file(s) generated" in capsys.readouterr().out
    _check_document(odafc.readfile(dwg), variant, placed=True)
