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
"""Test the matrix-analyzer GUI."""

import pytest

pytest.importorskip("matplotlib")

from matr1x.apps import matrix_analyzer


def test_matrix_analyzer_run(qtbot, qapp):
    """Show the matrix-analyzer window."""
    main_window = matrix_analyzer.MainWindow()
    main_window.show()
    qtbot.addWidget(main_window)
    qtbot.waitExposed(main_window)
    qapp.processEvents()
    assert main_window.isVisible()
    assert main_window.windowTitle() == "Matrix Analyzer"


def test_matrix_analyzer_lists_datasets(qtbot, qapp, data_dir):
    """List multiple loaded datasets in the dataset panel."""
    main_window = matrix_analyzer.MainWindow()
    qtbot.addWidget(main_window)
    first = main_window.session.load(data_dir / "random_test.ma8")
    second = main_window.session.load(data_dir / "ARMR.ma6")
    assert first != second
    assert main_window.dataset_panel.dataset_ids() == (first, second)
    item = main_window.dataset_panel.tree.topLevelItem(0)
    assert item is not None
    assert item.childCount() == len(main_window.session.columns(first))
