"""Workbook-level DWG export for откос and cassette profiles."""

from pathlib import Path

import openpyxl
import pytest
from ezdxf import units
from ezdxf.addons import odafc

from param_dxf import dwg_writer
from param_dxf.cli import build_parser, convert, main


def _cut_bounds(doc):
    cuts = doc.modelspace().query('POLYLINE[layer=="CUT"]')
    assert all(cut.is_closed for cut in cuts)
    return [
        (min(x for x, _, _ in cut.points()), max(x for x, _, _ in cut.points()))
        for cut in cuts
    ]


def test_cli_defaults():
    args = build_parser().parse_args(["order.xlsx"])
    assert args.output_dir == Path(".")
    assert args.gap == 10.0
    assert not args.with_labels
    assert not args.multiply_qty


@pytest.mark.parametrize("flag", ["--nest", "--sheet-width", "--sheet-length"])
def test_nesting_flags_were_removed(flag, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["order.xlsx", flag])
    assert exc.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize("gap", ["-1", "nan", "inf"])
def test_invalid_gap_is_rejected(gap, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["order.xlsx", f"--gap={gap}"])
    assert exc.value.code == 2
    assert "--gap must be a finite non-negative number" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("workbook", "parts", "bends"), [("298", 18, 2), ("299", 5, 3)]
)
def test_cassettes_export_one_approx_dwg(
    tmp_path, capsys, captured_dwgs, workbook, parts, bends, local_reference
):
    fixture = local_reference(f"{workbook}.xlsx")
    assert main([str(fixture), "-o", str(tmp_path)]) == 0
    filename = f"{workbook}_approx.dwg"
    (path,) = tmp_path.iterdir()
    assert path.name == filename
    doc = captured_dwgs[path]
    assert doc.dxfversion == "AC1032"
    assert doc.units == units.MM
    assert doc.header["$MEASUREMENT"] == 1
    bounds = _cut_bounds(doc)
    assert len(bounds) == parts and bounds[0][0] == 0
    for (_, right), (left, _) in zip(bounds, bounds[1:]):
        assert left - right == pytest.approx(10)
    space = doc.modelspace()
    assert len(space.query('LINE[layer=="BEND"]')) == parts * bends
    assert [t.dxf.text for t in space.query('TEXT[layer=="TEXT"]')] == [
        "APPROX - NO BEND ALLOWANCE"
    ] * parts
    report = capsys.readouterr().out
    assert f"{filename}  ({parts} part instance(s))" in report
    assert "Total: 1 DWG file(s) generated" in report


def test_otkos_exports_exact_dwg_and_writes_area(
    tmp_path, captured_dwgs, local_reference
):
    fixture = local_reference("otkos_stepped.xlsx")
    original = fixture.read_bytes()
    report = convert(fixture, tmp_path, with_labels=False)
    dwg = tmp_path / "otkos_stepped.dwg"
    assert "otkos_stepped.dwg  (1 part instance(s))" in report
    space = captured_dwgs[dwg].modelspace()
    assert not space.query('TEXT[layer=="TEXT"]')
    assert len(space.query('LINE[layer=="BEND"]')) == 5
    assert _cut_bounds(captured_dwgs[dwg]) == [(0, 2110)]
    out_xlsx = tmp_path / "otkos_stepped_with_area.xlsx"
    assert set(tmp_path.iterdir()) == {dwg, out_xlsx}
    wb = openpyxl.load_workbook(out_xlsx)
    try:
        ws = wb["Откос"]
        header_row = next(ws.iter_rows(min_row=3, max_row=3, values_only=True))
        area_col = header_row.index("Площадь изделия") + 1
        assert ws.cell(row=4, column=area_col).value == pytest.approx(1.138)
    finally:
        wb.close()
    assert fixture.read_bytes() == original


@pytest.mark.parametrize("multiply_qty", [False, True])
def test_quantity_gap_and_labels_stay_in_one_dwg(tmp_path, captured_dwgs, multiply_qty):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["А", "Б", "В", "L", "Кол-во", "Лев/Прав", "Цвет"])
    ws.append([300, 40, 50, 800, 2, "прав", "чёрный"])
    ws.append([310, 40, 50, 600, None, "лев", None])
    xlsx = tmp_path / "Заказ 5.xlsx"
    wb.save(xlsx)
    wb.close()
    out = tmp_path / "out"
    flags = ["--multiply-qty"] if multiply_qty else []
    assert (
        main([str(xlsx), "-o", str(out), "--with-labels", "--gap", "14.5", *flags]) == 0
    )
    (path,) = out.iterdir()
    assert path.name == "Заказ 5_approx.dwg"
    doc = captured_dwgs[path]
    expected = (
        [(0, 800), (814.5, 1614.5), (1629, 2229)]
        if multiply_qty
        else [(0, 800), (814.5, 1414.5)]
    )
    assert _cut_bounds(doc) == expected
    space = doc.modelspace()
    bends = space.query('LINE[layer=="BEND"]')
    assert [
        (bends[i * 2].dxf.start.x, bends[i * 2].dxf.start.y)
        for i in range(len(expected))
    ] == [
        (left, 90 if i < len(expected) - 1 else 310)
        for i, (left, _) in enumerate(expected)
    ]
    markers = [
        text
        for text in space.query('TEXT[layer=="TEXT"]')
        if text.dxf.text == "APPROX - NO BEND ALLOWANCE"
    ]
    assert [text.dxf.insert.x for text in markers] == [left for left, _ in expected]
    assert any(
        text.dxf.text == "color=chernyy" for text in space.query('TEXT[layer=="TEXT"]')
    )


def test_unrecognized_old_otkos_signature_writes_nothing(
    tmp_path, capsys, local_reference
):
    assert main([str(local_reference("296.xlsx")), "-o", str(tmp_path)]) == 1
    assert "SHEET SKIPPED — no header row found" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_missing_oda_is_reported_for_cassettes_without_dxf_fallback(
    tmp_path, capsys, monkeypatch, local_reference
):
    monkeypatch.setattr(dwg_writer, "configure_oda", lambda: False)
    assert main([str(local_reference("298.xlsx")), "-o", str(tmp_path)]) == 1
    report = capsys.readouterr().out
    assert "DWG EXPORT ERROR: 298_approx.dwg: ODA File Converter not found" in report
    assert "Total: 0 DWG file(s) generated, 0 part instance(s) written" in report
    assert not list(tmp_path.iterdir())


def test_invalid_output_directory_is_a_reported_export_error(
    tmp_path, capsys, local_reference
):
    output = tmp_path / "not-a-directory"
    output.touch()
    assert main([str(local_reference("298.xlsx")), "-o", str(output)]) == 1
    report = capsys.readouterr().out
    assert "DWG EXPORT ERROR: 298_approx.dwg:" in report
    assert "Total: 0 DWG file(s) generated" in report


def test_cassette_real_dwg_round_trip(tmp_path, local_reference):
    if not dwg_writer.configure_oda():
        pytest.skip("requires ODA File Converter")
    assert main([str(local_reference("298.xlsx")), "-o", str(tmp_path)]) == 0
    (path,) = tmp_path.iterdir()
    assert path.name == "298_approx.dwg" and path.read_bytes()[:6] == b"AC1032"
    doc = odafc.readfile(path)
    assert doc.units == units.MM
    bounds = _cut_bounds(doc)
    assert len(bounds) == 18
    assert bounds[1][0] - bounds[0][1] == pytest.approx(10)
