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
"""Test the loader protocol and registry."""

from pathlib import Path

import pytest

from matr1x.analyzer.loaders import LoaderRegistry
from matr1x.analyzer.loaders.base import LoaderError
from matr1x.analyzer.loaders.matrix import MatrixLoader


def create_registry() -> LoaderRegistry:
    """Return a registry with the built-in matrix loader."""
    registry = LoaderRegistry()
    registry.register(MatrixLoader())
    return registry


@pytest.mark.parametrize(
    ("filename", "height", "column", "unit"),
    [
        ("ARMR.ma6", 2196, "tlakeshore", "K"),
        ("random_test.ma8", 100, "timeUTC", "s"),
        ("random_test.h5.ma8", 74, "dev1 p1", "cnt"),
        ("mgk240213.ma7", 1460, "x field", "T"),
        ("magic_sample.h5.ma7", 1, "FSW8 f", "Hz"),
    ],
)
def test_matrix_files(data_dir: Path, filename: str, height: int, column: str, unit: str):
    """Load text and HDF5 matrix files through the registry."""
    path = data_dir / filename
    dataset = create_registry().load(path)
    assert dataset.dataset_id == path.stem
    assert dataset.source == path
    assert dataset.data.height == height
    assert dataset.units[column] == unit
    assert dataset.column_names == tuple(dataset.data.columns)


def test_ma8_header(data_dir: Path):
    """Map matrix header columns and units into the dataset."""
    dataset = create_registry().load(data_dir / "random_test.ma8")
    assert dataset.column_names == (
        "dev1 p3a",
        "dev1 p3b",
        "dev1 p2",
        "dev1 p1",
        "dev2 p1",
        "timeUTC",
    )
    assert dataset.units["dev2 p1"] == "cnt"
    assert dataset.metadata["status"] == "finished"


def test_unknown_suffix(tmp_path: Path):
    """Reject files that no loader accepts."""
    with pytest.raises(LoaderError, match="supported suffixes"):
        create_registry().load(tmp_path / "sample.xyz")


def test_registry_selection_and_filter():
    """Select the first matching loader and build a dialog filter."""
    registry = create_registry()
    assert registry.loader_for(Path("sample.h5.ma8")).name == "Matrix ASCII data"
    assert registry.file_dialog_filter() == "Data files (*.ma8 *.ma7 *.ma6);;All files (*)"
    with pytest.raises(ValueError, match="already registered"):
        registry.register(MatrixLoader())
