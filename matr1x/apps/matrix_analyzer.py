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
"""Create publication-quality viewgraphs from matrix data files."""

import logging
import signal
import sys
from collections.abc import Mapping
from importlib.util import find_spec
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QLabel,
    QMenu,
    QMenuBar,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

import matr1x
import matr1x.core.config as core_config
from matr1x.analyzer import AnalysisSession
from matr1x.analyzer.loaders import LoaderError
from matr1x.analyzer.model import Dataset
from matr1x.core.error_handling import install_error_handler
from matr1x.gui.app import AboutBox, MApplication, SaferQSettings
from matr1x.gui.error_dialog import install_qt_error_dialog
from matr1x.gui.helpers import (
    create_matr1x_quit_action,
    create_matrix_settings_action,
    get_matrix_icon,
    open_matrix_toml,
)
from matr1x.gui.logging import LoggingWindow
from matr1x.gui.mixins import FileDropMixin, LogWindowMixin
from matr1x.gui.shared import MMainWindow, MToolBar, Notifier, check_config

logger = logging.getLogger(__name__)

__all__ = ["MainWindow", "main"]

if sys.platform == "win32":
    try:
        from ctypes import windll

        myappid = "python.matr1x.matrix-analyzer.version"
        windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except ImportError:
        pass

# The packages provided by the `analyzer` extra. They are optional so the
# base installation keeps working, which is why main() checks them explicitly.
REQUIRED_PACKAGES = ("matplotlib",)
INSTALL_HINT = "pip install matr1x[analyzer]"
RECENT_FILES_KEY = "recent_files"
MAX_RECENT_FILES = 8


def missing_dependencies() -> list[str]:
    """Return the optional packages required by matrix-analyzer."""
    return [package for package in REQUIRED_PACKAGES if find_spec(package) is None]


class DatasetPanel(QDockWidget):
    """List open datasets and their columns with units."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create an empty dataset panel."""
        super().__init__("Datasets", parent)
        self.setObjectName("dataset_panel")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(("Dataset", "Column", "Unit"))
        self.tree.setColumnWidth(0, 180)
        self.setWidget(self.tree)

    def update_datasets(self, datasets: Mapping[str, Dataset]) -> None:
        """Replace the tree contents with the open datasets."""
        self.tree.clear()
        for dataset in datasets.values():
            item = QTreeWidgetItem([dataset.dataset_id, str(dataset.source), ""])
            item.setToolTip(0, str(dataset.source))
            for column in dataset.columns:
                item.addChild(QTreeWidgetItem([column.name, column.dtype, column.unit]))
            self.tree.addTopLevelItem(item)
            item.setExpanded(True)

    def dataset_ids(self) -> tuple[str, ...]:
        """Return the ids listed in the tree in panel order."""
        ids = []
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item is not None:
                ids.append(item.text(0))
        return tuple(ids)


class UIBuilder:
    """Create the actions, widgets and menus of the main window."""

    def __init__(self) -> None:
        self.quit: QAction = create_matr1x_quit_action()
        self.open: QAction = QAction("&Open...")
        self.open.setShortcut(QKeySequence.StandardKey.Open)
        self.open_recent: QMenu | None = None
        self.matrix_settings: QAction = create_matrix_settings_action()
        self.show_log: QAction = LogWindowMixin.create_show_log_action()
        self.post_install: QAction = LogWindowMixin.create_post_install_action()
        self.remove_desktop_integration: QAction = (
            LogWindowMixin.create_remove_desktop_integration_action()
        )
        self.about_box = AboutBox(
            "Matrix Analyzer",
            get_matrix_icon("matr1x-matrix-analyzer.png"),
            matr1x,
            core_config.datetimefmt,
        )
        self.notifier = Notifier(logger)
        self.toolbar = MToolBar("Toolbar")
        self.menubar = self._create_menu()
        self.central_widget = QWidget()
        self.placeholder = QLabel("No data loaded.")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setMinimumHeight(350)
        self._create_central_layout()

    def _create_central_layout(self) -> None:
        """Create the placeholder layout of the empty window."""
        layout = QVBoxLayout(self.central_widget)
        layout.addWidget(self.notifier)
        layout.addWidget(self.placeholder)

    def _create_menu(self) -> QMenuBar:
        """Create the main menu."""
        menu = QMenuBar()
        file_menu = menu.addMenu("&File")
        file_menu.addAction(self.open)
        self.open_recent = file_menu.addMenu("Open Recent")
        file_menu.addSeparator()
        file_menu.addAction(self.quit)
        view_menu = menu.addMenu("&View")
        view_menu.addAction(self.toolbar.action)
        view_menu.addSeparator()
        view_menu.addAction(self.matrix_settings)
        help_menu = menu.addMenu("&Help")
        LogWindowMixin.add_common_help_actions(help_menu, self)
        help_menu.addAction(self.about_box.action)
        return menu


