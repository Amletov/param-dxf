import ezdxf
import pytest
from ezdxf import units
from ezdxf.lldxf.tagwriter import TagCollector
from openpyxl import load_workbook

from param_dxf import conversion
from param_dxf.conversion import export_order, prepare_order
from param_dxf.preview import LAYER_COLORS, render_preview


def test_preview_and_export_share_the_prepared_document(
    tmp_path, captured_dwgs, akp_workbook
):
    directory = tmp_path / "preview output"
    order = prepare_order(akp_workbook, False)
    assert order.drawing is not None
    document = order.drawing.document
    drawing = render_preview(document)
    assert not directory.exists()
    assert drawing.bbox().has_data
    layers = {entity.dxf.layer for entity in document.modelspace()}
    assert {"crop", "dast", "hole", "text"} <= layers
    assert {properties.color for _, properties in drawing.recordings()} == {
        LAYER_COLORS[layer] for layer in layers
    }

    result = export_order(order, directory)
    assert result.exit_code == 0
    assert result.files == (directory / "akp_r.dwg",)
    assert captured_dwgs == {result.files[0]: document}


def test_changed_workbook_cannot_export_stale_preview(
    tmp_path, captured_dwgs, akp_workbook
):
    source = tmp_path / "заявка.xlsx"
    source.write_bytes(akp_workbook.read_bytes())
    order = prepare_order(source, False)
    source.write_bytes(b"changed")

    result = export_order(order, tmp_path / "не создавать")
    assert result.exit_code == 1
    assert "Input workbook changed" in result.report
    assert not captured_dwgs
    assert not (tmp_path / "не создавать").exists()


def test_dxf_round_trip_matches_the_preview_document(
    tmp_path, monkeypatch, akp_workbook
):
    def unexpected_dwg(*args):
        pytest.fail("DXF export must not use the DWG writer")

    monkeypatch.setattr(conversion, "write_dwg", unexpected_dwg)
    source = tmp_path / "заказ.xlsx"
    source.write_bytes(akp_workbook.read_bytes())
    directory = tmp_path / "папка с пробелами"
    order = prepare_order(source, False)
    assert order.drawing is not None
    document = order.drawing.document
    render_preview(document)

    result = export_order(order, directory, drawing_format="DXF")
    assert result.exit_code == 0
    assert "1 DXF file(s) generated" in result.report
    assert result.files == (directory / "заказ.dxf",)
    saved = ezdxf.readfile(result.files[0])
    assert saved.dxfversion == "AC1032"
    assert saved.units == units.MM
    assert saved.header["$MEASUREMENT"] == 1
    assert [TagCollector.dxftags(entity) for entity in saved.modelspace()] == [
        TagCollector.dxftags(entity) for entity in document.modelspace()
    ]
    (label,) = saved.modelspace().query('MTEXT[layer=="text"]')
    assert saved.styles.get(label.dxf.style).dxf.font == "txt.shx"


def test_failed_dxf_write_preserves_previous_output(
    tmp_path, monkeypatch, akp_workbook
):
    order = prepare_order(akp_workbook, False)
    assert order.drawing is not None
    output = tmp_path / "akp_r.dxf"
    output.write_bytes(b"previous DXF")

    def interrupted(stream):
        stream.write("incomplete")
        raise OSError("disk full")

    monkeypatch.setattr(order.drawing.document, "write", interrupted)
    result = export_order(order, tmp_path, drawing_format="DXF")
    assert result.exit_code == 1 and not result.files
    assert "DXF EXPORT ERROR" in result.report
    assert output.read_bytes() == b"previous DXF"
    assert not list(tmp_path.glob(".param-dxf-*"))


def test_dxf_keeps_cassette_suffix_and_otkos_workbook(tmp_path, local_reference):
    cassette = prepare_order(local_reference("298.xlsx"), False)
    approx = export_order(cassette, tmp_path, drawing_format="DXF")
    assert approx.exit_code == 0
    assert approx.files == (tmp_path / "298_approx.dxf",)
    drawing = ezdxf.readfile(approx.files[0])
    assert any(
        entity.dxf.text == "APPROX - NO BEND ALLOWANCE"
        for entity in drawing.modelspace().query("TEXT")
    )

    otkos = prepare_order(local_reference("otkos_stepped.xlsx"), False)
    exact = export_order(otkos, tmp_path, drawing_format="DXF")
    assert exact.exit_code == 0
    assert exact.files == (
        tmp_path / "otkos_stepped.dxf",
        tmp_path / "otkos_stepped_with_area.xlsx",
    )
    edited = load_workbook(exact.files[1], data_only=True)
    try:
        (sheet,) = edited.worksheets
        headers = next(sheet.iter_rows(min_row=3, max_row=3, values_only=True))
        area_column = headers.index("Площадь изделия") + 1
        assert sheet.cell(row=4, column=area_column).value == pytest.approx(1.138)
    finally:
        edited.close()


def test_area_write_failure_still_reports_the_published_dwg(
    tmp_path, monkeypatch, captured_dwgs, local_reference
):
    source = local_reference("otkos_stepped.xlsx")
    order = prepare_order(source, False)
    assert order.intended_outputs(tmp_path) == (
        tmp_path / "otkos_stepped.dwg",
        tmp_path / "otkos_stepped_with_area.xlsx",
    )

    def fail(*args):
        raise PermissionError("destination XLSX is locked")

    monkeypatch.setattr(conversion, "write_areas", fail)
    result = export_order(order, tmp_path)
    assert result.exit_code == 1
    assert result.files == (tmp_path / "otkos_stepped.dwg",)
    assert "AREA XLSX ERROR" in result.report
    assert "1 DWG file(s) generated" in result.report
