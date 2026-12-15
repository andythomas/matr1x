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
"""Test the dataset model."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import polars as pl
import pytest

from matr1x.analyzer.model import Dataset


def test_dataset_columns_and_units():
    """Expose column names, units, types and lengths."""
    dataset = Dataset(
        dataset_id="sample",
        source=Path("sample.ma8"),
        data=pl.DataFrame({"B": [0.0, 1.0], "R": [2.0, 3.0]}),
        units={"B": "T", "R": "Ohm"},
        metadata={"comment": "test"},
    )
    assert dataset.column_names == ("B", "R")
    assert [column.name for column in dataset.columns] == ["B", "R"]
    assert [column.unit for column in dataset.columns] == ["T", "Ohm"]
    assert [column.length for column in dataset.columns] == [2, 2]
    assert dataset.column("R").to_list() == [2.0, 3.0]
    with pytest.raises(KeyError, match="column 'nope'"):
        dataset.column("nope")


def test_dataset_is_frozen():
    """Reject changing the dataset and its mappings after construction."""
    dataset = Dataset(
        dataset_id="sample",
        source=Path("sample.ma8"),
        data=pl.DataFrame({"x": [1]}),
        units={"x": "V"},
        metadata={"comment": "test"},
    )
    with pytest.raises(FrozenInstanceError):
        dataset.dataset_id = "other"  # ty: ignore[invalid-assignment]
    with pytest.raises(TypeError):
        dataset.units["x"] = "A"  # ty: ignore[invalid-assignment]
    with pytest.raises(TypeError):
        dataset.metadata["comment"] = "changed"  # ty: ignore[invalid-assignment]


def test_long_format_grid_round_trip():
    """Pivot long-format 3D data into a grid without losing points."""
    table = pl.DataFrame(
        {
            "x": [0.0, 1.0, 0.0, 1.0],
            "y": [0.0, 0.0, 1.0, 1.0],
            "z": [1.0, 2.0, 3.0, 4.0],
        }
    )
    dataset = Dataset("map", Path("map.ma8"), table)
    grid = dataset.to_grid("x", "y", "z")
    assert grid.x == (0.0, 1.0)
    assert grid.y == (0.0, 1.0)
    assert grid.z == ((1.0, 2.0), (3.0, 4.0))
    flattened = {(x, y): z for y, row in zip(grid.y, grid.z) for x, z in zip(grid.x, row)}
    assert flattened == {(row["x"], row["y"]): row["z"] for row in table.iter_rows(named=True)}


def test_grid_rejects_duplicate_coordinates():
    """Reject long-format data with more than one value per coordinate."""
    dataset = Dataset(
        "map",
        Path("map.ma8"),
        pl.DataFrame({"x": [0.0, 0.0], "y": [0.0, 0.0], "z": [1.0, 2.0]}),
    )
    with pytest.raises(ValueError, match="multiple 'z' values"):
        dataset.to_grid("x", "y", "z")
