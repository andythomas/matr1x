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
"""Describe loaded datasets and their tabular data."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import TypeAlias

import polars as pl

MetadataValue: TypeAlias = (
    str | int | float | bool | None | list["MetadataValue"] | dict[str, "MetadataValue"]
)

__all__ = ["ColumnInfo", "Dataset", "GridData"]


@dataclass(frozen=True)
class ColumnInfo:
    """Describe one column of a dataset."""

    name: str
    unit: str
    dtype: str
    length: int


@dataclass(frozen=True)
class GridData:
    """Store long-format data pivoted into a regular grid."""

    x: tuple[float, ...]
    y: tuple[float, ...]
    z: tuple[tuple[float | None, ...], ...]


@dataclass(frozen=True)
class Dataset:
    """
    Store one loaded data file and its tabular data.

    Gridded 3D data uses the long format, with one row per `(x, y, z)`
    point; `to_grid` pivots it for rendering.
    """

    dataset_id: str
    source: Path
    data: pl.DataFrame
    units: Mapping[str, str] = field(default_factory=dict)
    metadata: Mapping[str, MetadataValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Normalize the source path and freeze the metadata mappings."""
        object.__setattr__(self, "source", Path(self.source))
        object.__setattr__(self, "units", MappingProxyType(dict(self.units)))
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))

    @property
    def column_names(self) -> tuple[str, ...]:
        """Return the column names in table order."""
        return tuple(self.data.columns)

    @property
    def columns(self) -> tuple[ColumnInfo, ...]:
        """Return the columns with their units and data types."""
        return tuple(
            ColumnInfo(
                name=name,
                unit=self.units.get(name, ""),
                dtype=str(self.data.schema[name]),
                length=self.data.height,
            )
            for name in self.column_names
        )

    def column(self, name: str) -> pl.Series:
        """Return one data column, raising `KeyError` if it is unknown."""
        if name not in self.data.columns:
            available = ", ".join(self.column_names)
            raise KeyError(f"column {name!r} is not available; columns are: {available}")
        return self.data[name]

    def to_grid(self, x: str, y: str, z: str) -> GridData:
        """
        Pivot long-format data into a row-major grid.

        Coordinates are sorted and missing grid points become `None`.
        Duplicate `(x, y)` coordinates raise `ValueError`.
        """
        for name in (x, y, z):
            self.column(name)
        table = self.data.select(x, y, z).drop_nulls().unique()
        if table.select(x, y).unique().height != table.height:
            raise ValueError(f"multiple {z!r} values for one ({x!r}, {y!r}) coordinate")
        x_values = tuple(
            sorted(
                float(value) for value in table.select(pl.col(x).unique()).get_column(x).to_list()
            )
        )
        y_values = tuple(
            sorted(
                float(value) for value in table.select(pl.col(y).unique()).get_column(y).to_list()
            )
        )
        lookup = {
            (float(row[x]), float(row[y])): float(row[z]) for row in table.iter_rows(named=True)
        }
        grid = tuple(
            tuple(lookup.get((x_value, y_value)) for x_value in x_values) for y_value in y_values
        )
        return GridData(x=x_values, y=y_values, z=grid)
