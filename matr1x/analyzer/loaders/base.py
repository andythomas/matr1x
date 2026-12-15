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
"""Define the data loader protocol and errors."""

from pathlib import Path
from typing import ClassVar, Protocol, runtime_checkable

from matr1x.analyzer.model import Dataset

__all__ = ["DataLoader", "LoaderError"]


class LoaderError(ValueError):
    """Signal a file that no loader can read."""


@runtime_checkable
class DataLoader(Protocol):
    """Define a file format that matrix-analyzer can open."""

    name: ClassVar[str]
    suffixes: ClassVar[tuple[str, ...]]

    def sniff(self, path: Path) -> bool:
        """Return whether this loader can read the file."""
        ...

    def load(self, path: Path) -> Dataset:
        """Read the file into a dataset."""
        ...
