from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

try:
    from PySide6.QtCore import QSettings, Qt, QTimer
    from PySide6.QtGui import QAction, QCursor
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGroupBox,
        QHBoxLayout,
        QHeaderView,
        QInputDialog,
        QLabel,
        QLineEdit,
        QListWidget,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPushButton,
        QSizePolicy,
        QSpinBox,
        QSplitter,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "Missing GUI dependencies. Run .\\setup_venv.ps1, then .\\run_app.ps1.\n\n"
        f"Original error: {exc}"
    ) from exc

from .analysis import analyze_transfer, split_output_segments, split_transfer_segments
from .database import DataStore
from .export import export_curve_rows, export_processed_dataset
from .models import AnalysisResult, CurveType, DeviceParameters, RawCurve
from .parser import parse_b1500_csv
from .units import ci_to_f_per_m2, format_float, length_to_m


def runtime_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def data_dir() -> Path:
    path = runtime_root() / "TFT_Data"
    path.mkdir(parents=True, exist_ok=True)
    return path


STYLE_SHEET = """
QMainWindow, QWidget {
    background: #f5f5f7;
    color: #1d1d1f;
    font-family: "Segoe UI", "Microsoft YaHei UI", Arial;
    font-size: 12px;
}
QLabel#Title {
    color: #1d1d1f;
    font-size: 24px;
    font-weight: 700;
}
QLabel#Subtitle {
    color: #6e6e73;
    font-size: 12px;
}
QFrame#TopBar, QFrame#Panel, QFrame#PlotPanel {
    background: #ffffff;
    border: 1px solid #e5e5ea;
    border-radius: 14px;
}
QFrame#TablePanel {
    background: #ffffff;
    border: 1px solid #e5e5ea;
    border-radius: 14px;
}
QGroupBox {
    background: #ffffff;
    border: 1px solid #e5e5ea;
    border-radius: 14px;
    margin-top: 12px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #3a3a3c;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #d1d1d6;
    border-radius: 9px;
    color: #1d1d1f;
    min-height: 30px;
    padding: 4px 13px;
}
QPushButton:hover {
    border-color: #a2a2a8;
    background: #f9f9fb;
}
QPushButton:pressed {
    background: #eeeeef;
}
QPushButton#PrimaryButton {
    background: #007aff;
    border-color: #007aff;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover {
    background: #006ee6;
}
QPushButton#DangerButton:hover {
    border-color: #ffb3ad;
    color: #d70015;
}
QLineEdit, QComboBox {
    background: #fbfbfd;
    border: 1px solid #d1d1d6;
    border-radius: 9px;
    min-height: 29px;
    padding: 2px 9px;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #007aff;
}
QListWidget, QTableWidget {
    background: #ffffff;
    border: 1px solid #e5e5ea;
    border-radius: 12px;
    alternate-background-color: #fafafa;
    selection-background-color: #d8ebff;
    selection-color: #1d1d1f;
}
QHeaderView::section {
    background: #f7f7f9;
    border: 0;
    border-right: 1px solid #e5e5ea;
    border-bottom: 1px solid #e5e5ea;
    padding: 7px 8px;
    color: #3a3a3c;
    font-weight: 600;
}
QTableWidget::item {
    padding: 6px 8px;
}
QLabel#MetricCard {
    background: #ffffff;
    border: 1px solid #e5e5ea;
    border-radius: 14px;
    padding: 10px 12px;
    color: #1d1d1f;
}
QSplitter::handle {
    background: #d8d8de;
    border-radius: 2px;
}
QSplitter::handle:horizontal {
    width: 4px;
    margin: 0;
}
QSplitter::handle:vertical {
    height: 5px;
    margin: 0;
}
QSplitter::handle:hover {
    background: #a7cfff;
}
QSplitter#MainSplitter::handle:horizontal {
    background: #c7c7cc;
    width: 4px;
    margin: 0;
}
QSplitter#MainSplitter::handle:horizontal:hover {
    background: #007aff;
}
QSplitter#ContentSplitter::handle:vertical,
QSplitter#ControlsSplitter::handle:vertical {
    background: #d1d1d6;
    height: 5px;
    margin: 0 18px;
}
"""


class DropArea(QLabel):
    def __init__(self, on_files) -> None:
        super().__init__("Drop CSV files here\nor use Import CSV")
        self.on_files = on_files
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(96)
        self.setStyleSheet(
            "QLabel { border: 2px dashed #a7cfff; border-radius: 14px; "
            "background: #f8fbff; color: #3a3a3c; padding: 16px; font-weight: 600; }"
        )

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        self.on_files([path for path in paths if path.suffix.lower() == ".csv"])


class ExportResolutionDialog(QDialog):
    def __init__(self, parent: QWidget, width_px: int, height_px: int, dpi: int = 300) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export resolution")
        layout = QFormLayout(self)

        self.width_input = QSpinBox()
        self.width_input.setRange(400, 20000)
        self.width_input.setSingleStep(100)
        self.width_input.setValue(width_px)
        self.height_input = QSpinBox()
        self.height_input.setRange(300, 20000)
        self.height_input.setSingleStep(100)
        self.height_input.setValue(height_px)
        self.dpi_input = QSpinBox()
        self.dpi_input.setRange(72, 1200)
        self.dpi_input.setSingleStep(50)
        self.dpi_input.setValue(dpi)

        layout.addRow("Width (px)", self.width_input)
        layout.addRow("Height (px)", self.height_input)
        layout.addRow("DPI", self.dpi_input)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def values(self) -> tuple[int, int, int]:
        return self.width_input.value(), self.height_input.value(), self.dpi_input.value()


