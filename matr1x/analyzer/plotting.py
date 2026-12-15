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
"""Render figure specifications to matplotlib figures."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias

import numpy as np
from cycler import cycler
from matplotlib import rc_context
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d import Axes3D

from matr1x.analyzer.model import Dataset

__all__ = [
    "HOUSE_STYLE",
    "AxesSpec",
    "FigureSpec",
    "MapKind",
    "TraceKind",
    "TraceSpec",
    "XYKind",
    "render",
]

XYKind: TypeAlias = Literal["line", "scatter"]
MapKind: TypeAlias = Literal["heatmap", "surface", "wireframe", "scatter3d"]
TraceKind: TypeAlias = XYKind | MapKind

_XY_KINDS = frozenset({"line", "scatter"})
_MAP_KINDS = frozenset({"heatmap", "surface", "wireframe", "scatter3d"})
_3D_KINDS = frozenset({"surface", "wireframe", "scatter3d"})

_TEXTSIZE = 10
_TICKSIZE = 3
_FW = 300
_FH = 200
_LABELPAD = 4

HOUSE_STYLE: dict[Any, Any] = {
    "figure.figsize": (_FW / 72, _FH / 72),
    "axes.titlesize": _TEXTSIZE,
    "axes.labelsize": _TEXTSIZE,
    "xtick.labelsize": _TEXTSIZE,
    "xtick.major.size": _TICKSIZE,
    "ytick.labelsize": _TEXTSIZE,
    "ytick.major.size": _TICKSIZE,
    "legend.fontsize": _TEXTSIZE,
    "font.size": _TEXTSIZE,
    "axes.ymargin": 0.1,
    "legend.handlelength": 1,
    "legend.columnspacing": 0.5,
    "legend.labelspacing": 0.25,
    "legend.handletextpad": 0.5,
    "legend.frameon": False,
    "lines.markersize": 4,
    "lines.linewidth": 1.5,
    "markers.fillstyle": "none",
    "lines.markeredgewidth": 0.75,
    "errorbar.capsize": 3,
    "axes.formatter.useoffset": False,
    "axes.linewidth": 1,
    "axes.labelpad": _LABELPAD,
    "axes.prop_cycle": cycler(
        color=["#3f3f3f", "#9b193f", "#066682", "#70068a", "#d17f02", "#017d7d", "#d13102"],
    ),
    "figure.subplot.left": 45 / _FW,
    "figure.subplot.right": (_FW - 10) / _FW,
    "figure.subplot.bottom": 30 / _FH,
    "figure.subplot.top": (_FH - 10) / _FH,
    "ytick.right": False,
    "xtick.top": False,
    "ytick.direction": "out",
    "xtick.direction": "out",
    "savefig.format": "png",
    "savefig.dpi": 216,
}


@dataclass(frozen=True, slots=True)
class TraceSpec:
    """Describe one plotted trace and the dataset columns it uses."""

    dataset: str
    x: str
    y: str
    z: str | None = None
    kind: TraceKind = "line"
    axes: int = 0
    label: str | None = None


@dataclass(frozen=True, slots=True)
class AxesSpec:
    """Describe labels, scales and limits of one subplot."""

    xlabel: str = ""
    ylabel: str = ""
    title: str = ""
    xlog: bool = False
    ylog: bool = False
    xlim: tuple[float, float] | None = None
    ylim: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class FigureSpec:
    """Describe the traces and subplots of one figure."""

    traces: tuple[TraceSpec, ...] = ()
    axes: tuple[AxesSpec, ...] = (AxesSpec(),)


def _label(dataset: Dataset, column: str) -> str:
    """Return a column label, including its unit when known."""
    unit = dataset.units.get(column, "")
    return f"{column} ({unit})" if unit else column


def _layout(count: int) -> tuple[int, int]:
    """Return the row and column count for a given subplot count."""
    columns = min(count, 2)
    return (count + columns - 1) // columns, columns


def _dataset(datasets: Mapping[str, Dataset], trace: TraceSpec) -> Dataset:
    """Return the dataset of a trace or raise a helpful `KeyError`."""
    try:
        return datasets[trace.dataset]
    except KeyError:
        available = ", ".join(datasets) or "none"
        raise KeyError(
            f"dataset {trace.dataset!r} is not loaded; available: {available}"
        ) from None


def _z_values(values: tuple[tuple[float | None, ...], ...]) -> np.ndarray:
    """Convert a grid with missing points to a floating-point array."""
    rows = [[np.nan if value is None else value for value in row] for row in values]
    return np.asarray(rows, dtype=float)


def _render_xy(axis: Axes, trace: TraceSpec, dataset: Dataset) -> None:
    """Render a line or scatter trace on one axes."""
    x_values = dataset.column(trace.x).to_numpy()
    y_values = dataset.column(trace.y).to_numpy()
    label = trace.label if trace.label is not None else f"{trace.dataset}: {trace.y}"
    if trace.kind == "line":
        axis.plot(x_values, y_values, label=label)
    else:
        axis.scatter(x_values, y_values, label=label)


def _render_map(axis: Axes, trace: TraceSpec, dataset: Dataset, figure: Figure) -> None:
    """Render a heatmap or 3D trace on one axes."""
    if trace.z is None:
        raise ValueError(f"trace of kind {trace.kind!r} needs a z column")
    if trace.kind == "scatter3d":
        if not isinstance(axis, Axes3D):
            raise TypeError("a scatter3d trace needs a 3D axes")
        x_values = dataset.column(trace.x).to_numpy()
        y_values = dataset.column(trace.y).to_numpy()
        z_values = dataset.column(trace.z).to_numpy()
        axis.scatter(x_values, y_values, z_values)
        return
    grid = dataset.to_grid(trace.x, trace.y, trace.z)
    x_values, y_values = np.meshgrid(grid.x, grid.y)
    z_values = _z_values(grid.z)
    if trace.kind == "heatmap":
        mesh = axis.pcolormesh(x_values, y_values, z_values, shading="auto")
        figure.colorbar(mesh, ax=axis, label=_label(dataset, trace.z))
        return
    if not isinstance(axis, Axes3D):
        raise TypeError(f"a {trace.kind} trace needs a 3D axes")
    if trace.kind == "surface":
        axis.plot_surface(x_values, y_values, z_values)
    else:
        axis.plot_wireframe(x_values, y_values, z_values)


def _default_labels(
    traces: tuple[TraceSpec, ...],
    datasets: Mapping[str, Dataset],
) -> tuple[str, str, str]:
    """Return the labels derived from the first trace of an axes."""
    if not traces:
        return "", "", ""
    trace = traces[0]
    dataset = _dataset(datasets, trace)
    z_label = _label(dataset, trace.z) if trace.z is not None else ""
    return _label(dataset, trace.x), _label(dataset, trace.y), z_label


def render(spec: FigureSpec, datasets: Mapping[str, Dataset]) -> Figure:
    """
    Render a figure specification with matplotlib.

    Parameters
    ----------
    spec : FigureSpec
        Traces and per-subplot labels, scales and limits.
    datasets : Mapping of str to Dataset
        The datasets referenced by the traces.

    Returns
    -------
    matplotlib.figure.Figure
        The rendered figure, independent of any plotting backend.

    Raises
    ------
    KeyError
        If a trace references a dataset that is not supplied.
    ValueError
        If a trace kind is unknown or its axes index is negative.
    """
    counts = [len(spec.axes)]
    for trace in spec.traces:
        if trace.axes < 0:
            raise ValueError(f"axes index must not be negative: {trace.axes}")
        if trace.kind not in _XY_KINDS and trace.kind not in _MAP_KINDS:
            raise ValueError(f"unknown trace kind: {trace.kind!r}")
        counts.append(trace.axes + 1)
    count = max(1, max(counts))
    rows, columns = _layout(count)
    grouped: list[list[TraceSpec]] = [[] for _ in range(count)]
    for trace in spec.traces:
        grouped[trace.axes].append(trace)
    axes_specs = spec.axes + (AxesSpec(),) * (count - len(spec.axes))

    with rc_context(HOUSE_STYLE):
        figure = Figure()
        axes: list[Axes] = []
        for index in range(count):
            traces = grouped[index]
            is_3d = any(trace.kind in _3D_KINDS for trace in traces)
            kwargs = {"projection": "3d"} if is_3d else {}
            axes.append(figure.add_subplot(rows, columns, index + 1, **kwargs))
        for index, axis in enumerate(axes):
            traces = tuple(grouped[index])
            for trace in traces:
                dataset = _dataset(datasets, trace)
                if trace.kind in _XY_KINDS:
                    _render_xy(axis, trace, dataset)
                else:
                    _render_map(axis, trace, dataset, figure)
            x_label, y_label, z_label = _default_labels(traces, datasets)
            axes_spec = axes_specs[index]
            axis.set_xlabel(axes_spec.xlabel or x_label)
            axis.set_ylabel(axes_spec.ylabel or y_label)
            if z_label and isinstance(axis, Axes3D):
                axis.set_zlabel(z_label)
            if axes_spec.title:
                axis.set_title(axes_spec.title)
            if axes_spec.xlog:
                axis.set_xscale("log")
            if axes_spec.ylog:
                axis.set_yscale("log")
            if axes_spec.xlim is not None:
                axis.set_xlim(*axes_spec.xlim)
            if axes_spec.ylim is not None:
                axis.set_ylim(*axes_spec.ylim)
            if any(trace.kind in _XY_KINDS for trace in traces):
                axis.legend()
        return figure
