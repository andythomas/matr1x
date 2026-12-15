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
"""Load matrix file formats (.ma6/.ma7/.ma8)."""

from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar, cast

import numpy as np
import polars as pl

from matr1x.analyzer.loaders.base import LoaderError
from matr1x.analyzer.model import Dataset, MetadataValue
from matr1x.core.eval import HeaderDict, loadmatrix

__all__ = ["MatrixLoader"]


def _frame_from_mapping(data: Mapping[str, np.ndarray]) -> pl.DataFrame:
    """Convert a mapping of equally long arrays into a data frame."""
    lengths = {len(values) for values in data.values()}
    if len(lengths) != 1:
        raise LoaderError("the file contains columns of unequal length")
    return pl.DataFrame({str(name): np.asarray(values).tolist() for name, values in data.items()})


def _frame_from_recarray(data: np.ndarray) -> pl.DataFrame:
    """Convert a structured numpy array into a data frame."""
    names = data.dtype.names or ()
    return pl.DataFrame({name: np.asarray(data[name]).tolist() for name in names})


def _metadata_value(value: MetadataValue) -> MetadataValue:
    """Copy nested metadata values into independent containers."""
    if isinstance(value, dict):
        return {str(key): _metadata_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_metadata_value(item) for item in value]
    return value


def _metadata(header: HeaderDict) -> dict[str, MetadataValue]:
    """Convert a matrix header into metadata values."""
    return {key: _metadata_value(cast(MetadataValue, value)) for key, value in header.items()}


class MatrixLoader:
    """Load matrix ASCII text and HDF5-backed matrix files."""

    name: ClassVar[str] = "Matrix ASCII data"
    suffixes: ClassVar[tuple[str, ...]] = (".ma6", ".ma7", ".ma8")

    def sniff(self, path: Path) -> bool:
        """Return whether the file has a matrix suffix."""
        return path.suffix.lower() in self.suffixes

    def load(self, path: Path) -> Dataset:
        """Read one matrix file into a dataset."""
        path = Path(path)
        try:
            header, data = loadmatrix(path, to_polars=True)
        except NotImplementedError:
            header, data = loadmatrix(path)
        if isinstance(data, pl.DataFrame):
            frame = data
        elif isinstance(data, Mapping):
            frame = _frame_from_mapping(data)
        elif isinstance(data, np.ndarray):
            frame = _frame_from_recarray(data)
        else:
            raise LoaderError(f"unexpected data type from loader: {type(data)!r}")
        header_units = header["units"]
        return Dataset(
            dataset_id=path.stem,
            source=path,
            data=frame,
            units={
                column: str(header_units[index]) if index < len(header_units) else ""
                for index, column in enumerate(frame.columns)
            },
            metadata=_metadata(header),
        )