class MultiCurveWindow(QMainWindow):
    def __init__(
        self,
        parent: "MainWindow",
        curves: list[dict[str, Any]],
        line_width: float,
        line_alpha: float,
    ) -> None:
        super().__init__(parent)
        self.parent_window = parent
        self.curves = curves
        self.line_width = line_width
        self.line_alpha = line_alpha
        self._legend_artist_map: dict[Any, list[Any]] = {}
        self._legend_entries: list[tuple[Any, str, list[Any]]] = []
        self.setWindowTitle(f"Selected curves and distributions ({len(curves)})")
        self.resize(1280, 720)

        root = QWidget()
        layout = QVBoxLayout(root)
        actions = QHBoxLayout()
        title = QLabel(f"{len(curves)} selected curves")
        title.setStyleSheet("font-weight: 700; color: #111827;")
        save_button = QPushButton("Save Figure")
        save_button.clicked.connect(self.save_figure)
        actions.addWidget(title)
        actions.addStretch()
        actions.addWidget(save_button)
        layout.addLayout(actions)

        self.figure = Figure(figsize=(12, 6), tight_layout=True, facecolor="#ffffff")
        self.canvas = FigureCanvas(self.figure)
        self.canvas.mpl_connect("pick_event", self._on_plot_pick)
        self.canvas.mpl_connect("key_press_event", self._on_plot_key_press)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.canvas, 1)
        self.setCentralWidget(root)
        self._draw()

    def _draw(self) -> None:
        self.figure.clear()
        grid = self.figure.add_gridspec(1, 2, width_ratios=[2.1, 1.0], wspace=0.28)
        curve_ax = self.figure.add_subplot(grid[0, 0])
        right_grid = grid[0, 1].subgridspec(3, 1, hspace=0.52)
        distribution_axes = [self.figure.add_subplot(right_grid[idx, 0]) for idx in range(3)]
        self._legend_artist_map.clear()
        self._legend_entries = self.parent_window._draw_curves_on_axes(
            curve_ax,
            self.curves,
            show_single_metrics=False,
            show_single_threshold=False,
            line_width=self.line_width,
            line_alpha=self.line_alpha,
        )
        self._make_legend_interactive(curve_ax, self._legend_entries)
        self.parent_window._draw_distribution_axes(distribution_axes, self.curves)
        self.canvas.draw_idle()

    def _make_legend_interactive(self, ax, entries: list[tuple[Any, str, list[Any]]]) -> None:
        if not entries:
            return
        existing = ax.get_legend()
        if existing is not None:
            existing.remove()
        legend = ax.legend(
            [entry[0] for entry in entries],
            [entry[1] for entry in entries],
            fontsize=8,
            loc="best",
            framealpha=0.82,
            labelspacing=0.35,
            handlelength=1.6,
            borderpad=0.4,
        )
        legend.set_draggable(True)
        for legend_item, (_, _, originals) in zip(legend.legend_handles, entries):
            legend_item.set_picker(True)
            legend_item.set_pickradius(6)
            self._legend_artist_map[legend_item] = originals
        for legend_text, (_, _, originals) in zip(legend.get_texts(), entries):
            legend_text.set_picker(True)
            self._legend_artist_map[legend_text] = originals

    def _on_plot_pick(self, event) -> None:
        originals = self._legend_artist_map.get(event.artist)
        if not originals:
            return
        mouse_event = event.mouseevent
        button = getattr(mouse_event, "button", None)
        is_right_click = button == 3 or str(button).lower().endswith("right")
        if is_right_click:
            menu = QMenu(self)
            hide_curve_action = menu.addAction("Hide this curve")
            hide_legend_action = menu.addAction("Hide legend")
            chosen = menu.exec(QCursor.pos())
            if chosen == hide_curve_action:
                for original in originals:
                    original.set_visible(False)
                event.artist.set_alpha(0.25)
            elif chosen == hide_legend_action:
                self._hide_legend()
            else:
                return
        else:
            visible = not originals[0].get_visible()
            for original in originals:
                original.set_visible(visible)
            event.artist.set_alpha(1.0 if visible else 0.25)
        self.canvas.draw_idle()

    def _hide_legend(self) -> None:
        for ax in self.figure.axes:
            legend = ax.get_legend()
            if legend is not None:
                legend.remove()
        self._legend_artist_map.clear()
        self.canvas.draw_idle()

    def _on_plot_key_press(self, event) -> None:
        if event.key in {"delete", "backspace"}:
            self._hide_legend()

    def save_figure(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save figure",
            str(self.parent_window.data_dir / "selected_curves_distribution.png"),
            "PNG Image (*.png);;PDF (*.pdf)",
        )
        if not path:
            return
        if self.parent_window._save_figure_with_resolution(self.figure, path, 3200, 1800):
            self.statusBar().showMessage(f"Figure saved: {path}")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("TFT DC Data Processor")
        self.setMinimumSize(0, 0)
        self.resize(1360, 860)
        self.setStyleSheet(STYLE_SHEET)
        self.data_dir = data_dir()
        self.store = DataStore(self.data_dir / "tft_dc_data.sqlite3")
        self.settings = QSettings("TFTDataProcessing", "TFTDCApp")
        self.curve_rows: list[Any] = []
        self.batch_ids: list[int | None] = [None]
        self.metric_total = QLabel()
        self.metric_transfer = QLabel()
        self.metric_output = QLabel()
        self.metric_warnings = QLabel()
        self._updating_table = False
        self._legend_artist_map: dict[Any, list[Any]] = {}
        self._legend_entries: list[tuple[Any, str, list[Any]]] = []
        self._multi_curve_windows: list[MultiCurveWindow] = []
        self._auto_recalculate_timer = QTimer(self)
        self._auto_recalculate_timer.setSingleShot(True)
        self._auto_recalculate_timer.timeout.connect(self._auto_recalculate_selected)
        self._build_ui()
        self._load_batches()
        self.refresh_curves()

    def closeEvent(self, event) -> None:
        self.store.close()
        super().closeEvent(event)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(14, 14, 14, 14)
        root_layout.setSpacing(12)
        self.setCentralWidget(root)

        root_layout.addWidget(self._build_top_bar())

        splitter = QSplitter(Qt.Horizontal)
        splitter.setObjectName("MainSplitter")
        splitter.setChildrenCollapsible(True)
        splitter.setHandleWidth(4)
        root_layout.addWidget(splitter, 1)

        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_main_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 1600])

        delete_action = QAction("Delete Selected Records", self)
        delete_action.triggered.connect(self.delete_selected_curves)
        self.menuBar().addAction(delete_action)
        self.statusBar().showMessage("Ready")

    def _build_top_bar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TopBar")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        title_box = QVBoxLayout()
        title = QLabel("TFT DC Data Processor")
        title.setObjectName("Title")
        subtitle = QLabel("Batch import, parameter extraction, plotting, and processed-data export")
        subtitle.setObjectName("Subtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        import_button = QPushButton("Import CSV")
        import_button.setObjectName("PrimaryButton")
        import_button.clicked.connect(self.choose_files)
        export_selected_button = QPushButton("Export Selected")
        export_selected_button.clicked.connect(self.export_selected)
        export_all_button = QPushButton("Export All")
        export_all_button.clicked.connect(self.export_all_processed)
        delete_button = QPushButton("Delete Selected")
        delete_button.setObjectName("DangerButton")
        delete_button.clicked.connect(self.delete_selected_curves)
        save_fig_button = QPushButton("Save Figure")
        save_fig_button.clicked.connect(self.save_figure)

        layout.addLayout(title_box, 1)
        layout.addWidget(import_button)
        layout.addWidget(export_selected_button)
        layout.addWidget(export_all_button)
        layout.addWidget(delete_button)
        layout.addWidget(save_fig_button)
        return frame

    def _build_left_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        panel.setMinimumWidth(0)
        panel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        self.drop_area = DropArea(self.import_files)
        self.drop_area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout.addWidget(self.drop_area)

        controls_splitter = QSplitter(Qt.Vertical)
        controls_splitter.setObjectName("ControlsSplitter")
        controls_splitter.setChildrenCollapsible(True)
        controls_splitter.setHandleWidth(7)
        layout.addWidget(controls_splitter, 1)

        param_box = QGroupBox("Device Parameters")
        form = QFormLayout(param_box)
        form.setLabelAlignment(Qt.AlignLeft)
        self.width_input = QLineEdit(self.settings.value("defaults/width", "1000"))
        self.length_input = QLineEdit(self.settings.value("defaults/length", "100"))
        self.ci_input = QLineEdit(self.settings.value("defaults/ci", "10"))
        self.iref_input = QLineEdit(self.settings.value("defaults/iref", "1e-10"))
        self.width_unit = QComboBox()
        self.width_unit.addItems(["um", "m"])
        self.length_unit = QComboBox()
        self.length_unit.addItems(["um", "m"])
        self.ci_unit = QComboBox()
        self.ci_unit.addItems(["nF/cm^2", "F/m^2"])
        self.width_unit.setCurrentText(self.settings.value("defaults/width_unit", "um"))
        self.length_unit.setCurrentText(self.settings.value("defaults/length_unit", "um"))
        self.ci_unit.setCurrentText(self.settings.value("defaults/ci_unit", "nF/cm^2"))
        recalculate_button = QPushButton("Apply to Selected")
        recalculate_button.clicked.connect(self.recalculate_selected)
        form.addRow("W", self._unit_row(self.width_input, self.width_unit))
        form.addRow("L", self._unit_row(self.length_input, self.length_unit))
        form.addRow("Ci", self._unit_row(self.ci_input, self.ci_unit))
        form.addRow("Iref factor (A)", self.iref_input)
        form.addRow("", recalculate_button)

        for field in (self.width_input, self.length_input, self.ci_input, self.iref_input):
            field.textChanged.connect(self._schedule_parameter_update)
        for combo in (self.width_unit, self.length_unit, self.ci_unit):
            combo.currentIndexChanged.connect(self._schedule_parameter_update)

        batch_box = QGroupBox("Batch Management")
        batch_layout = QVBoxLayout(batch_box)
        batch_buttons = QHBoxLayout()
        add_batch = QPushButton("New")
        rename_batch = QPushButton("Rename")
        delete_batch = QPushButton("Delete")
        delete_batch.setObjectName("DangerButton")
        assign_batch = QPushButton("Assign")
        add_batch.clicked.connect(self.add_batch)
        rename_batch.clicked.connect(self.rename_batch)
        delete_batch.clicked.connect(self.delete_batch)
        assign_batch.clicked.connect(self.assign_selected_batch)
        batch_buttons.addWidget(add_batch)
        batch_buttons.addWidget(rename_batch)
        batch_buttons.addWidget(delete_batch)
        batch_buttons.addWidget(assign_batch)
        self.batch_list = QListWidget()
        self.batch_list.setAlternatingRowColors(True)
        self.batch_list.currentRowChanged.connect(self.refresh_curves)
        self.assign_combo = QComboBox()
        batch_layout.addLayout(batch_buttons)
        batch_layout.addWidget(self.batch_list, 1)
        batch_layout.addWidget(QLabel("Assign target"))
        batch_layout.addWidget(self.assign_combo)
        controls_splitter.addWidget(param_box)
        controls_splitter.addWidget(batch_box)

        filter_box = QGroupBox("Filters")
        filter_layout = QFormLayout(filter_box)
        self.type_filter = QComboBox()
        self.type_filter.addItem("All types", None)
        self.type_filter.addItem("Linear", CurveType.TRANSFER_LINEAR)
        self.type_filter.addItem("Saturated", CurveType.TRANSFER_SATURATION)
        self.type_filter.addItem("Output", CurveType.OUTPUT)
        self.type_filter.currentIndexChanged.connect(self.refresh_curves)
        filter_layout.addRow("Curve type", self.type_filter)
        controls_splitter.addWidget(filter_box)

        style_box = QGroupBox("Plot Style")
        style_layout = QFormLayout(style_box)
        self.color_palette_combo = QComboBox()
        self.color_palette_combo.addItems(
            ["Office", "Office dark", "Office vivid", "Standard", "High contrast", "Warm", "Gray", "Custom RGB"]
        )
        self.color_palette_combo.setCurrentText(self.settings.value("plot/color_palette", "Office"))
        self.custom_rgb_input = QLineEdit(self.settings.value("plot/custom_rgb", "#4472C4; #ED7D31; #A5A5A5"))
        self.custom_rgb_input.setPlaceholderText("#4472C4; #ED7D31 or 68,114,196; 237,125,49")
        self.line_width_combo = QComboBox()
        self.line_width_combo.addItems(["1.0", "1.5", "1.8", "2.2", "2.8", "3.5"])
        self.line_width_combo.setCurrentText(self.settings.value("plot/line_width", "1.8"))
        self.alpha_combo = QComboBox()
        self.alpha_combo.addItems(["100%", "90%", "80%", "70%", "60%", "50%", "40%", "30%", "20%"])
        self.alpha_combo.setCurrentText(self.settings.value("plot/alpha", "100%"))
        self.color_palette_combo.currentIndexChanged.connect(self._plot_style_changed)
        self.custom_rgb_input.textChanged.connect(self._plot_style_changed)
        self.line_width_combo.currentIndexChanged.connect(self._plot_style_changed)
        self.alpha_combo.currentIndexChanged.connect(self._plot_style_changed)
        style_layout.addRow("Colors", self.color_palette_combo)
        style_layout.addRow("Custom RGB", self.custom_rgb_input)
        style_layout.addRow("Line width", self.line_width_combo)
        style_layout.addRow("Opacity", self.alpha_combo)
        controls_splitter.addWidget(style_box)
        controls_splitter.setStretchFactor(0, 0)
        controls_splitter.setStretchFactor(1, 1)
        controls_splitter.setStretchFactor(2, 0)
        controls_splitter.setStretchFactor(3, 0)
        controls_splitter.setSizes([170, 260, 120, 170])

        return panel

    def _build_main_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        metrics = QHBoxLayout()
        for label in (self.metric_total, self.metric_transfer, self.metric_output, self.metric_warnings):
            label.setObjectName("MetricCard")
            label.setMinimumHeight(0)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            metrics.addWidget(label)
        layout.addLayout(metrics)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            [
                "ID",
                "Type",
                "Batch",
                "Vth (V)",
                "gm (S)",
                "mu (cm2/Vs)",
                "SS (mV/dec)",
                "VD (V)",
                "Message",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.Stretch)
        self.table.horizontalHeader().sectionClicked.connect(self._table_header_clicked)
        self.table.itemSelectionChanged.connect(self._table_selection_changed)
        self.table.itemChanged.connect(self._table_item_changed)
        self.table.customContextMenuRequested.connect(self._show_table_context_menu)
        table_panel = QFrame()
        table_panel.setObjectName("TablePanel")
        table_layout = QVBoxLayout(table_panel)
        table_layout.setContentsMargins(12, 12, 12, 12)
        table_header = QHBoxLayout()
        table_label = QLabel("Data Records")
        table_label.setStyleSheet("font-weight: 700; color: #1d1d1f;")
        table_header.addWidget(table_label)
        table_header.addStretch()
        table_layout.addLayout(table_header)
        table_layout.addWidget(self.table, 1)

        plot_panel = QFrame()
        plot_panel.setObjectName("PlotPanel")
        plot_layout = QVBoxLayout(plot_panel)
        plot_layout.setContentsMargins(12, 12, 12, 12)
        plot_actions = QHBoxLayout()
        plot_label = QLabel("Visualization")
        plot_label.setStyleSheet("font-weight: 700; color: #111827;")
        plot_curves = QPushButton("Plot Selected Curves")
        plot_distribution = QPushButton("Plot Distribution")
        plot_curves.clicked.connect(self.plot_selected_curves)
        plot_distribution.clicked.connect(self.plot_distribution)
        plot_actions.addWidget(plot_label)
        plot_actions.addStretch()
        plot_actions.addWidget(plot_curves)
        plot_actions.addWidget(plot_distribution)
        plot_layout.addLayout(plot_actions)

        self.figure = Figure(figsize=(8, 5), tight_layout=True, facecolor="#ffffff")
        self.canvas = FigureCanvas(self.figure)
        self.canvas.mpl_connect("pick_event", self._on_plot_pick)
        self.canvas.mpl_connect("key_press_event", self._on_plot_key_press)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        plot_layout.addWidget(self.canvas, 1)

        content_splitter = QSplitter(Qt.Vertical)
        content_splitter.setObjectName("ContentSplitter")
        content_splitter.setChildrenCollapsible(True)
        content_splitter.setHandleWidth(8)
        content_splitter.addWidget(table_panel)
        content_splitter.addWidget(plot_panel)
        content_splitter.setStretchFactor(0, 3)
        content_splitter.setStretchFactor(1, 4)
        content_splitter.setSizes([320, 430])
        layout.addWidget(content_splitter, 1)

        return panel

    def _unit_row(self, field: QLineEdit, combo: QComboBox) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(field, 1)
        layout.addWidget(combo)
        return widget

    def choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Select CSV files", str(runtime_root()), "CSV Files (*.csv)")
        self.import_files([Path(file) for file in files])

    def import_files(self, paths: list[Path]) -> None:
        if not paths:
            return
        params = self._device_params()
        if params is None:
            return
        self._save_current_defaults()
        batch_id = self._selected_batch_id()
        imported = 0
        errors: list[str] = []
        for path in paths:
            try:
                curve = parse_b1500_csv(path)
                result = (
                    analyze_transfer(curve, params)
                    if curve.curve_type in {CurveType.TRANSFER_LINEAR, CurveType.TRANSFER_SATURATION}
                    else AnalysisResult(status="ok", message="Output curve imported")
                )
                self.store.save_curve(curve, params, result, batch_id)
                imported += 1
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")
        self.refresh_curves()
        self.statusBar().showMessage(f"Imported {imported} file(s)")
        message = f"Imported {imported} file(s)."
        if errors:
            message += "\n\n" + "\n".join(errors[:6])
        QMessageBox.information(self, "Import complete", message)

    def _selected_curve_type(self) -> CurveType | None:
        if not hasattr(self, "type_filter"):
            return None
        return _normalize_curve_type(self.type_filter.currentData())

    def _set_curve_type_filter(self, curve_type: CurveType | None) -> None:
        if not hasattr(self, "type_filter"):
            return
        target = _normalize_curve_type(curve_type)
        for index in range(self.type_filter.count()):
            if _normalize_curve_type(self.type_filter.itemData(index)) == target:
                if self.type_filter.currentIndex() == index:
                    self.refresh_curves()
                else:
                    self.type_filter.setCurrentIndex(index)
                return

    def _table_header_clicked(self, section: int) -> None:
        if section != 1:
            return
        menu = QMenu(self)
        options: list[tuple[str, CurveType | None]] = [
            ("All types", None),
            ("Linear", CurveType.TRANSFER_LINEAR),
            ("Saturated", CurveType.TRANSFER_SATURATION),
            ("Output", CurveType.OUTPUT),
        ]
        current_type = self._selected_curve_type()
        for label, curve_type in options:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(curve_type == current_type)
            action.setData(curve_type.value if curve_type is not None else None)
        header = self.table.horizontalHeader()
        x_position = header.sectionViewportPosition(section)
        position = header.mapToGlobal(header.rect().topLeft())
        position.setX(position.x() + x_position)
        position.setY(position.y() + header.height())
        chosen = menu.exec(position)
        if chosen is not None:
            self._set_curve_type_filter(_normalize_curve_type(chosen.data()))

    def refresh_curves(self) -> None:
        batch_id = self._selected_batch_id()
        curve_type = self._selected_curve_type()
        self.curve_rows = self.store.list_curves(batch_id=batch_id, curve_type=curve_type)
        if self._backfill_missing_analysis(self.curve_rows):
            self.curve_rows = self.store.list_curves(batch_id=batch_id, curve_type=curve_type)
        self._updating_table = True
        self.table.setRowCount(len(self.curve_rows))
        for row_idx, row in enumerate(self.curve_rows):
            values = [
                row_idx + 1,
                _curve_type_label(row["curve_type"]),
                row["batch_name"] or "",
                format_float(row["vth_v"]),
                format_float(row["gm_max_s"]),
                format_float(row["mobility_cm2_per_vs"]),
                _format_ss_mv(row["ss_v_per_dec"]),
                format_float(row["vd_v"]),
                row["message"],
            ]
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col_idx == 0:
                    item.setData(Qt.UserRole, int(row["id"]))
                if col_idx not in {2, 8}:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if col_idx in {3, 4, 5, 6, 7}:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row_idx, col_idx, item)
        self._updating_table = False
        self._update_metrics()

    def recalculate_selected(self) -> None:
        params = self._device_params()
        if params is None:
            return
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            curve_ids = [int(row["id"]) for row in self.curve_rows]
            if not curve_ids:
                return
            answer = QMessageBox.question(
                self,
                "Apply parameters",
                f"No table rows are selected. Recalculate {len(curve_ids)} visible record(s) with current parameters?",
            )
            if answer != QMessageBox.Yes:
                return

        updated = 0
        skipped = 0
        for curve_id in curve_ids:
            curve_data = self.store.get_curve(curve_id)
            raw = _raw_curve_from_db(curve_data)
            if raw.curve_type in {CurveType.TRANSFER_LINEAR, CurveType.TRANSFER_SATURATION}:
                result = analyze_transfer(raw, params)
            else:
                result = AnalysisResult(status="ok", message="Output curve imported")
                skipped += 1
            self.store.update_curve_analysis(curve_id, params, result)
            updated += 1
        self.refresh_curves()
        self._restore_selection(curve_ids)
        self.plot_selected()
        self.statusBar().showMessage(f"Recalculated {updated} record(s); output curves skipped: {skipped}")

    def _table_selection_changed(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            return
        if len(curve_ids) == 1:
            self.plot_selected()
        else:
            self.statusBar().showMessage(
                f"{len(curve_ids)} curves selected. Click Plot Selected Curves to open a combined window."
            )

    def plot_selected(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            return
        if len(curve_ids) != 1:
            self.statusBar().showMessage(
                f"{len(curve_ids)} curves selected. Keeping the current single-curve view."
            )
            return
        curves = [self.store.get_curve(curve_id) for curve_id in curve_ids]
        self.figure.clear()
        self._legend_artist_map.clear()
        self._legend_entries.clear()
        ax = self.figure.add_subplot(111)
        self._draw_curves_on_axes(
            ax,
            curves,
            show_single_metrics=True,
            show_single_threshold=True,
            line_width=self._plot_line_width(),
            line_alpha=self._plot_alpha(),
            interactive_legend=True,
        )
        self.canvas.draw_idle()

    def plot_selected_curves(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            QMessageBox.warning(self, "No selection", "Select one or more records in the table first.")
            return
        if len(curve_ids) == 1:
            self.plot_selected()
            return
        curves = [self.store.get_curve(curve_id) for curve_id in curve_ids]
        window = MultiCurveWindow(self, curves, self._plot_line_width(), self._plot_alpha())
        window.destroyed.connect(lambda _=None, target=window: self._forget_multi_curve_window(target))
        self._multi_curve_windows.append(window)
        window.show()

    def _forget_multi_curve_window(self, window: MultiCurveWindow) -> None:
        if window in self._multi_curve_windows:
            self._multi_curve_windows.remove(window)

    def _draw_curves_on_axes(
        self,
        ax,
        curves: list[dict[str, Any]],
        show_single_metrics: bool,
        show_single_threshold: bool,
        line_width: float,
        line_alpha: float,
        interactive_legend: bool = False,
    ) -> list[tuple[Any, str, list[Any]]]:
        ax.set_facecolor("#ffffff")
        legend_entries: list[tuple[Any, str, list[Any]]] = []
        for curve_idx, curve_data in enumerate(curves):
            raw = _raw_curve_from_db(curve_data)
            short_name = _short_curve_label(curve_data["file_name"])
            if raw.curve_type == CurveType.OUTPUT:
                gate_groups: dict[int, list[Any]] = {}
                gate_handles: dict[int, Any] = {}
                gate_labels: dict[int, str] = {}
                for segment_idx, segment in enumerate(split_output_segments(raw)):
                    gate_idx = segment_idx // 2
                    color = self._curve_color(curve_idx + gate_idx)
                    xs = [row["VD"] for row in segment.rows]
                    ys = [row["ID"] for row in segment.rows]
                    line = ax.plot(
                        xs,
                        ys,
                        linewidth=line_width,
                        color=color,
                        alpha=line_alpha,
                        linestyle="-" if segment.direction.value == "forward" else "--",
                        label="_nolegend_",
                    )[0]
                    gate_groups.setdefault(gate_idx, []).append(line)
                    gate_handles.setdefault(gate_idx, line)
                    gate_labels.setdefault(gate_idx, f"{short_name} {segment.label.rsplit(' ', 1)[0]}")
                ax.set_xlabel("VD (V)")
                for gate_idx, lines in gate_groups.items():
                    legend_entries.append((gate_handles[gate_idx], gate_labels[gate_idx], lines))
            else:
                curve_lines: list[Any] = []
                representative = None
                color = self._curve_color(curve_idx)
                for segment in split_transfer_segments(raw):
                    xs = [row["VG"] for row in segment.rows]
                    ys = [abs(row["ID"]) for row in segment.rows]
                    line = ax.plot(
                        xs,
                        ys,
                        linewidth=line_width,
                        color=color,
                        alpha=line_alpha,
                        linestyle="-" if segment.direction.value == "forward" else "--",
                        label="_nolegend_",
                    )[0]
                    curve_lines.append(line)
                    if representative is None:
                        representative = line
                result = curve_data["result"]
                if show_single_threshold and len(curves) == 1 and result.get("vth_v") is not None:
                    ax.axvline(result["vth_v"], linestyle=":", linewidth=1.4, color="#dc2626", label="_nolegend_")
                if show_single_metrics and len(curves) == 1:
                    self._draw_single_curve_metrics(ax, result)
                if representative is not None:
                    legend_entries.append((representative, short_name, curve_lines))
                ax.set_yscale("log")
                ax.set_xlabel("VG (V)")
        ax.set_ylabel("ID (A)")
        ax.grid(True, color="#e5e7eb", linewidth=0.8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        if interactive_legend:
            self._legend_entries = legend_entries
            self._make_legend_interactive(ax, self._legend_entries)
        elif legend_entries:
            handles = [entry[0] for entry in legend_entries]
            labels = [entry[1] for entry in legend_entries]
            ax.legend(handles, labels, fontsize=8, loc="best", framealpha=0.82)
        return legend_entries

    def plot_distribution(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            return
        curves = [self.store.get_curve(curve_id) for curve_id in curve_ids]
        self.figure.clear()
        axes = [self.figure.add_subplot(131), self.figure.add_subplot(132), self.figure.add_subplot(133)]
        self._draw_distribution_axes(axes, curves)
        self.canvas.draw_idle()

    def _draw_distribution_axes(self, axes: list[Any], curves: list[dict[str, Any]]) -> None:
        vths = [curve["result"].get("vth_v") for curve in curves if curve["result"].get("vth_v") is not None]
        mobilities = [
            curve["result"].get("mobility_cm2_per_vs")
            for curve in curves
            if curve["result"].get("mobility_cm2_per_vs") is not None
        ]
        ss_values = [
            curve["result"].get("ss_v_per_dec") * 1000
            for curve in curves
            if curve["result"].get("ss_v_per_dec") is not None
        ]
        left, middle, right = axes
        if vths:
            left.hist(vths, bins=min(10, max(3, len(vths))), color="#2563eb", edgecolor="#ffffff")
        left.set_title("Vth distribution")
        left.set_xlabel("Vth (V)")
        if mobilities:
            middle.hist(mobilities, bins=min(10, max(3, len(mobilities))), color="#0f766e", edgecolor="#ffffff")
        middle.set_title("Mobility distribution")
        middle.set_xlabel("mu (cm2/Vs)")
        if ss_values:
            right.hist(ss_values, bins=min(10, max(3, len(ss_values))), color="#7c3aed", edgecolor="#ffffff")
        right.set_title("SS distribution")
        right.set_xlabel("SS (mV/dec)")
        for ax in (left, middle, right):
            ax.grid(True, axis="y", color="#e5e7eb")
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)

    def save_figure(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save figure",
            str(self.data_dir / "plot.png"),
            "PNG Image (*.png);;PDF (*.pdf)",
        )
        if path:
            if not self._save_figure_with_resolution(self.figure, path, 2400, 1500):
                return
            self.statusBar().showMessage(f"Figure saved: {path}")

    def _save_figure_with_resolution(
        self,
        figure: Figure,
        path: str,
        default_width_px: int,
        default_height_px: int,
    ) -> bool:
        dialog = ExportResolutionDialog(self, default_width_px, default_height_px)
        if dialog.exec() != QDialog.Accepted:
            return False
        width_px, height_px, dpi = dialog.values()
        original_size = figure.get_size_inches()
        original_dpi = figure.dpi
        try:
            figure.set_size_inches(width_px / dpi, height_px / dpi, forward=False)
            figure.savefig(path, dpi=dpi)
        finally:
            figure.set_size_inches(original_size, forward=False)
            figure.set_dpi(original_dpi)
        return True

    def export_selected(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            QMessageBox.warning(self, "No selection", "Select one or more records in the table first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export selected records",
            str(self.data_dir / "selected_extracted_data.zip"),
            "ZIP Archive (*.zip);;CSV Files (*.csv)",
        )
        if not path:
            return
        curves = [self.store.get_curve(curve_id) for curve_id in curve_ids]
        if path.lower().endswith(".csv"):
            export_curve_rows(curves, path)
        else:
            export_processed_dataset(curves, self.store.list_batches(), path)
        self.statusBar().showMessage(f"Exported: {path}")
        QMessageBox.information(self, "Export complete", f"Exported to {path}")

    def export_all_processed(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export all processed data",
            str(self.data_dir / "all_processed_data.zip"),
            "ZIP Archive (*.zip)",
        )
        if not path:
            return
        curves = [self.store.get_curve(int(row["id"])) for row in self.store.list_curves()]
        export_processed_dataset(curves, self.store.list_batches(), path)
        self.statusBar().showMessage(f"All processed data exported: {path}")
        QMessageBox.information(self, "Export complete", f"All processed data exported to {path}")

    def add_batch(self) -> None:
        name, ok = QInputDialog.getText(self, "New batch", "Batch name")
        if ok and name.strip():
            self.store.create_batch(name.strip())
            self._load_batches()

    def rename_batch(self) -> None:
        batch_id = self._selected_batch_id()
        if batch_id is None:
            return
        name, ok = QInputDialog.getText(self, "Rename batch", "New name")
        if ok and name.strip():
            self.store.update_batch(batch_id, name.strip())
            self._load_batches()

    def delete_batch(self) -> None:
        batch_id = self._selected_batch_id()
        if batch_id is None:
            return
        self.store.delete_batch(batch_id)
        self._load_batches()
        self.refresh_curves()

    def assign_selected_batch(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            curve_ids = [int(row["id"]) for row in self.curve_rows]
            if not curve_ids:
                return
            answer = QMessageBox.question(
                self,
                "Assign batch",
                f"No table rows are selected. Assign {len(curve_ids)} visible record(s) to the target batch?",
            )
            if answer != QMessageBox.Yes:
                return
        self.store.set_curve_batch(curve_ids, self.assign_combo.currentData())
        self.refresh_curves()
        self.statusBar().showMessage(f"Assigned {len(curve_ids)} record(s) to batch")

    def assign_selected_batch_to(self, batch_id: int | None) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            return
        self.store.set_curve_batch(curve_ids, batch_id)
        self.refresh_curves()
        self._restore_selection(curve_ids)
        self.statusBar().showMessage(f"Assigned {len(curve_ids)} record(s) to batch")

    def delete_selected_curves(self) -> None:
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            QMessageBox.warning(self, "No selection", "Select one or more records in the table first.")
            return
        if QMessageBox.question(self, "Delete records", f"Delete {len(curve_ids)} selected record(s)?") == QMessageBox.Yes:
            self.store.delete_curves(curve_ids)
            self.refresh_curves()
            self.figure.clear()
            self._legend_artist_map.clear()
            self._legend_entries.clear()
            self.canvas.draw_idle()
            self.statusBar().showMessage(f"Deleted {len(curve_ids)} record(s)")

    def _show_table_context_menu(self, pos) -> None:
        item = self.table.itemAt(pos)
        if item is not None and not item.isSelected():
            self.table.clearSelection()
            self.table.selectRow(item.row())
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            return

        menu = QMenu(self)
        assign_menu = menu.addMenu("Assign batch")
        assign_actions = []
        no_batch_action = assign_menu.addAction("No batch")
        no_batch_action.setData(None)
        assign_actions.append(no_batch_action)
        assign_menu.addSeparator()
        for batch in self.store.list_batches():
            action = assign_menu.addAction(batch["name"])
            action.setData(int(batch["id"]))
            assign_actions.append(action)
        delete_action = menu.addAction("Delete selected data")
        delete_action.setObjectName("DangerButton")

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == delete_action:
            self.delete_selected_curves()
        elif chosen in assign_actions:
            self.assign_selected_batch_to(chosen.data())

    def _table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table or item.column() not in {2, 8}:
            return
        id_item = self.table.item(item.row(), 0)
        if id_item is None:
            return
        curve_id = int(id_item.data(Qt.UserRole))
        current_selection = self._selected_curve_ids()
        if item.column() == 2:
            batch_id = self._batch_id_from_text(item.text())
            self.store.set_curve_batch([curve_id], batch_id)
            self._load_batches()
            self.refresh_curves()
            self._restore_selection(current_selection or [curve_id])
            self.statusBar().showMessage("Batch updated")
        else:
            self.store.update_curve_message(curve_id, item.text())
            self.statusBar().showMessage("Message updated")

    def _batch_id_from_text(self, text: str) -> int | None:
        name = text.strip()
        if not name or name.lower() in {"none", "no batch", "null"}:
            return None
        for batch in self.store.list_batches():
            if batch["name"].casefold() == name.casefold():
                return int(batch["id"])
        return self.store.create_batch(name)

    def _load_batches(self) -> None:
        current = self._selected_batch_id() if hasattr(self, "batch_list") else None
        self.batch_list.clear()
        self.assign_combo.clear()
        self.batch_ids = [None]
        self.batch_list.addItem("All data")
        self.assign_combo.addItem("No batch", None)
        for row in self.store.list_batches():
            self.batch_ids.append(int(row["id"]))
            self.batch_list.addItem(row["name"])
            self.assign_combo.addItem(row["name"], int(row["id"]))
        if current in self.batch_ids:
            self.batch_list.setCurrentRow(self.batch_ids.index(current))
        else:
            self.batch_list.setCurrentRow(0)

    def _selected_batch_id(self) -> int | None:
        if not hasattr(self, "batch_list"):
            return None
        row = self.batch_list.currentRow()
        if row < 0 or row >= len(self.batch_ids):
            return None
        return self.batch_ids[row]

    def _selected_curve_ids(self) -> list[int]:
        ids: list[int] = []
        for item in self.table.selectedItems():
            if item.column() == 0:
                ids.append(int(item.data(Qt.UserRole)))
        return sorted(set(ids))

    def _restore_selection(self, curve_ids: list[int]) -> None:
        wanted = set(curve_ids)
        self.table.blockSignals(True)
        self.table.clearSelection()
        for row_idx in range(self.table.rowCount()):
            item = self.table.item(row_idx, 0)
            if item is not None and int(item.data(Qt.UserRole)) in wanted:
                self.table.selectRow(row_idx)
        self.table.blockSignals(False)

    def _make_legend_interactive(self, ax, entries: list[tuple[Any, str, list[Any]]] | None = None) -> None:
        if entries is None:
            handles, labels = ax.get_legend_handles_labels()
            entries = [(handle, label, [handle]) for handle, label in zip(handles, labels)]
        if not entries:
            return
        legend = ax.legend(
            [entry[0] for entry in entries],
            [entry[1] for entry in entries],
            fontsize=8,
            loc="best",
            framealpha=0.82,
            labelspacing=0.35,
            handlelength=1.6,
            borderpad=0.4,
        )
        legend.set_draggable(True)
        for legend_item, (_, _, originals) in zip(legend.legend_handles, entries):
            legend_item.set_picker(True)
            legend_item.set_pickradius(6)
            self._legend_artist_map[legend_item] = originals
        for legend_text, (_, _, originals) in zip(legend.get_texts(), entries):
            legend_text.set_picker(True)
            self._legend_artist_map[legend_text] = originals
        self.statusBar().showMessage("Legend can be dragged; click entries to hide/show, right-click to remove curves")

    def _on_plot_pick(self, event) -> None:
        originals = self._legend_artist_map.get(event.artist)
        if not originals:
            return
        mouse_event = event.mouseevent
        button = getattr(mouse_event, "button", None)
        is_right_click = button == 3 or str(button).lower().endswith("right")
        if is_right_click:
            menu = QMenu(self)
            hide_action = menu.addAction("Hide this curve")
            delete_action = menu.addAction("Delete this curve from plot")
            hide_legend_action = menu.addAction("Hide legend")
            chosen = menu.exec(QCursor.pos())
            if chosen == hide_action:
                for original in originals:
                    original.set_visible(False)
                event.artist.set_alpha(0.25)
            elif chosen == delete_action:
                self._remove_legend_artists(originals)
            elif chosen == hide_legend_action:
                self._hide_legend()
            else:
                return
        else:
            visible = not originals[0].get_visible()
            for original in originals:
                original.set_visible(visible)
            event.artist.set_alpha(1.0 if visible else 0.25)
        self.canvas.draw_idle()

    def _remove_legend_artists(self, originals: list[Any]) -> None:
        ax = originals[0].axes
        for original in list(originals):
            original.remove()
        legend = ax.get_legend()
        if legend is not None:
            legend.remove()
        self._legend_artist_map.clear()
        removed = set(originals)
        self._legend_entries = [
            (handle, label, artists)
            for handle, label, artists in self._legend_entries
            if not any(artist in removed for artist in artists)
        ]
        self._make_legend_interactive(ax, self._legend_entries)

    def _hide_legend(self) -> None:
        for ax in self.figure.axes:
            legend = ax.get_legend()
            if legend is not None:
                legend.remove()
        self._legend_artist_map.clear()

    def _on_plot_key_press(self, event) -> None:
        if event.key not in {"delete", "backspace"}:
            return
        for ax in self.figure.axes:
            legend = ax.get_legend()
            if legend is not None:
                legend.remove()
        self._legend_artist_map.clear()
        self.canvas.draw_idle()

    def _schedule_parameter_update(self) -> None:
        self._auto_recalculate_timer.start(450)

    def _auto_recalculate_selected(self) -> None:
        params = self._device_params(show_errors=False)
        if params is None:
            return
        curve_ids = self._selected_curve_ids()
        if not curve_ids:
            self._save_current_defaults()
            self.plot_selected()
            return
        for curve_id in curve_ids:
            curve_data = self.store.get_curve(curve_id)
            raw = _raw_curve_from_db(curve_data)
            if raw.curve_type in {CurveType.TRANSFER_LINEAR, CurveType.TRANSFER_SATURATION}:
                result = analyze_transfer(raw, params)
            else:
                result = AnalysisResult(status="ok", message="Output curve imported")
            self.store.update_curve_analysis(curve_id, params, result)
        self._save_current_defaults()
        self.refresh_curves()
        self._restore_selection(curve_ids)
        self.plot_selected()

    def _plot_style_changed(self) -> None:
        self.settings.setValue("plot/color_palette", self.color_palette_combo.currentText())
        self.settings.setValue("plot/custom_rgb", self.custom_rgb_input.text())
        self.settings.setValue("plot/line_width", self.line_width_combo.currentText())
        self.settings.setValue("plot/alpha", self.alpha_combo.currentText())
        self.plot_selected()

    def _plot_line_width(self) -> float:
        try:
            return float(self.line_width_combo.currentText())
        except ValueError:
            return 1.8

    def _plot_alpha(self) -> float:
        try:
            return max(0.05, min(1.0, float(self.alpha_combo.currentText().rstrip("%")) / 100.0))
        except ValueError:
            return 1.0

    def _curve_color(self, index: int) -> str:
        palettes = {
            "Office": ["#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#5B9BD5", "#70AD47"],
            "Office dark": ["#2F5597", "#C55A11", "#7F7F7F", "#BF9000", "#1F4E79", "#548235"],
            "Office vivid": ["#0070C0", "#FF0000", "#00B050", "#7030A0", "#00B0F0", "#FFC000"],
            "Standard": ["#000000", "#FFFFFF", "#FF0000", "#00B050", "#0070C0", "#FFC000", "#7030A0", "#A5A5A5"],
            "High contrast": ["#000000", "#e69f00", "#56b4e9", "#009e73", "#f0e442", "#0072b2", "#d55e00", "#cc79a7"],
            "Warm": ["#b91c1c", "#c2410c", "#a16207", "#be123c", "#92400e", "#7f1d1d"],
            "Gray": ["#111827", "#374151", "#6b7280", "#9ca3af", "#525252", "#737373"],
        }
        if self.color_palette_combo.currentText() == "Custom RGB":
            colors = _parse_color_list(self.custom_rgb_input.text())
        else:
            colors = palettes.get(self.color_palette_combo.currentText(), palettes["Office"])
        return colors[index % len(colors)]

    def _draw_single_curve_metrics(self, ax, result: dict[str, Any]) -> None:
        lines = []
        if result.get("mobility_cm2_per_vs") is not None:
            lines.append(f"mu = {format_float(result.get('mobility_cm2_per_vs'))} cm^2/Vs")
        if result.get("vth_v") is not None:
            lines.append(f"Vth = {format_float(result.get('vth_v'))} V")
        if result.get("ss_v_per_dec") is not None:
            lines.append(f"SS = {_format_ss_mv(result.get('ss_v_per_dec'))} mV/dec")
        if not lines:
            return
        ax.text(
            0.02,
            0.98,
            "    ".join(lines),
            transform=ax.transAxes,
            va="top",
            ha="left",
            fontsize=9,
            color="#111827",
            bbox={"facecolor": "#ffffff", "edgecolor": "#d1d5db", "alpha": 0.86, "boxstyle": "round,pad=0.35"},
        )

    def _save_current_defaults(self) -> None:
        self.settings.setValue("defaults/width", self.width_input.text())
        self.settings.setValue("defaults/length", self.length_input.text())
        self.settings.setValue("defaults/ci", self.ci_input.text())
        self.settings.setValue("defaults/iref", self.iref_input.text())
        self.settings.setValue("defaults/width_unit", self.width_unit.currentText())
        self.settings.setValue("defaults/length_unit", self.length_unit.currentText())
        self.settings.setValue("defaults/ci_unit", self.ci_unit.currentText())

    def _backfill_missing_analysis(self, rows: list[Any]) -> bool:
        updated = False
        for row in rows:
            if row["curve_type"] not in {CurveType.TRANSFER_LINEAR.value, CurveType.TRANSFER_SATURATION.value}:
                continue
            if row["ss_v_per_dec"] is not None:
                continue
            curve_data = self.store.get_curve(int(row["id"]))
            params = _device_params_from_saved(curve_data["params"])
            if params is None:
                continue
            result = analyze_transfer(_raw_curve_from_db(curve_data), params)
            self.store.update_curve_analysis(int(row["id"]), params, result)
            updated = True
        return updated

    def _device_params(self, show_errors: bool = True) -> DeviceParameters | None:
        try:
            return DeviceParameters(
                width_m=length_to_m(float(self.width_input.text()), self.width_unit.currentText()),
                length_m=length_to_m(float(self.length_input.text()), self.length_unit.currentText()),
                ci_f_per_m2=ci_to_f_per_m2(float(self.ci_input.text()), self.ci_unit.currentText()),
                iref_factor_a=float(self.iref_input.text()),
            )
        except ValueError as exc:
            if show_errors:
                QMessageBox.warning(self, "Invalid parameters", str(exc))
            return None

    def _update_metrics(self) -> None:
        total = len(self.curve_rows)
        transfer = sum(
            1
            for row in self.curve_rows
            if row["curve_type"] in {CurveType.TRANSFER_LINEAR.value, CurveType.TRANSFER_SATURATION.value}
        )
        output = sum(1 for row in self.curve_rows if row["curve_type"] == CurveType.OUTPUT.value)
        warnings = sum(1 for row in self.curve_rows if row["status"] != "ok")
        self.metric_total.setText(f"Records\n{total}")
        self.metric_transfer.setText(f"Transfer curves\n{transfer}")
        self.metric_output.setText(f"Output curves\n{output}")
        self.metric_warnings.setText(f"Warnings\n{warnings}")


def _raw_curve_from_db(data: dict[str, Any]) -> RawCurve:
    return RawCurve(
        file_path=Path(data["file_path"]),
        setup_title=data["setup_title"],
        curve_type=CurveType(data["curve_type"]),
        columns=data["columns"],
        rows=data["rows"],
        metadata=data["metadata"],
        imported_at=data["imported_at"],
    )


def _curve_type_label(value: str) -> str:
    labels = {
        CurveType.TRANSFER_LINEAR.value: "Linear",
        CurveType.TRANSFER_SATURATION.value: "Saturated",
        CurveType.OUTPUT.value: "Output",
    }
    return labels.get(value, value)


def _normalize_curve_type(value: Any) -> CurveType | None:
    if value is None:
        return None
    if isinstance(value, CurveType):
        return value
    try:
        return CurveType(str(value))
    except ValueError:
        return None


def _short_curve_label(file_name: str) -> str:
    stem = Path(file_name).stem
    if "[" in stem:
        stem = stem.split("[", 1)[0].strip()
    return stem[:36] + "..." if len(stem) > 39 else stem


def _format_ss_mv(value: float | None) -> str:
    if value is None:
        return ""
    return format_float(value * 1000)


def _parse_color_list(text: str) -> list[str]:
    colors: list[str] = []
    for raw in text.replace("\n", ";").split(";"):
        token = raw.strip()
        if not token:
            continue
        if token.startswith("#") and len(token) == 7:
            colors.append(token)
            continue
        parts = [part.strip() for part in token.split(",")]
        if len(parts) != 3:
            continue
        try:
            rgb = [max(0, min(255, int(float(part)))) for part in parts]
        except ValueError:
            continue
        colors.append("#" + "".join(f"{value:02X}" for value in rgb))
    return colors or ["#4472C4", "#ED7D31", "#A5A5A5"]


def _device_params_from_saved(data: dict[str, Any]) -> DeviceParameters | None:
    try:
        return DeviceParameters(
            width_m=float(data["width_m"]),
            length_m=float(data["length_m"]),
            ci_f_per_m2=float(data["ci_f_per_m2"]),
            iref_factor_a=float(data.get("iref_factor_a", 1e-10)),
        )
    except (KeyError, TypeError, ValueError):
        return None


def run() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