class MainWindow(FileDropMixin, LogWindowMixin, MMainWindow):
    """The matrix-analyzer main window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.log_window = LoggingWindow(parent=self)
        self.log_window.hide()
        logger.info("matrix-analyzer starting")
        self.setWindowTitle("Matrix Analyzer")
        self.setWindowIcon(get_matrix_icon("matr1x-matrix-analyzer.png"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.session = AnalysisSession()
        self.ui = UIBuilder()
        self.setMenuBar(self.ui.menubar)
        self.addToolBar(self.ui.toolbar)
        self.setCentralWidget(self.ui.central_widget)
        self.dataset_panel = DatasetPanel(self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dataset_panel)
        self.settings = SaferQSettings("matr1x", "analyzer")
        self._recent_files: list[Path] = []
        self._create_connections()
        self.session.changed.append(self._refresh_datasets)
        self._restore_recent_files()
        self._refresh_datasets()
        self.setAcceptDrops(True)
        self.setValidExtensions(list(self.session.registry.suffixes))
        check_config(core_config.config, self.ui.notifier)

    def _create_connections(self) -> None:
        """Connect actions with application logic."""
        self.ui.quit.triggered.connect(self.close)
        self.ui.open.triggered.connect(self.open_file_dialog)
        self.file_dropped.connect(lambda filename: self.open_file(Path(filename)))
        self.ui.matrix_settings.triggered.connect(open_matrix_toml)
        self.ui.show_log.triggered.connect(self.toggle_log_window)
        self.log_window.visibility_changed.connect(
            lambda visible: self._on_log_window_visibility_changed(visible, self.ui)
        )

    def open_file_dialog(self) -> None:
        """Choose and load a data file."""
        filename = QFileDialog.getOpenFileName(
            self, "Open data file", "", self.session.registry.file_dialog_filter()
        )[0]
        if filename:
            self.open_file(Path(filename))

    def open_file(self, path: Path) -> None:
        """Load a file without closing any open dataset."""
        try:
            dataset_id = self.session.load(path)
        except (LoaderError, OSError) as error:
            logger.error("could not open %s: %s", path, error)
            QMessageBox.critical(self, "Could not open file", str(error))
            return
        logger.info("opened %s as %s", path, dataset_id)
        self._remember_file(path)

    def _refresh_datasets(self) -> None:
        """Show the datasets of the session in the dataset panel."""
        self.dataset_panel.update_datasets(self.session.datasets)

    def _restore_recent_files(self) -> None:
        """Restore the recent file list from the application settings."""
        entries = self.settings.safer_value(RECENT_FILES_KEY, [], list)
        paths = [Path(entry) for entry in entries if isinstance(entry, str)]
        self._recent_files = [path for path in paths if path.is_file()]
        self._refresh_recent_menu()

    def _remember_file(self, path: Path) -> None:
        """Store a file at the top of the recent file list."""
        path = path.resolve()
        previous = [entry for entry in self._recent_files if entry != path]
        self._recent_files = [path, *previous][:MAX_RECENT_FILES]
        self.settings.setValue(RECENT_FILES_KEY, [str(entry) for entry in self._recent_files])
        self._refresh_recent_menu()

    def _refresh_recent_menu(self) -> None:
        """Rebuild the list of recently opened files."""
        menu = self.ui.open_recent
        if menu is None:
            return
        menu.clear()
        if not self._recent_files:
            action = menu.addAction("No recent files")
            action.setEnabled(False)
            return
        for path in self._recent_files:
            action = menu.addAction(path.name)
            action.setToolTip(str(path))
            action.triggered.connect(
                lambda _checked=False, selected=path: self.open_file(selected)
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        """Save window state and close the window."""
        self.save_window_state()
        self.cleanup_log_window()
        event.accept()

    def save_window_state(self) -> None:
        """Save application configuration until the next startup."""
        self.save_layout_state(self.settings)
        self.save_log_window_state(self.settings)

    def restore_window_state(self) -> None:
        """Restore application configuration from the previous use."""
        self.restore_layout_state(self.settings)
        self.restore_log_window_state(self.settings)


def main() -> None:
    """Set the basic GUI parameters and run."""
    install_error_handler()
    install_qt_error_dialog()
    app = MApplication(sys.argv)
    app.setDesktopFileName("matrix-analyzer")
    # we need to ignore this signal here otherwise we are kicked into
    # background when matrix returns. see run_as_fg_process
    if hasattr(signal, "SIGTTOU"):  # signal only on POSIX compliant systems
        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    missing = missing_dependencies()
    if missing:
        message = (
            "matrix-analyzer requires the analyzer extra.\n\n"
            f"Missing packages: {', '.join(missing)}\n\n"
            f"Install it with `{INSTALL_HINT}`."
        )
        logger.error(message)
        sys.stderr.write(f"{message}\n")
        QMessageBox.critical(None, "Missing optional dependencies", message)
        sys.exit(1)
    window = MainWindow()
    window.show()
    window.restore_window_state()
    ret = app.exec()
    logger.info("matrix-analyzer exiting")
    sys.exit(ret)
