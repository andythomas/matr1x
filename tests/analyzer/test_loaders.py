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

import logging
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path
from typing import ClassVar

import polars as pl
import pytest

from matr1x.analyzer.loaders import (
    ENTRY_POINT_GROUP,
    LoaderRegistry,
    create_default_registry,
    discover_loaders,
)
from matr1x.analyzer.loaders.base import DataLoader, LoaderError
from matr1x.analyzer.loaders.matrix import MatrixLoader
from matr1x.analyzer.model import Dataset


class CsvLoader:
    """Load CSV files for discovery tests."""

    name: ClassVar[str] = "CSV data"
    suffixes: ClassVar[tuple[str, ...]] = (".csv",)

    def sniff(self, path: Path) -> bool:
        """Return whether the file has a CSV suffix."""
        return path.suffix.lower() in self.suffixes

    def load(self, path: Path) -> Dataset:
        """Return a placeholder dataset."""
        return Dataset(path.stem, path, pl.DataFrame({"x": [1.0]}))


class OtherCsvLoader(CsvLoader):
    """Provide a second loader for the same suffix."""

    name: ClassVar[str] = "Other CSV data"


class BrokenLoader:
    """Fail while a plugin is constructed."""

    name: ClassVar[str] = "Broken data"
    suffixes: ClassVar[tuple[str, ...]] = (".broken",)

    def __init__(self) -> None:
        raise RuntimeError("missing dependency")

    def sniff(self, path: Path) -> bool:
        """Return whether the file has a broken suffix."""
        return path.suffix.lower() in self.suffixes

    def load(self, path: Path) -> Dataset:
        """Return a placeholder dataset."""
        return Dataset(path.stem, path, pl.DataFrame({"x": [1.0]}))


class FakeEntryPoint:
    """Stand in for an importlib entry point."""

    def __init__(self, name: str, loader: Callable[[], DataLoader]) -> None:
        self.name = name
        self._loader = loader

    def load(self) -> Callable[[], DataLoader]:
        """Return the loader class."""
        return self._loader


class BrokenEntryPoint:
    """Fail while an entry point is imported."""

    def __init__(self, name: str) -> None:
        self.name = name

    def load(self) -> Callable[[], DataLoader]:
        """Raise the import error of a missing dependency."""
        raise ImportError("missing plugin dependency")


def patch_entry_points(
    monkeypatch: pytest.MonkeyPatch,
    entries: tuple[FakeEntryPoint | BrokenEntryPoint, ...],
) -> None:
    """Replace entry-point discovery with fixed test entries."""

    def fake_entry_points(*, group: str) -> tuple[FakeEntryPoint | BrokenEntryPoint, ...]:
        assert group == ENTRY_POINT_GROUP
        return entries

    monkeypatch.setattr("matr1x.analyzer.loaders.entry_points", fake_entry_points)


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


def test_discovered_loaders(monkeypatch: pytest.MonkeyPatch):
    """Discover custom loaders and keep registration order."""
    patch_entry_points(
        monkeypatch,
        (FakeEntryPoint("csv", CsvLoader), FakeEntryPoint("other", OtherCsvLoader)),
    )
    discovered = discover_loaders()
    assert [loader.name for loader in discovered] == ["CSV data", "Other CSV data"]
    registry = create_default_registry()
    assert registry.loader_for(Path("sample.csv")).name == "CSV data"
    dataset = registry.load(Path("sample.csv"))
    assert dataset.dataset_id == "sample"
    assert dataset.column_names == ("x",)
    assert "*.csv" in registry.file_dialog_filter()


def test_broken_plugins_are_skipped(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Skip plugins that fail to import or construct."""
    patch_entry_points(
        monkeypatch,
        (
            FakeEntryPoint("csv", CsvLoader),
            BrokenEntryPoint("missing"),
            FakeEntryPoint("broken", BrokenLoader),
        ),
    )
    with caplog.at_level(logging.WARNING, logger="matr1x.analyzer.loaders"):
        discovered = discover_loaders()
    assert [loader.name for loader in discovered] == ["CSV data"]
    messages = [record.getMessage() for record in caplog.records]
    assert any("missing plugin dependency" in message for message in messages)
    assert any("missing dependency" in message for message in messages)


def test_duplicate_plugins_are_skipped(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Skip later plugins that reuse a loader name."""
    patch_entry_points(
        monkeypatch,
        (FakeEntryPoint("csv", CsvLoader), FakeEntryPoint("csv-2", CsvLoader)),
    )
    with caplog.at_level(logging.WARNING, logger="matr1x.analyzer.loaders"):
        discovered = discover_loaders()
    assert [loader.name for loader in discovered] == ["CSV data"]
    assert any("duplicate loader" in record.getMessage() for record in caplog.records)


def test_matrix_entry_point(data_dir: Path):
    """Publish the built-in matrix loader as a package entry point."""
    names = {entry.name for entry in entry_points(group=ENTRY_POINT_GROUP)}
    assert "matrix" in names
    dataset = create_default_registry().load(data_dir / "random_test.ma8")
    assert dataset.dataset_id == "random_test"
