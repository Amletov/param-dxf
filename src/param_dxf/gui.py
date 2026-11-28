"""Offline desktop interface for preparing, previewing and exporting an order."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QThread, QUrl, Qt, Slot
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from ezdxf.addons.drawing.pyqt import PyQtPlaybackBackend
from ezdxf.addons.drawing.recorder import Player

from param_dxf import APP_NAME, __version__
from param_dxf.conversion import (
    ConversionOutcome,
    PreparedOrder,
    export_order,
    prepare_order,
)
from param_dxf.diagnostics import Diagnostics, log_failure
from param_dxf.dwg_writer import configure_oda
from param_dxf.geometry import DEFAULT_GAP
from param_dxf.label_strokes import UnsupportedStrokeGlyphs, convert_labels_to_strokes
from param_dxf.naming import DrawingFormat
from param_dxf.preview import BACKGROUND, LAYER_COLORS, render_preview
from param_dxf.report import workbook_report

_LOG = logging.getLogger("param_dxf.gui")
_ARTCAM_LABELS = "Штриховые подписи для ArtCAM"
_PRODUCTS = {
    "otkos": "Откос",
    "cassette_3": "Кассета (3 стороны)",
    "cassette_4": "Кассета (4 стороны)",
    "akp": "АКП боковой",
    "akp_top": "АКП верхний",
}


class PreviewView(QGraphicsView):
    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor(BACKGROUND))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._has_drawing = False
        self._fit = True
        self._zoom = 1.0

    def clear_drawing(self) -> None:
        self.scene().clear()
        self._has_drawing = False
        self.setSceneRect(0, 0, 0, 0)
        self._fit = True
        self.resetTransform()

    def set_drawing(self, drawing: Player) -> bool:
        self.clear_drawing()
        drawing.replay(PyQtPlaybackBackend(self.scene()))
        bounds = self.scene().sceneRect()
        if bounds.isEmpty():
            return False
        self._has_drawing = True
        self.scale(1, -1)  # CAD modelspace uses a Y-up coordinate system.
        pad = max(1.0, min(bounds.height(), bounds.width()) * 0.03)
        self.setSceneRect(bounds.adjusted(-pad, -pad, pad, pad))
        self.fit_drawing()
        return True

    @Slot()
    def fit_drawing(self) -> None:
        if self._has_drawing:
            self._fit = True
            self._zoom = 1.0
            self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit:
            self.fit_drawing()

    def wheelEvent(self, event) -> None:
        if self._has_drawing:
            zoom = min(
                2_000.0, max(0.25, self._zoom * 1.2 ** (event.angleDelta().y() / 120))
            )
            self.scale(zoom / self._zoom, zoom / self._zoom)
            self._zoom = zoom
            self._fit = False
        event.accept()


@dataclass(frozen=True)
class PreviewResult:
    order: PreparedOrder
    vector: Player | None
    error: str | None = None


def _prepare_preview(
    path: Path, labels: bool, multiply: bool, gap: float, *, artcam_labels: bool
) -> PreviewResult:
    order = prepare_order(path, labels, multiply_qty=multiply, gap=gap)
    if order.drawing is None:
        return PreviewResult(order, None)
    document = order.drawing.document
    if artcam_labels:
        try:
            convert_labels_to_strokes(document)
        except UnsupportedStrokeGlyphs:
            return PreviewResult(
                order,
                None,
                "В подписях есть символы, которых нет в штриховом шрифте. "
                f"Снимите галочку «{_ARTCAM_LABELS}» и повторите предпросмотр "
                "для экспорта с редактируемым текстом.",
            )
    return PreviewResult(order, render_preview(document))


class _Worker(QThread):
    def __init__(
        self,
        stage: str,
        operation: Callable[[], PreviewResult | ConversionOutcome],
    ) -> None:
        super().__init__()
        self.stage = stage
        self.operation = operation
        self.result: PreviewResult | ConversionOutcome | None = None

    def run(self) -> None:
        try:
            self.result = self.operation()
        except Exception as exc:
            log_failure(self.stage, exc)


class MainWindow(QMainWindow):
    def __init__(self, diagnostics: Diagnostics) -> None:
        super().__init__()
        self._diagnostics = diagnostics
        self._drawing_format: DrawingFormat = (
            "DXF" if sys.platform == "win32" else "DWG"
        )
        self._order: PreparedOrder | None = None
        self._worker: _Worker | None = None
        self._written_directory: Path | None = None
        self.setWindowTitle(f"{APP_NAME} {__version__} — XLSX → {self._drawing_format}")
        self.resize(1024, 760)
        self._build_ui()
        self._refresh_actions()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        form = QFormLayout()
        root.addLayout(form)
        self.input_path = QLineEdit()
        self.input_path.setPlaceholderText("Выберите книгу Excel (.xlsx)")
        self.output_path = QLineEdit()
        self.output_path.setPlaceholderText("По умолчанию — папка исходного XLSX")
        self.input_browse = QPushButton("Выбрать XLSX…")
        self.output_browse = QPushButton("Выбрать папку…")
        for label, field, button in (
            ("Заявка:", self.input_path, self.input_browse),
            ("Папка вывода:", self.output_path, self.output_browse),
        ):
            row = QHBoxLayout()
            row.addWidget(field, 1)
            row.addWidget(button)
            form.addRow(label, row)
        options = QHBoxLayout()
        self.gap = QDoubleSpinBox()
        self.gap.setDecimals(6)
        self.gap.setRange(0.0, 1e12)
        self.gap.setValue(DEFAULT_GAP)
        self.gap.setSuffix(" мм")
        self.labels = QCheckBox("Подписи откосов и кассет")
        self.multiply = QCheckBox("Учесть количество (кроме АКП)")
        options.addWidget(self.gap)
        options.addWidget(self.labels)
        options.addWidget(self.multiply)
        options.addStretch()
        form.addRow("Зазор:", options)
        self.artcam_labels = QCheckBox(_ARTCAM_LABELS)
        self.artcam_labels.setToolTip(
            "Сохраняет подписи в DXF как одинарные штрихи. "
            "Снимите галочку, чтобы сохранить редактируемый текст."
        )
        is_dxf = self._drawing_format == "DXF"
        self.artcam_labels.setChecked(is_dxf)
        form.addRow(self.artcam_labels)
        self.artcam_labels.setVisible(is_dxf)

        actions = QHBoxLayout()
        self.preview_button = QPushButton("Предпросмотр")
        self.export_button = QPushButton(f"Экспорт {self._drawing_format}")
        self.fit_button = QPushButton("Показать всё")
        self.folder_button = QPushButton("Открыть папку результата")
        for button in (
            self.preview_button,
            self.export_button,
            self.fit_button,
            self.folder_button,
        ):
            actions.addWidget(button)
        actions.addStretch()
        root.addLayout(actions)
        if self._drawing_format == "DWG":
            oda_found = configure_oda()
            backend = (
                "Конвертер DWG найден."
                if oda_found
                else "Конвертер DWG не найден. Предпросмотр доступен без него."
            )
            _LOG.info("DWG backend available at startup: %s", oda_found)
        else:
            backend = "DXF 2018: экспорт без дополнительного ПО."
            _LOG.info("Direct DXF 2018 export enabled")
        root.addWidget(QLabel(backend))
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        root.addWidget(self.progress)

        split = QSplitter(Qt.Orientation.Vertical)
        self.preview = PreviewView()
        self.preview.setMinimumHeight(160)
        self.preview.setToolTip("Колесо — масштаб; перетаскивание — панорамирование")
        drawing_pane = QWidget()
        drawing_layout = QVBoxLayout(drawing_pane)
        drawing_layout.setContentsMargins(0, 0, 0, 0)
        drawing_layout.addWidget(self.preview, 1)
        legend = QLabel(
            " &nbsp; ".join(
                f'<span style="color: {LAYER_COLORS[layer]}">■</span> {title}'
                for layer, title in (
                    ("cut", "Рез"),
                    ("bend", "Гиб / фрезеровка"),
                    ("hole", "Отверстия"),
                    ("potay", "Зенковка"),
                    ("text", "Подписи"),
                )
            )
        )
        legend.setStyleSheet(f"background: {BACKGROUND}; color: white; padding: 4px")
        drawing_layout.addWidget(legend)
        split.addWidget(drawing_pane)
        tabs = QTabWidget()
        self.report = QPlainTextEdit(readOnly=True)
        tabs.addTab(self.report, "Отчёт")
        diagnostics_tab = QWidget()
        diagnostics_layout = QVBoxLayout(diagnostics_tab)
        self.log = QPlainTextEdit(readOnly=True)
        diagnostics_layout.addWidget(self.log)
        log_actions = QHBoxLayout()
        copy = QPushButton("Скопировать диагностику")
        log_folder = QPushButton("Открыть папку журнала")
        log_folder.setEnabled(self._diagnostics.file is not None)
        log_actions.addWidget(copy)
        log_actions.addWidget(log_folder)
        log_actions.addStretch()
        diagnostics_layout.addLayout(log_actions)
        tabs.addTab(diagnostics_tab, "Диагностика")
        split.addWidget(tabs)
        split.setSizes([440, 150])
        root.addWidget(split, 1)

        self.input_browse.clicked.connect(self._browse_input)
        self.output_browse.clicked.connect(self._browse_output)
        self.input_path.textChanged.connect(self._invalidate)
        self.gap.valueChanged.connect(self._invalidate)
        self.labels.toggled.connect(self._invalidate)
        self.multiply.toggled.connect(self._invalidate)
        self.artcam_labels.toggled.connect(self._invalidate)
        self.preview_button.clicked.connect(self._prepare)
        self.export_button.clicked.connect(self._export)
        self.fit_button.clicked.connect(self.preview.fit_drawing)
        self.folder_button.clicked.connect(self._open_output)
        copy.clicked.connect(self._copy_diagnostics)
        log_folder.clicked.connect(self._open_logs)
        self.status.setText("Выберите заявку XLSX для предпросмотра.")
        self._refresh_log()

    @Slot()
    def _browse_input(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Выбрать заявку", self.input_path.text(), "Книга Excel (*.xlsx)"
        )
        if selected:
            self.input_path.setText(selected)

    def _directory(self) -> Path:
        value = self.output_path.text().strip()
        return (
            Path(value).expanduser().absolute()
            if value
            else Path(self.input_path.text().strip()).expanduser().absolute().parent
        )

    @Slot()
    def _browse_output(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Выбрать папку вывода", str(self._directory())
        )
        if selected:
            self.output_path.setText(selected)

    @Slot()
    def _invalidate(self) -> None:
        self._order = None
        self._written_directory = None
        self.preview.clear_drawing()
        self.report.clear()
        self.status.setText("Подготовьте предпросмотр с текущими настройками.")
        self._refresh_actions()

    @Slot()
    def _prepare(self) -> None:
        if self._worker is not None:
            return
        path = Path(self.input_path.text().strip()).expanduser().absolute()
        if path.suffix.casefold() != ".xlsx" or not path.is_file():
            self.status.setText("Выберите существующий файл .xlsx.")
            return
        labels, multiply, gap = (
            self.labels.isChecked(),
            self.multiply.isChecked(),
            self.gap.value(),
        )
        artcam_labels = self._drawing_format == "DXF" and self.artcam_labels.isChecked()
        self._invalidate()
        self._start(
            "Подготовка предпросмотра",
            lambda: _prepare_preview(
                path, labels, multiply, gap, artcam_labels=artcam_labels
            ),
        )

    @Slot()
    def _export(self) -> None:
        order = self._order
        if order is None or order.drawing is None or self._worker is not None:
            return
        directory = self._directory()
        existing = [
            path.name
            for path in order.intended_outputs(directory, self._drawing_format)
            if path.exists()
        ]
        if (
            existing
            and QMessageBox.question(
                self,
                "Заменить файлы?",
                "Заменить существующие файлы?\n" + "\n".join(existing),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        drawing_format = self._drawing_format
        self._start(
            f"Экспорт {drawing_format}",
            lambda: export_order(order, directory, drawing_format=drawing_format),
        )

    def _start(
        self, stage: str, operation: Callable[[], PreviewResult | ConversionOutcome]
    ) -> None:
        self._worker = _Worker(stage, operation)
        self._worker.finished.connect(self._finished)
        self.status.setText(f"{stage}…")
        self._refresh_actions()
        self._worker.start()

    @Slot()
    def _finished(self) -> None:
        worker = self._worker
        assert worker is not None
        # The Python-owned wrapper must outlive the native thread's cleanup.
        worker.wait()
        self._worker = None
        result = worker.result
        if isinstance(result, PreviewResult):
            self._show_preview(result)
        elif isinstance(result, ConversionOutcome):
            self.report.setPlainText(
                result.report + "\n" + "\n".join(map(str, result.files))
            )
            self._written_directory = result.files[0].parent if result.files else None
            if result.exit_code == 0:
                self.status.setText(f"Готово. Записано файлов: {len(result.files)}.")
            elif result.files:
                self.status.setText(
                    f"{self._drawing_format} сохранён, но не все результаты записаны. См. отчёт."
                )
            else:
                self.status.setText(f"{self._drawing_format} не записан. См. отчёт.")
        else:
            self.status.setText(
                f"{worker.stage}: произошла ошибка. См. вкладку «Диагностика»."
            )
        self._refresh_log()
        self._refresh_actions()

    def _show_preview(self, result: PreviewResult) -> None:
        order = result.order
        details = workbook_report(
            order.workbook, drawing_format=self._drawing_format
        ).rsplit("\nTotal:", 1)[0]
        self.report.setPlainText(details)
        if result.error is not None:
            self.status.setText(result.error)
            return
        if order.already_done:
            self.status.setText("Все позиции уже изготовлены. Файлы не создаются.")
            return
        if result.vector is None or order.drawing is None:
            self.status.setText("Нет деталей для экспорта. См. отчёт.")
            return
        try:
            displayed = self.preview.set_drawing(result.vector)
        except Exception as exc:
            log_failure("Displaying preview", exc)
            self.preview.clear_drawing()
            displayed = False
        if not displayed:
            _LOG.error("Qt rejected the generated vector preview")
            self.status.setText(
                "Не удалось показать чертёж. См. вкладку «Диагностика»."
            )
            return
        self._order = order
        (sheet,) = order.workbook.sheets
        product = _PRODUCTS.get(sheet.product_type or "", "Изделия")
        warning = (
            " Приблизительная геометрия: без припуска на гиб."
            if order.approximate
            else ""
        )
        self.status.setText(
            f"{product}. Экземпляров: {order.drawing.instance_count}.{warning}"
        )

    def _refresh_actions(self) -> None:
        idle = self._worker is None
        self.progress.setVisible(not idle)
        for control in (
            self.input_path,
            self.output_path,
            self.input_browse,
            self.output_browse,
            self.gap,
            self.labels,
            self.multiply,
            self.artcam_labels,
        ):
            control.setEnabled(idle)
        self.preview_button.setEnabled(idle and bool(self.input_path.text().strip()))
        self.export_button.setEnabled(idle and self._order is not None)
        self.fit_button.setEnabled(self._order is not None)
        self.folder_button.setEnabled(idle and self._written_directory is not None)

    def _refresh_log(self) -> None:
        self.log.setPlainText(self._diagnostics.text())

    @Slot()
    def _copy_diagnostics(self) -> None:
        self._refresh_log()
        QApplication.clipboard().setText(self._diagnostics.text())

    @Slot()
    def _open_logs(self) -> None:
        if self._diagnostics.file is not None:
            self._open_directory(self._diagnostics.file.parent)

    @Slot()
    def _open_output(self) -> None:
        if self._written_directory is not None:
            self._open_directory(self._written_directory)

    def _open_directory(self, path: Path) -> None:
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.status.setText("Не удалось открыть папку.")

    def closeEvent(self, event) -> None:
        if self._worker is not None:
            event.ignore()
            self.status.setText("Дождитесь завершения текущей операции.")
        else:
            super().closeEvent(event)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Графический интерфейс конвертера XLSX → DXF (Windows) / DWG (macOS)."
    )
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument(
        "input", nargs="?", type=Path, help="XLSX для предпросмотра при запуске"
    )
    args = parser.parse_args(argv)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("param-dxf")
    app.setApplicationDisplayName(f"{APP_NAME} {__version__}")
    app.setApplicationVersion(__version__)
    default = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation
    )
    diagnostics = Diagnostics(args.log_dir or Path(default) / "logs", debug=args.debug)
    window = MainWindow(diagnostics)
    window.show()
    if args.input is not None:
        window.input_path.setText(str(args.input))
        window.preview_button.click()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
