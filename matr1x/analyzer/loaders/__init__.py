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
"""Discover and manage data loader plugins."""

import logging
from importlib.metadata import entry_points
from pathlib import Path

from matr1x.analyzer.loaders.base import DataLoader, LoaderError
from matr1x.analyzer.model import Dataset

ENTRY_POINT_GROUP = "matr1x.analyzer.loaders"
logger = logging.getLogger(__name__)

__all__ = [
    "ENTRY_POINT_GROUP",
    "DataLoader",
    "LoaderError",
    "LoaderRegistry",
    "create_default_registry",
    "discover_loaders",
]


def discover_loaders() -> tuple[DataLoader, ...]:
    """Return loader classes published through entry points."""
    loaders: list[DataLoader] = []
    names: set[str] = set()
    for entry_point in entry_points(group=ENTRY_POINT_GROUP):
        try:
            candidate = entry_point.load()()
            if not isinstance(candidate, DataLoader):
                raise TypeError("entry point does not provide a DataLoader")
        except Exception as error:  # noqa: BLE001 - plugins are untrusted
            logger.warning("Skipping loader plugin %r: %s", entry_point.name, error)
            continue
        if candidate.name in names:
            logger.warning("Skipping duplicate loader plugin %r", candidate.name)
            continue
        names.add(candidate.name)
        loaders.append(candidate)
    return tuple(loaders)


class LoaderRegistry:
    """Select a loader for a path from registered plugins."""

    def __init__(self) -> None:
        """Create an empty loader registry."""
        self._loaders: list[DataLoader] = []

    @property
    def loaders(self) -> tuple[DataLoader, ...]:
        """Return the registered loaders in registration order."""
        return tuple(self._loaders)

    def register(self, loader: DataLoader) -> DataLoader:
        """Add a loader plugin and return it."""
        if any(existing.name == loader.name for existing in self._loaders):
            raise ValueError(f"a loader named {loader.name!r} is already registered")
        self._loaders.append(loader)
        return loader

    def loader_for(self, path: Path) -> DataLoader:
        """Return the first registered loader that accepts a path."""
        path = Path(path)
        for loader in self._loaders:
            if loader.sniff(path):
                return loader
        suffixes = sorted(
            {suffix.lower() for loader in self._loaders for suffix in loader.suffixes}
        )
        supported = ", ".join(suffixes) or "none"
        raise LoaderError(f"no loader for {path.name!r}; supported suffixes: {supported}")

    def load(self, path: Path) -> Dataset:
        """Load a file with the loader registered for its type."""
        path = Path(path)
        return self.loader_for(path).load(path)

    @property
    def suffixes(self) -> tuple[str, ...]:
        """Return all supported file suffixes."""
        return tuple(
            sorted({suffix.lower() for loader in self._loaders for suffix in loader.suffixes})
        )

    def file_dialog_filter(self) -> str:
        """Return a Qt file-dialog filter for all supported files."""
        suffixes = sorted(
            {suffix.lower() for loader in self._loaders for suffix in loader.suffixes},
            key=lambda value: (len(value), value),
            reverse=True,
        )
        patterns = " ".join(f"*{suffix}" for suffix in suffixes)
        filters = [f"Data files ({patterns})"] if patterns else []
        filters.append("All files (*)")
        return ";;".join(filters)


def create_default_registry() -> LoaderRegistry:
    """Return a registry with all discovered loaders."""
    registry = LoaderRegistry()
    for loader in discover_loaders():
        registry.register(loader)
    return registry
