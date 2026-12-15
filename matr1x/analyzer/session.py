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
"""Provide the headless analysis session API."""

from collections.abc import Callable, Mapping
from dataclasses import replace
from functools import wraps
from pathlib import Path
from types import MappingProxyType
from typing import Concatenate, ParamSpec, Protocol, TypeVar, cast

from matr1x.analyzer.journal import ActionRecord, ActionValue, Journal
from matr1x.analyzer.loaders import LoaderRegistry, create_default_registry
from matr1x.analyzer.model import ColumnInfo, Dataset

__all__ = ["AnalysisSession", "recorded"]

_P = ParamSpec("_P")
_ReturnT = TypeVar("_ReturnT")


class _Recordable(Protocol):
    """Describe the session state used by the recording decorator."""

    recording: bool
    journal: Journal

    def notify(self) -> None:
        """Notify observers that the session state changed."""
        ...


_SessionT = TypeVar("_SessionT", bound=_Recordable)


def recorded(
    method: Callable[Concatenate[_SessionT, _P], _ReturnT],
) -> Callable[Concatenate[_SessionT, _P], _ReturnT]:
    """Record a state-changing session call and notify observers."""

    @wraps(method)
    def wrapper(self: _SessionT, *args: _P.args, **kwargs: _P.kwargs) -> _ReturnT:
        result = method(self, *args, **kwargs)
        if self.recording:
            name = str(getattr(method, "__name__", "call"))
            self.journal.append(
                ActionRecord(
                    name,
                    cast(tuple[ActionValue, ...], args),
                    cast(Mapping[str, ActionValue], kwargs),
                )
            )
        self.notify()
        return result

    return wrapper


class AnalysisSession:
    """Manage loaded datasets and a journal of state-changing calls.

    Parameters
    ----------
    record : bool, optional
        Record state-changing calls in the journal.
    registry : LoaderRegistry, optional
        Loader registry to use; the discovered loaders by default.
    """

    def __init__(
        self,
        *,
        record: bool = True,
        registry: LoaderRegistry | None = None,
    ) -> None:
        """Create an empty analysis session."""
        self.recording = record
        self.registry = registry if registry is not None else create_default_registry()
        self.journal = Journal()
        self.changed: list[Callable[[], None]] = []
        self._datasets: dict[str, Dataset] = {}

    @property
    def datasets(self) -> Mapping[str, Dataset]:
        """Return the open datasets by id."""
        return MappingProxyType(self._datasets)

    def dataset(self, dataset_id: str) -> Dataset:
        """
        Return one open dataset.

        Parameters
        ----------
        dataset_id : str
            The id returned by `load`.

        Raises
        ------
        KeyError
            If the dataset is not open.
        """
        try:
            return self._datasets[dataset_id]
        except KeyError:
            available = ", ".join(self._datasets) or "none"
            raise KeyError(f"dataset {dataset_id!r} is not open; available: {available}") from None

    def columns(self, dataset_id: str) -> tuple[ColumnInfo, ...]:
        """
        Return the columns of an open dataset.

        Parameters
        ----------
        dataset_id : str
            The id returned by `load`.
        """
        return self.dataset(dataset_id).columns

    def notify(self) -> None:
        """Notify all session observers that the state changed."""
        for callback in tuple(self.changed):
            callback()

    def _unique_dataset_id(self, proposal: str) -> str:
        """Return a dataset id that does not collide with an open one."""
        if proposal not in self._datasets:
            return proposal
        index = 2
        while f"{proposal}-{index}" in self._datasets:
            index += 1
        return f"{proposal}-{index}"

    @recorded
    def load(self, path: str | Path, loader: str | None = None) -> str:
        """
        Load a file and return its dataset id.

        Parameters
        ----------
        path : str or Path
            The file to load.
        loader : str, optional
            Registered loader name; selected from the file name by
            default.

        Raises
        ------
        ValueError
            If the named loader is not registered.
        """
        path = Path(path)
        if loader is None:
            selected = self.registry.loader_for(path)
        else:
            matches = [
                candidate for candidate in self.registry.loaders if candidate.name == loader
            ]
            if not matches:
                available = ", ".join(candidate.name for candidate in self.registry.loaders)
                raise ValueError(f"loader {loader!r} is not registered; available: {available}")
            selected = matches[0]
        dataset = selected.load(path)
        dataset_id = self._unique_dataset_id(dataset.dataset_id)
        if dataset_id != dataset.dataset_id:
            dataset = replace(dataset, dataset_id=dataset_id)
        self._datasets[dataset_id] = dataset
        return dataset_id

    @recorded
    def close_dataset(self, dataset_id: str) -> None:
        """
        Close an open dataset.

        Parameters
        ----------
        dataset_id : str
            The id returned by `load`.

        Raises
        ------
        KeyError
            If the dataset is not open.
        """
        self.dataset(dataset_id)
        del self._datasets[dataset_id]
