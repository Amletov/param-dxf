import logging
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication
from ezdxf.addons.drawing.recorder import PathRecord

from param_dxf import __version__, gui
from param_dxf.diagnostics import Diagnostics, log_failure
from param_dxf.preview import render_preview


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _finish(window):
    worker = window._worker
    assert worker is not None
    assert worker.wait(5_000)
    QApplication.processEvents()
    assert window._worker is None


@pytest.mark.parametrize(
    ("platform", "extension"), [("darwin", "dwg"), ("win32", "dxf")]
)
def test_gui_preview_works_without_oda_and_exports(
    app, tmp_path, monkeypatch, captured_dwgs, akp_workbook, platform, extension
):
    monkeypatch.setattr(gui, "sys", SimpleNamespace(platform=platform))

    def probe_oda():
        assert platform != "win32", "Windows GUI must not look for ODA"
        return False

    monkeypatch.setattr(gui, "configure_oda", probe_oda)
    logger = logging.getLogger("param_dxf")
    monkeypatch.setattr(logger, "handlers", list(logger.handlers))
    monkeypatch.setattr(logger, "level", logger.level)
    diagnostics = Diagnostics(tmp_path / "logs")
    window = gui.MainWindow(diagnostics)
    assert f"ParamDXF {__version__}" in window.windowTitle()
    assert window.export_button.text() == f"Экспорт {extension.upper()}"
    output = tmp_path / "выход"
    window.input_path.setText(str(akp_workbook))
    window.output_path.setText(str(output))
    window.preview_button.click()
    assert not window.export_button.isEnabled()
    _finish(window)

    assert window.status.text().startswith("АКП")
    assert window.preview.scene().items()
    assert window.preview.transform().m22() < 0
    assert not output.exists()
    assert window._order is not None and window._order.drawing is not None
    document = window._order.drawing.document
    drawing = render_preview(document)
    marking = [
        record
        for record in drawing.records
        if drawing.properties[record.property_hash].layer == "text"
    ]
    assert marking and all(isinstance(record, PathRecord) for record in marking)

    # Changing only the destination doesn't invalidate the preview.
    output = tmp_path / "новый выход"
    window.output_path.setText(str(output))
    window.export_button.click()
    _finish(window)
    target = output / f"akp_r.{extension}"
    assert target.is_file()
    assert captured_dwgs == ({target: document} if extension == "dwg" else {})
    assert f"1 {extension.upper()} file(s) generated" in window.report.toPlainText()
    assert window.folder_button.isEnabled()
    assert "Export complete" in diagnostics.text()

    window.gap.setValue(25)
    assert not window.export_button.isEnabled()
    assert not window.preview.scene().items()
    window.close()


def test_logged_exception_keeps_workbook_values_out(tmp_path, monkeypatch):
    logger = logging.getLogger("param_dxf")
    monkeypatch.setattr(logger, "handlers", list(logger.handlers))
    monkeypatch.setattr(logger, "level", logger.level)
    diagnostics = Diagnostics(tmp_path)
    try:
        raise ValueError("secret-cell-value")
    except ValueError as exc:
        log_failure("Reading workbook", exc)
    assert diagnostics.file is not None
    log = diagnostics.file.read_text(encoding="utf-8")
    assert "Reading workbook: ValueError" in log
    assert "test_gui.py:" in log
    assert "secret-cell-value" not in log
