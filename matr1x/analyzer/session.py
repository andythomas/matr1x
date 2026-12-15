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

from matplotlib.figure import Figure

from matr1x.analyzer.journal import ActionRecord, ActionValue, Journal
from matr1x.analyzer.loaders import LoaderRegistry, create_default_registry
from matr1x.analyzer.model import ColumnInfo, Dataset
from matr1x.analyzer.plotting import (
    AxesSpec,
    FigureSpec,
    MapKind,
    TraceSpec,
    XYKind,
    render,
)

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
        self.figure_spec = FigureSpec()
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

    def _axes_spec(self, axes: int) -> AxesSpec:
        """Return one axes specification, defaulting to an empty one."""
        if axes < 0:
            raise ValueError(f"axes index must not be negative: {axes}")
        if axes < len(self.figure_spec.axes):
            return self.figure_spec.axes[axes]
        return AxesSpec()

    def _axes_with(self, axes: int) -> tuple[AxesSpec, ...]:
        """Return the axes specifications extended through an index."""
        if axes < 0:
            raise ValueError(f"axes index must not be negative: {axes}")
        missing = axes + 1 - len(self.figure_spec.axes)
        if missing <= 0:
            return self.figure_spec.axes
        return self.figure_spec.axes + (AxesSpec(),) * missing

    def _set_axes_spec(self, axes: int, axes_spec: AxesSpec) -> None:
        """Replace one axes specification and extend the subplot grid."""
        specs = list(self._axes_with(axes))
        specs[axes] = axes_spec
        self.figure_spec = replace(self.figure_spec, axes=tuple(specs))

    def _add_trace(self, trace: TraceSpec) -> None:
        """Append a trace and extend the subplot grid if needed."""
        axes = self._axes_with(trace.axes)
        self.figure_spec = replace(
            self.figure_spec,
            traces=(*self.figure_spec.traces, trace),
            axes=axes,
        )

    @recorded
    def plot_xy(
        self,
        dataset: str,
        x: str,
        y: str,
        *,
        axes: int = 0,
        kind: XYKind = "line",
        label: str | None = None,
    ) -> None:
        """
        Add an x/y line or scatter trace to the figure.

        Parameters
        ----------
        dataset : str
            The id returned by `load`.
        x, y : str
            Column names for the horizontal and vertical axes.
        axes : int, optional
            Subplot index; additional subplots are added as needed.
        kind : {"line", "scatter"}, optional
            Draw connected points or markers.
        label : str, optional
            Legend label; includes the dataset id by default.

        Raises
        ------
        KeyError
            If the dataset or a column is not available.
        ValueError
            If the subplot index is negative.
        """
        data = self.dataset(dataset)
        if kind not in ("line", "scatter"):
            raise ValueError(f"unknown xy kind: {kind!r}")
        data.column(x)
        data.column(y)
        self._add_trace(TraceSpec(dataset, x, y, kind=kind, axes=axes, label=label))

    @recorded
    def plot_map(
        self,
        dataset: str,
        x: str,
        y: str,
        z: str,
        *,
        axes: int = 0,
        kind: MapKind = "heatmap",
        label: str | None = None,
    ) -> None:
        """
        Add a heatmap or 3D trace from long-format data.

        Parameters
        ----------
        dataset : str
            The id returned by `load`.
        x, y, z : str
            Column names of the two coordinates and the value.
        axes : int, optional
            Subplot index; additional subplots are added as needed.
        kind : {"heatmap", "surface", "wireframe", "scatter3d"}, optional
            Render the data as a heatmap or a 3D representation.
        label : str, optional
            Trace label.

        Raises
        ------
        KeyError
            If the dataset or a column is not available.
        ValueError
            If the subplot index is negative, the kind is unknown, or
            more than one value exists per coordinate.
        """
        data = self.dataset(dataset)
        if kind not in ("heatmap", "surface", "wireframe", "scatter3d"):
            raise ValueError(f"unknown map kind: {kind!r}")
        data.to_grid(x, y, z)
        self._add_trace(TraceSpec(dataset, x, y, z, kind, axes, label))

    @recorded
    def clear_figure(self) -> None:
        """Remove all traces and reset the figure specification."""
        self.figure_spec = FigureSpec()

    @recorded
    def set_labels(
        self,
        *,
        xlabel: str | None = None,
        ylabel: str | None = None,
        title: str | None = None,
        axes: int = 0,
    ) -> None:
        """
        Set labels of one subplot, leaving omitted labels unchanged.

        Parameters
        ----------
        xlabel, ylabel, title : str, optional
            Labels to set; empty strings clear a label.
        axes : int, optional
            Subplot index; additional subplots are added as needed.

        Raises
        ------
        ValueError
            If the subplot index is negative.
        """
        axes_spec = self._axes_spec(axes)
        self._set_axes_spec(
            axes,
            replace(
                axes_spec,
                xlabel=axes_spec.xlabel if xlabel is None else xlabel,
                ylabel=axes_spec.ylabel if ylabel is None else ylabel,
                title=axes_spec.title if title is None else title,
            ),
        )

    @recorded
    def set_scale(
        self,
        *,
        xlog: bool | None = None,
        ylog: bool | None = None,
        axes: int = 0,
    ) -> None:
        """
        Set logarithmic axes of one subplot, leaving omitted axes unchanged.

        Parameters
        ----------
        xlog, ylog : bool, optional
            Whether the respective axis is logarithmic.
        axes : int, optional
            Subplot index; additional subplots are added as needed.

        Raises
        ------
        ValueError
            If the subplot index is negative.
        """
        axes_spec = self._axes_spec(axes)
        self._set_axes_spec(
            axes,
            replace(
                axes_spec,
                xlog=axes_spec.xlog if xlog is None else xlog,
                ylog=axes_spec.ylog if ylog is None else ylog,
            ),
        )

    @recorded
    def set_limits(
        self,
        *,
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        axes: int = 0,
    ) -> None:
        """
        Set axis limits of one subplot, leaving omitted limits unchanged.

        Parameters
        ----------
        xlim, ylim : tuple of float, optional
            Lower and upper limit of the respective axis.
        axes : int, optional
            Subplot index; additional subplots are added as needed.

        Raises
        ------
        ValueError
            If the subplot index is negative.
        """
        axes_spec = self._axes_spec(axes)
        self._set_axes_spec(
            axes,
            replace(
                axes_spec,
                xlim=axes_spec.xlim if xlim is None else xlim,
                ylim=axes_spec.ylim if ylim is None else ylim,
            ),
        )

    def render(self) -> Figure:
        """Render the current figure specification."""
        return render(self.figure_spec, self.datasets)

    def save_figure(self, path: str | Path) -> None:
        """
        Write the current figure to a file.

        Parameters
        ----------
        path : str or Path
            Output file; the format is inferred from its suffix.
        """
        self.render().savefig(path)
