# This file is part of a software collection for data acquisition (matr1x).
# Copyright (C) 2006-2026 matr1x developers
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""Display data and allow simple data manipulation."""

import logging
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import TypedDict, no_type_check

import numpy as np
import polars as pl
import pyqtgraph
import pyqtgraph.exporters
from PySide6.QtCore import QEvent, QKeyCombination, QObject, Qt, QThread, Signal
from PySide6.QtGui import QAction, QCloseEvent, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QGridLayout,
    QLabel,
    QLayout,
    QMenuBar,
    QWidget,
)

import matr1x
import matr1x.core.config as core_config
from matr1x.apps.post_install import (
    check_desktop_integration,
    post_installation,
    remove_desktop_integration,
)
from matr1x.core.error_handling import expect_not_none, install_error_handler
from matr1x.core.eval import HeaderDict, _is_hdf5, create_empty_header, loadmatrix
from matr1x.core.util import SUBPROCESS_CREATION_FLAGS
from matr1x.gui.app import AboutBox, MApplication
from matr1x.gui.error_dialog import install_qt_error_dialog
from matr1x.gui.helpers import (
    create_matr1x_quit_action,
    create_matrix_settings_action,
    get_matrix_icon,
    open_matrix_toml,
)
from matr1x.gui.logging import LoggingWindow
from matr1x.gui.meta_viewer import MetaViewerWidget
from matr1x.gui.mixins import FileDropMixin, LogWindowMixin
from matr1x.gui.plot import SimplePlotWidget, set_axis_font, set_plot_font
from matr1x.gui.shared import (
    MMainWindow,
    MToolBar,
    Notifier,
    NotifierMessage,
    SaferQSettings,
    check_config,
)

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    try:
        from ctypes import windll

        myappid = "python.matr1x.matrix-preview.version"
        windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except ImportError:
        pass


class FetchResult(IntEnum):
    """Result codes returned by `SweepPreview.fetch_data`."""

    OK = 0
    COLUMNS_CHANGED = -1
    SHAPES_CHANGED = -2
    LOAD_FAILED = -3


# A sentinel value for when there is no data
NO_DATA = None

MIN_PLOT_FONT_SIZE = 6.0
MAX_PLOT_FONT_SIZE = 32.0

# Error messages for the dimension errors returned by the reload_data functions
PLOT_ERROR_MESSAGES = {
    -1: "data axis cannot be reshaped, lengths not multiples",
    -2: "data has too high dimension for 1d slicing",
    -3: "no data selected",
    -4: "data shapes complicated, do not know what to do",
    -5: "data has too low or too high dimension for 2d plot",
    -6: "data has too high dimension for 2d slicing",
    -7: "data in x does not have correct dimension",
    -8: "data in y does not have correct dimension",
    -9: "data array with zero length dimension is present",
}


class PlotData(TypedDict):
    """Data structure for plotting with type information."""

    label: str
    desig: int
    unit: str
    data: np.ndarray | None  # data can be an ndarray or None
    shape: tuple[int, ...]  # Specifies a tuple of integers
    dim: int


class UpdateThread(QThread):
    """Handle the thread."""

    update_now = Signal()

    def __init__(self, interval: int) -> None:
        """Init thread and set sleep interval."""
        QThread.__init__(self)
        self.stopFlag = False
        self.interval = interval

    def run(self) -> None:
        """Run thread and sleep in intervals."""
        while not self.stopFlag:
            time.sleep(self.interval)
            self.update_now.emit()

    def terminate(self) -> None:
        """Terminate the thread."""
        self.stopFlag = True
        self.wait()


@dataclass(frozen=True)
class WidgetGroup:
    """Widgets to be used in the GUI."""

    about_box: AboutBox
    notifier: Notifier
    central_widget: QWidget
    file_selector: QComboBox
    axes_list: list[QLabel]
    column_selector: list[QComboBox]
    plot2d: QCheckBox
    plot2d_comp: QCheckBox
    transpose: QCheckBox
    placeholder: QLabel
    status: QLabel


@dataclass
class ActionGroup:
    """Actions to be utilized in the GUI."""

    new: QAction
    load: QAction
    previous: QAction
    next: QAction
    export_png: QAction
    export_data: QAction
    auto_update: QAction
    update: QAction
    quit: QAction
    matrix_settings: QAction
    meta: QAction
    increase_plot_font: QAction
    decrease_plot_font: QAction
    reset_plot_font: QAction
    show_grid: QAction
    show_log: QAction
    post_install: QAction
    remove_desktop_integration: QAction


class UIBuilder:
    """Create the GUI elements."""

    def __init__(self) -> None:
        self.actions: ActionGroup = self._create_actions()
        self.widgets: WidgetGroup = self._create_widgets()
        self.toolbar: MToolBar = self._create_toolbar()
        self.grid: QGridLayout = self._create_gui()
        self.menubar: QMenuBar = self._create_menu()

    def _create_widgets(self) -> WidgetGroup:
        """Create all required widgets."""
        axes_list = [QLabel("y"), QLabel("x"), QLabel("y")]
        axes_list[2].setVisible(False)
        column_selector = [QComboBox(), QComboBox(), QComboBox()]
        for i in range(3):
            column_selector[i].setEnabled(False)
        column_selector[2].setVisible(False)
        plot2d = QCheckBox("2d plotting")
        plot2d_comp = QCheckBox("2d complex")
        plot2d_comp.setVisible(False)
        transpose = QCheckBox("transpose")
        transpose.setVisible(False)
        placeholder = QLabel("")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setMinimumHeight(350)
        status = QLabel("")
        status.setStyleSheet("QLabel { color : red; }")
        file_selector = QComboBox()
        file_selector.setEnabled(False)
        file_selector.setMinimumContentsLength(50)
        return WidgetGroup(
            about_box=AboutBox(
                "Matrix Preview",
                get_matrix_icon("matr1x-matrix-preview.png"),
                matr1x,
                core_config.datetimefmt,
            ),
            notifier=Notifier(logger),
            central_widget=QWidget(),
            file_selector=file_selector,
            axes_list=axes_list,
            column_selector=column_selector,
            plot2d=plot2d,
            plot2d_comp=plot2d_comp,
            transpose=transpose,
            placeholder=placeholder,
            status=status,
        )

    def _create_gui(self) -> QGridLayout:
        """Create and set up the central layout."""
        grid = QGridLayout()
        grid.addWidget(self.widgets.plot2d, 2, 3, 1, 1)
        for i in range(3):
            grid.addWidget(self.widgets.axes_list[i], i + 1, 0)
            grid.addWidget(self.widgets.column_selector[i], i + 1, 1)
        grid.addWidget(self.widgets.plot2d_comp, 2, 4, 1, 1)
        grid.addWidget(self.widgets.transpose, 2, 2, 1, 1)
        grid.addWidget(self.widgets.placeholder, 4, 0, 1, -1)
        grid.addWidget(self.widgets.status, 5, 0, 1, -1)
        grid.addWidget(self.widgets.notifier, 0, 0, 1, -1)
        # set rescaling behavior
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(4, 1)
        grid.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

        self.widgets.central_widget.setLayout(grid)
        return grid

    def _create_actions(self) -> ActionGroup:
        """Create all required actions."""
        new = QAction(get_matrix_icon("SP_FileIcon"), "New window")
        new.setShortcut(QKeySequence.StandardKey.New)
        load = QAction(get_matrix_icon("SP_DialogOpenButton"), "Open")
        load.setShortcut(QKeySequence.StandardKey.Open)
        previous = QAction(get_matrix_icon("SP_ArrowLeft"), "Previous")
        cmd_left_shortcut = QKeySequence(
            QKeyCombination(Qt.KeyboardModifier.ControlModifier, Qt.Key.Key_Left)
        )
        previous.setShortcut(cmd_left_shortcut)
        previous.setEnabled(False)
        next_file = QAction(get_matrix_icon("SP_ArrowRight"), "Next")
        cmd_right_shortcut = QKeySequence(
            QKeyCombination(Qt.KeyboardModifier.ControlModifier, Qt.Key.Key_Right)
        )
        next_file.setShortcut(cmd_right_shortcut)
        next_file.setEnabled(False)
        export_png = QAction(get_matrix_icon("SP_DialogSaveButton"), "Save png")
        export_png.setEnabled(False)
        export_png.setShortcut(QKeySequence.StandardKey.Save)
        export_data = QAction(get_matrix_icon("SP_FileDialogDetailedView"), "Save txt")
        export_data.setEnabled(False)
        auto_update = QAction(get_matrix_icon("SP_BrowserReload"), "Auto Update")
        auto_update.setEnabled(False)
        auto_update.setCheckable(True)
        update = QAction(get_matrix_icon("CHAR_U", QColor("RoyalBlue")), "Update")
        update.setEnabled(False)
        meta = QAction(get_matrix_icon("SP_FileDialogListView"), "Metadata")
        meta.setShortcut(QKeySequence("Ctrl+2"))
        meta.setEnabled(False)
        meta.setCheckable(True)
        increase_plot_font = QAction("Increase Plot Font Size")
        increase_plot_font.setShortcuts(QKeySequence.StandardKey.ZoomIn)
        decrease_plot_font = QAction("Decrease Plot Font Size")
        decrease_plot_font.setShortcuts(QKeySequence.StandardKey.ZoomOut)
        reset_plot_font = QAction("Reset Plot Font Size")
        reset_plot_font.setShortcut(QKeySequence("Ctrl+0"))
        show_grid = QAction("Show Plot Grid")
        show_grid.setCheckable(True)
        return ActionGroup(
            new=new,
            load=load,
            previous=previous,
            next=next_file,
            export_png=export_png,
            export_data=export_data,
            auto_update=auto_update,
            update=update,
            quit=create_matr1x_quit_action(),
            matrix_settings=create_matrix_settings_action(),
            meta=meta,
            increase_plot_font=increase_plot_font,
            decrease_plot_font=decrease_plot_font,
            reset_plot_font=reset_plot_font,
            show_grid=show_grid,
            show_log=LogWindowMixin.create_show_log_action(),
            post_install=LogWindowMixin.create_post_install_action(),
            remove_desktop_integration=LogWindowMixin.create_remove_desktop_integration_action(),
        )

    def _create_toolbar(self) -> MToolBar:
        """Create the main toolbar."""
        toolbar = MToolBar("Toolbar")
        toolbar.addAction(self.actions.load)
        toolbar.addAction(self.actions.export_png)
        toolbar.addAction(self.actions.export_data)
        toolbar.addSeparator()
        toolbar.addAction(self.actions.update)
        toolbar.addAction(self.actions.auto_update)
        toolbar.addWidget(toolbar.empty)
        toolbar.addWidget(toolbar.spacer)
        toolbar.addSeparator()
        toolbar.addAction(self.actions.previous)
        toolbar.addWidget(self.widgets.file_selector)
        toolbar.addAction(self.actions.next)
        toolbar.addSeparator()
        toolbar.addAction(self.actions.meta)
        return toolbar

    def _create_menu(self) -> QMenuBar:
        """Create the main menu."""
        menu = QMenuBar()
        file_menu = menu.addMenu("&File")
        file_menu.addAction(self.actions.new)
        file_menu.addSeparator()
        file_menu.addAction(self.actions.load)
        file_menu.addAction(self.actions.quit)
        file_menu.addAction(self.actions.export_png)
        file_menu.addAction(self.actions.export_data)
        file_menu.addSeparator()
        file_menu.addAction(self.actions.update)
        file_menu.addAction(self.actions.auto_update)
        if sys.platform != "darwin":
            file_menu.addSeparator()
            file_menu.addAction(self.actions.quit)
        control_menu = menu.addMenu("&Control")
        control_menu.addAction(self.actions.previous)
        control_menu.addAction(self.actions.next)
        view_menu = menu.addMenu("&View")
        view_menu.addAction(self.toolbar.action)
        view_menu.addAction(self.actions.meta)
        view_menu.addSeparator()
        view_menu.addAction(self.actions.increase_plot_font)
        view_menu.addAction(self.actions.decrease_plot_font)
        view_menu.addAction(self.actions.reset_plot_font)
        view_menu.addAction(self.actions.show_grid)
        view_menu.addSeparator()
        view_menu.addAction(self.actions.matrix_settings)
        help_menu = menu.addMenu("&Help")
        LogWindowMixin.add_common_help_actions(help_menu, self.actions)
        help_menu.addAction(self.widgets.about_box.action)
        return menu


class SweepPreview(FileDropMixin, LogWindowMixin, MMainWindow):
    """
    Data viewer for matrix files.

    Parameters
    ----------
    filename: Path
      name of matrix file (.ma6, .ma7, .ma8)
    parent: widget or None
      parent widget
    """

    openfile_dialog = Signal()
    allowed_extensions = (".ma6", ".ma7", ".ma8")

    def __init__(self, parent: QWidget | None = None, filename: Path | None = None):
        super().__init__(parent)
        self.log_window = LoggingWindow(parent=self)
        self.log_window.hide()
        logger.info("matrix-preview starting")
        # File-related properties
        self.filename: Path | None = filename
        self.file_dir: Path = Path()
        self.file_index: int = 0
        self.data_files: list[str] = []

        # State properties
        self.closing_allowed = True
        self.multidim = False
        self.error = False
        self.lu_time = 0.0

        self.update_thread: UpdateThread | None = None

        # UI components that are not part of the UIBuilder
        self.spw: SimplePlotWidget  # Plot widget, needs window callbacks at creation
        self.iv: pyqtgraph.ImageView | None = None  # Image view widget
        self._default_plot_font = QFont()
        self._plot_font = QFont(self._default_plot_font)
        self.column_items: list[str] = []  # Column descriptions for current file

        # Data properties
        self.names: list[str] = []
        self.units: list[str] = []
        self.shapes: list[tuple[int, ...]] = []
        self.header: HeaderDict = create_empty_header()
        self.data: pl.DataFrame | np.ndarray | dict[str, np.ndarray] = np.array([])

        self.setWindowTitle("Matrix Preview")
        self.setWindowIcon(get_matrix_icon("matr1x-matrix-preview.png"))
        pyqtgraph.setConfigOption("background", "w")
        pyqtgraph.setConfigOption("foreground", "k")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # although this seems counter intuitive. setting the minimum width
        # limits the maximum window size in case long filenames are used.
        self.setMinimumWidth(800)
        self.setMaximumWidth(
            max(screen.geometry().width() for screen in MApplication.instance().screens())
        )
        self.ui = UIBuilder()
        self.ui.widgets.placeholder.setText(
            f"No file loaded.\n\nOpen a matrix file ({', '.join(self.allowed_extensions)}) "
            "or drag & drop it onto this window."
        )
        # the plot widget is created here instead of in the UIBuilder, since it
        # requires callbacks to this window; it is replaced by a placeholder
        # until a file is loaded
        self.spw = SimplePlotWidget(self.raise_error, self.index_callback)
        # minimum height of plot widget, could be removed but then
        # window always needs to be resized
        self.spw.setMinimumHeight(350)
        self.spw.setVisible(False)
        self.ui.grid.addWidget(self.spw, 4, 0, 1, -1)
        self.setMenuBar(self.ui.menubar)
        self.addToolBar(self.ui.toolbar)
        self.setCentralWidget(self.ui.widgets.central_widget)
        self.show()
        check_config(core_config.config, self.ui.widgets.notifier)
        # allow to store the settings
        self.settings = SaferQSettings("matr1x", "preview")
        self.meta_viewer = MetaViewerWidget(self.header)
        self.setup_meta_viewer()
        self._create_connections()
        # signal from delayed file open
        self.openfile_dialog.connect(self.load_button_pressed)
        # Only connect for root windows (parent=None) to avoid duplicate connections
        application = MApplication.instance()
        if parent is None:
            application.connect_file_handler(lambda filename: self.open_file(Path(filename)))
        # initialize filename if available
        if filename:
            self.open_file(filename)
        self.setAcceptDrops(True)
        self.setValidExtensions(list(self.allowed_extensions))
        self.file_dropped.connect(lambda file: self.open_file(Path(file)))
        check_desktop_integration()

    def eventFilter(self, a0: QObject, a1: QEvent | None) -> bool:
        """Update the file view if required."""
        if (
            a0 == self.ui.widgets.file_selector
            and a1 is not None
            and a1.type() == QEvent.Type.MouseButtonPress
        ):
            self.update_file_combo()
        return False

    def load_button_pressed(self) -> None:
        """Open file dialog to chose the input file."""
        self.closing_allowed = False
        filename = QFileDialog.getOpenFileName(
            self, "Select ma file", "", "matrix data files (*.ma8 *.ma7 *.ma6)"
        )[0]
        self.closing_allowed = True
        if filename:
            self.open_file(Path(filename))

    def open_file(self, filename: Path) -> None:
        """Read the data from the file."""
        logger.info("opening %s", filename)
        self.filename = filename
        # get all files
        self.file_dir = self.filename.absolute().parent
        self.setWindowTitle(f"Matrix Preview: {self.file_dir}")
        self.file_list_refresh()
        self.file_index = self.data_files.index(self.filename.name)
        if self.update_thread is not None:
            self.update_thread.terminate()
            self.update_thread = None
        self.fetch_data()
        self.multidim = False
        self.error = False
        self.populate_file_data()

    def file_list_refresh(self) -> None:
        """Refresh all files with the correct extension in the selected directory."""
        names = [
            file.name for file in self.file_dir.iterdir() if file.suffix in self.allowed_extensions
        ]
        self.data_files = sorted(names, key=lambda t: (self.file_dir / t).stat().st_mtime)

    def update_file_combo(self) -> None:
        """Update the combo box that displays the file names."""
        self.file_list_refresh()
        ctext = self.ui.widgets.file_selector.currentText()
        self.ui.widgets.file_selector.setToolTip(str(self.file_dir))
        self.ui.widgets.file_selector.blockSignals(True)
        self.ui.widgets.file_selector.clear()
        self.ui.widgets.file_selector.addItems(self.data_files)
        if ctext in self.data_files:
            self.ui.widgets.file_selector.setCurrentIndex(self.data_files.index(ctext))
        self.ui.widgets.file_selector.blockSignals(False)
        # keep the file index in sync with the displayed selection
        self.file_index = self.ui.widgets.file_selector.currentIndex()

    def closeEvent(self, a0: QCloseEvent) -> None:
        """Store toolbar position on close."""
        if not self.closing_allowed:
            a0.ignore()
            return
        if self.update_thread is not None:
            self.update_thread.terminate()
        self.save_window_state()
        self.cleanup_log_window()
        a0.accept()

    def save_window_state(self) -> None:
        """Save application configuration until next startup."""
        self.save_layout_state(self.settings)
        self.save_log_window_state(self.settings)
        self.settings.beginGroup("plot")
        if self._plot_font.pointSizeF() == self._default_plot_font.pointSizeF():
            self.settings.remove("font_size")
        else:
            self.settings.setValue("font_size", self._plot_font.pointSizeF())
        self.settings.setValue("show_grid", self.ui.actions.show_grid.isChecked())
        self.settings.endGroup()

    def restore_window_state(self) -> None:
        """Restore application configuration from the previous use."""
        self.restore_layout_state(self.settings)
        self.restore_log_window_state(self.settings)
        self.settings.beginGroup("plot")
        font_size = (
            self.settings.safer_value("font_size", -1.0, type=float)
            if self.settings.contains("font_size")
            else -1.0
        )
        show_grid = self.settings.safer_value("show_grid", False, type=bool)
        self.settings.endGroup()
        if font_size > 0:
            self._set_plot_font_size(font_size)
        elif self._plot_font != self._default_plot_font:
            self._plot_font = QFont(self._default_plot_font)
            self._apply_plot_font()
        self.ui.actions.show_grid.setChecked(show_grid)

    def create_new_preview(self) -> None:
        """Create a new preview window."""
        preview = [
            sys.executable,
            "-c",
            "from matr1x.apps import preview; preview.main()",
        ]
        subprocess.Popen(preview, creationflags=SUBPROCESS_CREATION_FLAGS)

    def _create_connections(self) -> None:
        """Connect actions with application logic."""
        self.ui.actions.new.triggered.connect(self.create_new_preview)
        self.ui.actions.load.triggered.connect(self.load_button_pressed)
        self.ui.actions.previous.triggered.connect(self.previous_file)
        self.ui.actions.next.triggered.connect(self.next_file)
        self.ui.actions.export_png.triggered.connect(self.save_plot)
        self.ui.actions.export_data.triggered.connect(self.save_data)
        self.ui.actions.auto_update.toggled.connect(self.updatethread)
        self.ui.actions.update.triggered.connect(lambda: self.conditional_fetch_data(True))
        self.ui.actions.quit.triggered.connect(self.close)
        self.ui.actions.matrix_settings.triggered.connect(open_matrix_toml)
        self.ui.actions.meta.toggled.connect(self.meta_viewer.setVisible)
        self.ui.actions.increase_plot_font.triggered.connect(lambda: self._resize_plot_font(1))
        self.ui.actions.decrease_plot_font.triggered.connect(lambda: self._resize_plot_font(-1))
        self.ui.actions.reset_plot_font.triggered.connect(lambda: self._resize_plot_font(0))
        self.ui.actions.show_grid.toggled.connect(self._set_plot_grid)
        self.ui.actions.post_install.triggered.connect(post_installation)
        self.ui.actions.remove_desktop_integration.triggered.connect(remove_desktop_integration)
        self.ui.actions.show_log.triggered.connect(self.toggle_log_window)
        self.log_window.visibility_changed.connect(
            lambda visible: self._on_log_window_visibility_changed(visible, self.ui.actions)
        )
        self._on_log_window_visibility_changed(self.log_window.isVisible(), self.ui.actions)
        for i in range(3):
            self.ui.widgets.column_selector[i].currentIndexChanged.connect(self.index_changed)
        self.ui.widgets.plot2d.toggled.connect(self.plotting_toggled)
        self.ui.widgets.plot2d_comp.toggled.connect(self.plotting_complex)
        self.ui.widgets.transpose.toggled.connect(self.transpose_toggled)
        self.ui.widgets.file_selector.currentIndexChanged.connect(self.file_index_changed)
        self.ui.widgets.file_selector.installEventFilter(self)

    def _resize_plot_font(self, step: int) -> None:
        """Step the plot font size or restore the default size."""
        if step:
            self._set_plot_font_size(self._plot_font.pointSizeF() + step)
        else:
            self._plot_font = QFont(self._default_plot_font)
            self._apply_plot_font()

    def _set_plot_font_size(self, size: float) -> None:
        """Clamp and apply the plot font size in points."""
        self._plot_font.setPointSizeF(max(MIN_PLOT_FONT_SIZE, min(MAX_PLOT_FONT_SIZE, size)))
        self._apply_plot_font()

    def _apply_plot_font(self) -> None:
        """Apply the current plot font to the stacked plots and image view."""
        self.spw.set_plot_font(self._plot_font)
        if self.iv is not None:
            self._style_image_view_font(self.iv)

    def _style_image_view_font(self, view: pyqtgraph.ImageView) -> None:
        """Apply the plot font to the image axes and its auxiliary plots."""
        set_plot_font(view.getView(), self._plot_font)
        set_plot_font(view.getRoiPlot().getPlotItem(), self._plot_font)
        set_axis_font(view.getHistogramWidget().axis, self._plot_font)

    def _set_plot_grid(self, visible: bool) -> None:
        """Toggle the grid on the stacked plots and the image view."""
        self.spw.set_grid_visible(visible)
        if self.iv is not None:
            self._set_image_grid(self.iv, visible)

    @staticmethod
    def _set_image_grid(view: pyqtgraph.ImageView, visible: bool) -> None:
        """Show the image grid with its axes and toggle the ROI grid."""
        plot = view.getView()
        plot.showAxis("bottom", visible)
        plot.showAxis("left", visible)
        plot.showGrid(x=visible, y=visible)
        view.getRoiPlot().showGrid(x=visible, y=visible)

    def setup_meta_viewer(self) -> None:
        """Configure the metadata view dock widget."""
        self.meta_viewer.setObjectName("meta_viewer")
        self.meta_viewer.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
        )
        self.meta_viewer.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.meta_viewer.setVisible(False)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.meta_viewer)
        self.meta_viewer.visibilityChanged.connect(self.ui.actions.meta.setChecked)

    def populate_file_data(self) -> None:
        """Populate the file-dependent GUI elements after loading a file."""
        # replace the placeholder with the plot widget on first file load
        if self.ui.widgets.placeholder.isVisible():
            self.ui.widgets.placeholder.hide()
            self.spw.show()

        # stop a possibly running auto update from the previous file
        self.ui.actions.auto_update.blockSignals(True)
        self.ui.actions.auto_update.setChecked(False)
        self.ui.actions.auto_update.blockSignals(False)

        # file list
        self.ui.widgets.file_selector.blockSignals(True)
        self.ui.widgets.file_selector.clear()
        self.ui.widgets.file_selector.addItems(self.data_files)
        self.ui.widgets.file_selector.setCurrentIndex(self.file_index)
        self.ui.widgets.file_selector.blockSignals(False)

        # column selectors
        self.column_items = [
            f"{name} ({unit}), shape: {shape}"
            for name, unit, shape in zip(self.names, self.units, self.shapes)
        ]
        for i in range(3):
            self.ui.widgets.column_selector[i].blockSignals(True)
            self.ui.widgets.column_selector[i].clear()
            self.ui.widgets.column_selector[i].addItems(self.column_items)
            self.ui.widgets.column_selector[i].setCurrentIndex(-1)
            self.ui.widgets.column_selector[i].blockSignals(False)
        self.ui.widgets.column_selector[0].setEnabled(True)
        self.ui.widgets.column_selector[2].setEnabled(True)

        self.reset()

        # enable file-dependent actions
        self.ui.actions.export_png.setEnabled(True)
        self.ui.actions.export_data.setEnabled(True)
        self.ui.actions.update.setEnabled(True)
        self.ui.actions.auto_update.setEnabled(True)
        self.ui.actions.previous.setEnabled(True)
        self.ui.widgets.file_selector.setEnabled(True)
        self.ui.actions.next.setEnabled(True)
        self.ui.actions.meta.setEnabled(True)

    def get_filename_without_extension(self) -> str:
        """Return the actual filename without extension."""
        if self.filename is None:
            return ""
        if self.filename.suffix in self.allowed_extensions:
            return str(self.filename.with_suffix(""))
        return str(self.filename)

    def save_plot(self) -> None:
        """Ask for filename and save the displayed data in a png file."""
        filename = QFileDialog.getSaveFileName(
            self,
            "Select output png file",
            self.get_filename_without_extension() + ".png",
            "png files (*.png)",
        )[0]
        if not filename:
            return
        try:
            self.export_plot(Path(filename))
        except OSError as exc:
            self.ui.widgets.notifier.show_message(
                NotifierMessage(f"Could not export plot: {exc}", level=logging.ERROR)
            )

    def export_plot(self, filename: Path) -> Path:
        """
        Save the displayed data in a png file.

        Parameters
        ----------
        filename: Path
          output path, a `.png` suffix is enforced

        Returns
        -------
        Path
          the path the image was written to

        Raises
        ------
        OSError
          if the file cannot be written, e.g. because the parent path is
          not a directory or the location is not writable
        """
        if filename.suffix.lower() != ".png":
            filename = filename.with_suffix(".png")
        filename.parent.mkdir(parents=True, exist_ok=True)
        if self.iv is not None:
            pyqtgraph.exporters.ImageExporter(self.iv.view).export(str(filename))
        else:
            self.spw.save_plot(str(filename))
        return filename

    def save_data(self) -> None:
        """Ask for filename and save the displayed data in an text file."""
        columns = self.spw.get_columns()
        suggested_filename = f"{self.get_filename_without_extension()}_{columns[1]}_{columns[0]}"
        filename = QFileDialog.getSaveFileName(
            self,
            "Select output text file",
            suggested_filename,
            "text files (*.txt)",
        )[0]
        if not filename:
            return
        filename_path = Path(filename)
        if filename_path.suffix.lower() != ".txt":
            filename_path = filename_path.with_suffix(".txt")
        self.spw.save_data(str(filename_path))

    def previous_file(self) -> None:
        """Determine the previous file."""
        self.update_file_combo()
        if self.file_index > 0:
            self.ui.widgets.file_selector.setCurrentIndex(self.file_index - 1)

    def next_file(self) -> None:
        """Determine the next file."""
        self.update_file_combo()
        if self.file_index < len(self.data_files) - 1:
            self.ui.widgets.file_selector.setCurrentIndex(self.file_index + 1)

    def file_index_changed(self, index: int) -> None:
        """Update info when index changes."""
        self.file_index = index
        self.filename = self.file_dir / self.data_files[self.file_index]
        check = self.conditional_fetch_data(True, check=True)
        if check == FetchResult.LOAD_FAILED:
            # fetch_data already notified about the error
            return
        elif check != FetchResult.OK:
            self.update_column_selectors(check)
        else:
            self.spw.refresh_all_plots()
        self.meta_viewer.update_data(self.header)

    def update_column_selectors(self, check: FetchResult) -> None:
        """Update the column selectors after the file structure changed."""
        self.column_items = [
            f"{name} ({unit}), shape: {shape}"
            for name, unit, shape in zip(self.names, self.units, self.shapes)
        ]
        if check == FetchResult.SHAPES_CHANGED:
            # file has same columns but different shapes, only change
            # names to reflect the dimensions
            for i in range(3):
                for j, item in enumerate(self.column_items):
                    self.ui.widgets.column_selector[i].setItemText(j, item)
        elif check == FetchResult.COLUMNS_CHANGED:
            # file has different columns
            # reload interface
            for i in range(3):
                self.ui.widgets.column_selector[i].blockSignals(True)
                self.ui.widgets.column_selector[i].clear()
                self.ui.widgets.column_selector[i].addItems(self.column_items)
                self.ui.widgets.column_selector[i].setCurrentIndex(-1)
                self.ui.widgets.column_selector[i].blockSignals(False)
            self.reset()

    def index_changed(self, newIndex: int) -> None:
        """If index changed, reload the new data and handle the gui interaction."""
        if self.ui.widgets.column_selector[0] == self.sender():
            self.ui.widgets.column_selector[1].setEnabled(newIndex != -1)
            if newIndex == -1:
                self.ui.widgets.column_selector[1].setCurrentIndex(-1)
        self.reload_data()

    def transpose_toggled(self, check_state: bool) -> None:
        """Transpose has been toggled, reload data."""
        index = self.ui.widgets.column_selector[0].currentIndex()
        if (
            self.ui.widgets.plot2d.isChecked() is True
            and self.ui.widgets.plot2d_comp.isChecked() is False
            and index >= 0
            and len(self.shapes[index]) < 3
        ):
            # toggle index for 2d data, since x and y invert role
            dummy = self.ui.widgets.column_selector[2].currentIndex()
            self.ui.widgets.column_selector[2].blockSignals(True)
            self.ui.widgets.column_selector[2].setCurrentIndex(
                self.ui.widgets.column_selector[1].currentIndex()
            )
            self.ui.widgets.column_selector[1].setCurrentIndex(dummy)
            self.ui.widgets.column_selector[2].blockSignals(False)
        self.reload_data()

    def plotting_toggled(self, check_state: bool) -> None:
        """Switch the currently selected plotting view to 2D."""
        self.ui.widgets.axes_list[0].setText("z" if check_state is True else "y")
        self.ui.widgets.plot2d_comp.setVisible(check_state)
        if self.ui.widgets.plot2d_comp.isChecked() is True and not check_state:
            self.ui.widgets.plot2d_comp.setChecked(False)
        if self.ui.widgets.plot2d_comp.isChecked() is True:
            check_state = not check_state
        self.ui.widgets.axes_list[2].setVisible(check_state)
        self.ui.widgets.column_selector[2].setVisible(check_state)
        self.ui.actions.export_data.setEnabled(not check_state)
        self.reload_data()

    def plotting_complex(self, check_state: bool) -> None:
        """
        Turn on the more complex 2D plotting widget.

        This is provided by pyqtgraph instead of using the
        SimplePlotWidget.
        """
        if check_state is True:
            self.spw.setVisible(False)
            if self.iv is None:
                # set up image view on first initialization
                self.iv = pyqtgraph.ImageView(view=pyqtgraph.PlotItem())
                self._style_image_view_font(self.iv)
                self._set_image_grid(self.iv, self.ui.actions.show_grid.isChecked())
                self.ui.grid.addWidget(self.iv, 4, 0, 1, -1)
            else:
                self.iv.setVisible(True)
        elif check_state is False and self.iv is not None:
            self.ui.grid.removeWidget(self.iv)
            del self.iv
            self.iv = None
            self.spw.setVisible(True)
        # reload data and set widget labels
        self.plotting_toggled(check_state or self.ui.widgets.plot2d.isChecked())

    def raise_error(self, error: str) -> None:
        """
        Raise the error flag.

        This can be used as callback function to set
        errors from the SimplePlotWidget.
        """
        if error:
            self.error = True
            self.ui.widgets.status.setText(error)
            self.ui.widgets.status.setVisible(True)
        elif self.error:
            self.error = False
            self.ui.widgets.status.setVisible(False)

    def index_callback(self, plot_object: SimplePlotWidget.PlotObject) -> None:
        """
        Handle a change of the ploted index.

        This is acieved via the plot selector of the
        SimplePlotWidget (callback).
        """
        self.ui.widgets.plot2d.blockSignals(True)
        self.ui.widgets.plot2d.setChecked(plot_object.plot2d)
        self.ui.widgets.plot2d.blockSignals(False)
        for i in range(3):
            self.ui.widgets.column_selector[i].blockSignals(True)
            self.ui.widgets.column_selector[i].setCurrentIndex(plot_object.desig[i])
            self.ui.widgets.column_selector[i].blockSignals(False)
        self.reload_data()

    def updatethread(self, state: bool) -> None:
        """
        Run and terminate a thread that reloads the data from the file.

        Run if the filename has changed.
        """
        if state:
            # start updatethread with 2s refresh time
            self.update_thread = UpdateThread(2)
            self.update_thread.update_now.connect(self.conditional_fetch_data)
            self.update_thread.start()
        elif self.update_thread is not None:
            self.update_thread.terminate()
            self.update_thread = None

    def conditional_fetch_data(self, force: bool = False, check: bool = False) -> FetchResult:
        """
        Fetch data from the file.

        Fetches data from the file if force is True, or if the
        modification time is past the time of the latest update (stored
        in self.lu_time). If force is false, this function was called
        from the updatethread, therefore make it update all windows.
        """
        filename = expect_not_none(self.filename, "Trying to fetch data, but filename is None!")
        try:
            stat_result = filename.stat()
        except OSError:
            # file not (temporarily) accessible; fetch_data reports the error
            stat_result = None
        # skip updates if delta is below 20s and filesize is > 300kB
        # to avoid overloading the system with read queries
        skip_update = (
            stat_result is not None
            and stat_result.st_size > 300000
            and time.time() - self.lu_time < 20
        )
        ret = FetchResult.OK
        if (
            stat_result is None
            or force is True
            or (not skip_update and self.lu_time < stat_result.st_mtime)
        ):
            # file has changed after last update,
            # reload the data into the file structure
            ret = self.fetch_data(check=check)
            if ret == FetchResult.LOAD_FAILED:
                return ret
            self.reload_data()
            self.spw.refresh_all_plots()
            self.refresh_columns_size()
        return ret

    def refresh_columns_size(self) -> None:
        """Refresh size of all columns."""
        self.column_items = [
            f"{name} ({unit}), shape: {shape}"
            for name, unit, shape in zip(self.names, self.units, self.shapes)
        ]
        # change names to reflect the dimensions
        for i in range(3):
            for j, item in enumerate(self.column_items):
                self.ui.widgets.column_selector[i].setItemText(j, item)

    def reset(self) -> None:
        """Reset the data view to the default 1d state without selection."""
        for widget in (
            self.ui.widgets.plot2d,
            self.ui.widgets.plot2d_comp,
            self.ui.widgets.transpose,
        ):
            widget.blockSignals(True)
            widget.setChecked(False)
            widget.blockSignals(False)
        # synchronize visibility with the unchecked state
        self.ui.widgets.axes_list[0].setText("y")
        self.ui.widgets.axes_list[2].setVisible(False)
        self.ui.widgets.column_selector[1].setEnabled(False)
        self.ui.widgets.column_selector[2].setVisible(False)
        self.ui.widgets.plot2d_comp.setVisible(False)
        self.ui.widgets.transpose.setVisible(False)
        if self.iv is not None:
            self.ui.grid.removeWidget(self.iv)
            del self.iv
            self.iv = None
        self.spw.setVisible(True)
        self.spw.reset()

    def fetch_data(self, check: bool = False) -> FetchResult:
        """Handle the data operations."""
        filename = expect_not_none(self.filename, "Trying to fetch data, but filename is None!")
        try:
            # every line in this block can raise:
            # _is_hdf5 and loadmatrix open and parse the file (OSError for
            # missing permission or file, parse errors for malformed data),
            # the header and column lookups fail on inconsistent files, and
            # update_data can fail on unusual meta data
            if _is_hdf5(filename):
                self.header, self.data = loadmatrix(str(filename))
            else:
                self.header, self.data = loadmatrix(str(filename), to_polars=True)
            names = self.header["columns"]
            units = self.header["units"]
            shapes = [self._col(col).shape for col in names]
            # update meta data info
            self.meta_viewer.update_data(self.header)
        except OSError as exc:
            # transient: missing permission, file removed, or HDF5 file
            # currently being written; the update thread retries
            logger.warning("could not load file: %s", exc)
            self.ui.widgets.notifier.show_message(
                NotifierMessage(f"Could not read file: {exc}", level=logging.WARNING)
            )
            return FetchResult.LOAD_FAILED
        except Exception as exc:
            logger.exception("error while loading file")
            self.ui.widgets.notifier.show_message(
                NotifierMessage(f"Error when opening file: {exc!r}", level=logging.ERROR)
            )
            return FetchResult.LOAD_FAILED

        # the remaining lines are pure state updates and cannot raise
        ret = FetchResult.OK
        if check:
            if self.names != names:
                ret = FetchResult.COLUMNS_CHANGED
            elif shapes != self.shapes:
                ret = FetchResult.SHAPES_CHANGED
            elif units != self.units:
                # TODO: Discuss whether this should reset # noqa: FIX002
                # or just regenerate names
                ret = FetchResult.SHAPES_CHANGED
        self.names = names
        self.units = units
        self.shapes = shapes
        # update timer
        self.lu_time = time.time()
        return ret

    def _col(self, name: str) -> np.ndarray:
        """Return a data column as a numpy array (object dtype preserved)."""
        if isinstance(self.data, pl.DataFrame):
            return self.data[name].to_numpy()
        return self.data[name]

    def reload_data(self) -> None:
        """
        Wrap the 1d and 2d plotting functions.

        Also, decide which one is appropriate from the state of the gui.
        """
        if not self.names:
            # no file loaded yet, nothing to plot
            return
        if (
            self.ui.widgets.plot2d.isChecked() is True
            or self.ui.widgets.plot2d_comp.isChecked() is True
        ):
            ret = self.reload_data_2d()
        else:
            ret = self.reload_data_curve()
        # handle the error if there is any
        self.handle_error(ret)

    def handle_error(self, ret: int) -> None:
        """Handle a possible dimension error of the reload_data function."""
        if (message := PLOT_ERROR_MESSAGES.get(ret)) is not None:
            self.raise_error(message)
        elif ret > 0 and self.error:
            self.error = False
            self.ui.widgets.status.setVisible(False)

    def reload_data_2d(self) -> int:
        """Reload the data in the 2d case."""
        indexZ, indexX, indexY = [
            self.ui.widgets.column_selector[i].currentIndex() for i in range(3)
        ]

        # Declare the dictionaries as Optional[PlotData]
        x: PlotData | None = None
        y: PlotData | None = None
        z: PlotData | None = None

        if indexZ == -1:
            # empty index selected
            return -3

        data_vars: list[PlotData | None] = [z, x, y]
        indices = [indexZ, indexX, indexY]

        for i, index in enumerate(indices):
            if index == -1:
                dim = 0
                data_vars[i] = {
                    "label": "",
                    "desig": -1,
                    "unit": "",
                    "data": NO_DATA,
                    "shape": (0,),
                    "dim": 0,
                }
            else:
                dim = len(self.shapes[index])
                name = self.names[index]
                data = self._col(name)

                if data.size == 0:
                    return -9

                data_vars[i] = {
                    "label": name,
                    "desig": index,
                    "unit": self.units[index],
                    "data": data,
                    "shape": data.shape,
                    "dim": dim,
                }
            if dim > 2 and i == 0 and self.ui.widgets.plot2d_comp.isChecked() is True:
                self.ui.widgets.column_selector[1].setEnabled(True)
            elif i == 0 and self.ui.widgets.plot2d_comp.isChecked() is True:
                self.ui.widgets.column_selector[1].setEnabled(False)
                self.ui.widgets.column_selector[1].setCurrentIndex(-1)
            elif i == 0 and self.ui.widgets.column_selector[1].isEnabled() is False:
                # if coming from complex view and x was disabled, enable now
                self.ui.widgets.column_selector[1].setEnabled(True)
            if dim > 2 and i == 0 and self.ui.widgets.plot2d_comp.isChecked() is False:
                # 3D plotting, disable y since it is not meaningful here
                # x gives the plotting axis (i.e. value corresponding to index)
                self.ui.widgets.axes_list[2].setVisible(False)
                self.ui.widgets.column_selector[2].setVisible(False)
                self.ui.widgets.column_selector[2].setCurrentIndex(-1)
            elif i == 0 and self.ui.widgets.plot2d_comp.isChecked() is False:
                self.ui.widgets.axes_list[2].setVisible(True)
                self.ui.widgets.column_selector[2].setVisible(True)
            if (dim < 2 and i == 0) or dim > 3:
                # dimensions not compatible
                # <1D or >3D data cannot be 2d plotted.
                return -5

        z, x, y = data_vars

        # Check for the sentinel value
        if x is None or y is None or z is None or z["data"] is NO_DATA:
            return -9
        # data in a 2d plot can always be transposed
        self.ui.widgets.transpose.setVisible(True)

        # data is loaded, now try to combine the data so that it becomes
        # plottable in a 2d plot
        transpose = False
        if self.ui.widgets.transpose.isChecked() is True:
            transpose = True
            if z["dim"] == 3:
                z["data"] = z["data"].transpose(0, 2, 1)
            else:
                z["data"] = z["data"].T
        z["shape"] = z["data"].shape
        if x["data"] is NO_DATA:
            x = PlotData(
                label="array index",
                unit="",
                dim=1,
                data=np.arange(z["shape"][0]),
                desig=-1,
                shape=(z["shape"][0],),
            )
        else:
            index = 1 if (transpose is True and x["dim"] > 1) else 0
            lenx = x["shape"][index]
            if lenx != z["shape"][0]:
                return -7
            if x["dim"] < 2:
                x["data"] = np.linspace(x["data"][0], x["data"][-1], lenx)
            else:
                if transpose is False:
                    x["data"] = np.linspace(x["data"][0, 0], x["data"][-1, 0], lenx)
                else:
                    x["data"] = np.linspace(x["data"][0, 0], x["data"][0, -1], lenx)
            x["shape"] = (lenx,)
            x["dim"] = 1

        if y["data"] is NO_DATA:
            y = PlotData(
                label="array index",
                unit="",
                dim=1,
                data=np.arange(z["shape"][1]),
                desig=-1,
                shape=(z["shape"][1],),
            )
        else:
            index = 1 if transpose is False and y["dim"] > 1 else 0
            leny = y["shape"][index]
            if leny != z["shape"][1]:
                return -8
            if y["dim"] < 2:
                y["data"] = np.linspace(y["data"][0], y["data"][-1], leny)
            else:
                if transpose is False:
                    y["data"] = np.linspace(y["data"][0, 0], y["data"][0, -1], leny)
                else:
                    y["data"] = np.linspace(y["data"][0, 0], y["data"][-1, 0], leny)
            y["shape"] = (leny,)
            y["dim"] = 1

        if self.ui.widgets.plot2d_comp.isChecked() is True:
            if z["dim"] > 2:
                axes = {"t": 0, "x": 1, "y": 2}
            else:
                axes = {"x": 0, "y": 1}
            if self.iv is not None:
                self.iv.setImage(z["data"], axes=axes, xvals=x["data"])
                self.iv.getView().invertY(False)
                self.iv.getView().setAspectLocked(False)
                self.iv.getHistogramWidget().axis.setLabel(z["label"])
        else:
            self.spw.plot(z, x, y, plot2d=self.ui.widgets.plot2d.isChecked())
        return 0

    @no_type_check
    def reload_data_curve(self) -> int:
        """
        Reload the data.

        Try to make the dimensions suitable for a 1D curve plot by smart
        guessing from the data dimension.
        """
        indexY, indexX = [self.ui.widgets.column_selector[i].currentIndex() for i in range(2)]

        # disable transpose widget
        self.ui.widgets.transpose.setVisible(False)

        y: PlotData | None = None
        x: PlotData | None = None

        if indexY == -1:
            # empty index selected
            return -3
        elif indexX == -1:
            # set up axis labels and units according to index
            dim = len(self.shapes[indexY])
            if dim >= 3:
                return -2
            if dim == 2:
                self.ui.widgets.transpose.setVisible(True)

            yname = self.names[indexY]

            y_data = self._col(yname)
            if self.ui.widgets.transpose.isChecked() is True and dim == 2:
                y_data = y_data.T

            y = {
                "label": yname,
                "desig": indexY,
                "unit": self.units[indexY],
                "data": y_data,
                "shape": y_data.shape,
                "dim": dim,
            }

            x_shape = (y["shape"][0],)
            x = {
                "label": "array index",
                "unit": "",
                "dim": 1,
                "data": np.arange(y["shape"][0]),
                "desig": -1,
                "shape": x_shape,
            }
        else:
            # both axes are defined, set up x and y dictionary
            yname = self.names[indexY]
            y = {
                "label": yname,
                "desig": indexY,
                "unit": self.units[indexY],
                "data": self._col(yname),
                "shape": self.shapes[indexY],
                "dim": len(self.shapes[indexY]),
            }
            xname = self.names[indexX]
            x = {
                "label": xname,
                "desig": indexX,
                "unit": self.units[indexX],
                "data": self._col(xname),
                "shape": self.shapes[indexX],
                "dim": len(self.shapes[indexX]),
            }

        if y["data"].size == 0 or x["data"].size == 0:
            return -9

        # data is loaded, now try to combine the data so that it becomes
        # plottable in a curve/scatter plot
        if x["shape"] != y["shape"]:
            # data has uneqal shape, so we need to think about format
            if x["dim"] == 1 and y["dim"] == 1:
                # one dimensional data but of uneven length
                # attempt to reshape
                small_axis = min(x["shape"][0], y["shape"][0])
                large_axis = max(x["shape"][0], y["shape"][0])
                if large_axis % small_axis == 0:
                    # data can be reshaped
                    x["data"] = x["data"].reshape(small_axis, -1)
                    y["data"] = y["data"].reshape(small_axis, -1)
                else:
                    # data cannot be reshaped, abort
                    return -1
            elif x["shape"][0] == y["shape"][0]:
                # same length on first axis, reshape into sets of curves
                # with the length given by the identical axis.
                x["data"] = x["data"].reshape(x["shape"][0], -1)
                y["data"] = y["data"].reshape(x["shape"][0], -1)
                # This will flatten 3D arrays into something that can be
                # previewed as curve, although it does not make too
                # much sense.
            elif x["data"].size == y["data"].size:
                # data has same size, try to reshape to the one with higher
                # dimension
                reshape_dim = x["shape"] if x["dim"] > y["dim"] else y["shape"]
                x["data"] = x["data"].reshape(reshape_dim)
                y["data"] = y["data"].reshape(reshape_dim)
                # Might be smarter to flatten?
            else:
                # data multidimensional but with different dimensions, so
                # we do not know how to handle this
                return -4
        else:
            # data identical with single or multiple dimension, no reshaping
            # required
            if x["dim"] < 3:
                # data is has lower dimension than three
                if x["dim"] == 2:
                    # identidcal 2D data on both axes,
                    # allow and handle transposition
                    self.ui.widgets.transpose.setVisible(True)
                    if self.ui.widgets.transpose.isChecked() is True:
                        x["data"] = x["data"].T
                        y["data"] = y["data"].T
            else:
                # data has too many dimensions to display, one can possibly
                # reshape for the first axis to match and flatten the data
                # to two dimensions, but this will be horrible for the meaning
                # of 3D data. I see no use case in implementing this
                return -2

        # update meta information and data
        self.spw.plot(y, x, plot2d=self.ui.widgets.plot2d.isChecked())
        return 0


def main(file: str | None = None) -> None:
    """Set the basic GUI parameters and run."""
    install_error_handler()
    install_qt_error_dialog()
    app = MApplication(sys.argv)
    app.setDesktopFileName("matrix-preview")
    # we need to ignore this signal here otherwise we are kicked into
    # background when matrix returns. see run_as_fg_process
    if hasattr(signal, "SIGTTOU"):  # signal only on POSIX compliant systems
        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    if file is not None:
        ex = SweepPreview(None, Path(file))
    elif len(sys.argv) < 2:
        ex = SweepPreview(None, None)
    else:
        ex = SweepPreview(None, Path(sys.argv[1]))
    ex.restore_window_state()
    ret = app.exec()
    sys.exit(ret)
