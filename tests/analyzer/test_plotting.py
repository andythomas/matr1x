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
"""Test figure specifications and rendering."""

import matplotlib

matplotlib.use("Agg")

from pathlib import Path

import polars as pl
import pytest
from mpl_toolkits.mplot3d import Axes3D

from matr1x.analyzer import AnalysisSession
from matr1x.analyzer.model import Dataset
from matr1x.analyzer.plotting import AxesSpec, FigureSpec, TraceSpec, render


def test_plot_xy_overlays_two_datasets(data_dir: Path):
    """Render one trace from each of two loaded files on one axes."""
    session = AnalysisSession()
    first = session.load(data_dir / "random_test.ma8")
    second = session.load(data_dir / "ARMR.ma6")
    session.plot_xy(first, "timeUTC", "dev1 p3a")
    session.plot_xy(second, "timeUTC", "Vnvm03")

    figure = session.render()
    assert len(figure.axes) == 1
    axis = figure.axes[0]
    assert len(axis.lines) == 2
    assert axis.get_xlabel() == "timeUTC (s)"
    assert axis.get_ylabel() == "dev1 p3a (cnta)"
    legend = axis.get_legend()
    assert legend is not None
    legend_labels = [text.get_text() for text in legend.get_texts()]
    assert first in legend_labels[0]
    assert second in legend_labels[1]
    assert [trace.dataset for trace in session.figure_spec.traces] == [first, second]


def test_two_subplots_use_session_state(data_dir: Path):
    """Address labels, scales and limits of separate subplots."""
    session = AnalysisSession()
    first = session.load(data_dir / "random_test.ma8")
    second = session.load(data_dir / "ARMR.ma6")
    session.plot_xy(first, "timeUTC", "dev1 p3a", axes=0)
    session.plot_xy(second, "timeUTC", "Vnvm03", axes=1)
    session.set_labels(xlabel="Time (s)", ylabel="Counts", title="Counts", axes=0)
    session.set_labels(xlabel="Time (s)", ylabel="Voltage", title="Voltage", axes=1)
    session.set_scale(ylog=True, axes=1)
    session.set_limits(xlim=(0.0, 2e9), ylim=(0.0, 1.0), axes=0)

    figure = session.render()
    assert len(figure.axes) == 2
    assert [len(axis.lines) for axis in figure.axes] == [1, 1]
    assert [axis.get_title() for axis in figure.axes] == ["Counts", "Voltage"]
    assert [axis.get_ylabel() for axis in figure.axes] == ["Counts", "Voltage"]
    assert figure.axes[1].get_yscale() == "log"
    assert figure.axes[0].get_xlim() == pytest.approx((0.0, 2e9))
    assert figure.axes[0].get_ylim() == pytest.approx((0.0, 1.0))
    assert [trace.axes for trace in session.figure_spec.traces] == [0, 1]
    assert [record.method for record in session.journal].count("set_labels") == 2
    assert session.journal.records[-1].kwargs == {
        "xlim": (0.0, 2e9),
        "ylim": (0.0, 1.0),
        "axes": 0,
    }


def test_clear_figure_resets_specification(data_dir: Path):
    """Remove traces and subplots when clearing the figure."""
    session = AnalysisSession()
    dataset = session.load(data_dir / "random_test.ma8")
    session.plot_xy(dataset, "timeUTC", "dev1 p3a", axes=1)
    session.clear_figure()

    assert session.figure_spec.traces == ()
    assert session.figure_spec.axes == (AxesSpec(),)
    assert session.journal.records[-1].method == "clear_figure"
    assert len(session.render().axes) == 1


def test_save_figure_writes_pdf_without_recording(data_dir: Path, tmp_path: Path):
    """Write a PDF file without extending the journal or notifying."""
    session = AnalysisSession()
    dataset = session.load(data_dir / "random_test.ma8")
    session.plot_xy(dataset, "timeUTC", "dev1 p3a")
    target = tmp_path / "figure.pdf"
    calls: list[None] = []
    session.changed.append(lambda: calls.append(None))

    session.save_figure(target)

    assert target.read_bytes().startswith(b"%PDF")
    assert calls == []
    assert "save_figure" not in [record.method for record in session.journal]


def test_render_heatmap_and_3d_traces():
    """Render heatmaps and the supported 3D trace kinds."""
    dataset = Dataset(
        "map",
        Path("map.ma8"),
        pl.DataFrame(
            {
                "x": [0.0, 1.0, 0.0, 1.0],
                "y": [0.0, 0.0, 1.0, 1.0],
                "z": [1.0, 2.0, 3.0, 4.0],
            }
        ),
    )
    datasets = {"map": dataset}
    heatmap = render(
        FigureSpec(traces=(TraceSpec("map", "x", "y", z="z", kind="heatmap"),)),
        datasets,
    )
    assert len(heatmap.axes[0].collections) == 1
    assert heatmap.axes[0].get_xlabel() == "x"
    assert len(heatmap.axes) == 2  # the colorbar is a second axes
    assert heatmap.get_figwidth() == pytest.approx(300 / 72)

    for kind in ("surface", "wireframe", "scatter3d"):
        figure = render(
            FigureSpec(traces=(TraceSpec("map", "x", "y", z="z", kind=kind),)),
            datasets,
        )
        axis = figure.axes[0]
        assert isinstance(axis, Axes3D)
        assert axis.name == "3d"
        assert len(axis.collections) == 1
        assert axis.get_zlabel() == "z"


def test_plot_map_validates_and_records(data_dir: Path):
    """Record map traces and reject duplicate or invalid coordinates."""
    session = AnalysisSession()
    dataset = Dataset(
        "map",
        Path("map.ma8"),
        pl.DataFrame(
            {
                "x": [0.0, 1.0, 0.0, 1.0],
                "y": [0.0, 0.0, 1.0, 1.0],
                "z": [1.0, 2.0, 3.0, 4.0],
            }
        ),
    )
    session._datasets["map"] = dataset
    session.plot_map("map", "x", "y", "z", kind="surface")
    assert session.figure_spec.traces == (TraceSpec("map", "x", "y", "z", "surface", 0, None),)
    assert session.journal.records[-1].method == "plot_map"
    assert session.journal.records[-1].kwargs == {"kind": "surface"}

    session._datasets["bad"] = Dataset(
        "bad",
        Path("bad.ma8"),
        pl.DataFrame({"x": [0.0, 0.0], "y": [0.0, 0.0], "z": [1.0, 2.0]}),
    )
    with pytest.raises(ValueError, match="multiple 'z' values"):
        session.plot_map("bad", "x", "y", "z")
    assert len(session.figure_spec.traces) == 1
    assert len(session.journal) == 1


def test_render_rejects_unknown_references():
    """Reject figures that reference missing datasets or subplots."""
    with pytest.raises(KeyError, match="dataset 'missing' is not loaded"):
        render(FigureSpec(traces=(TraceSpec("missing", "x", "y"),)), {})
    dataset = Dataset("map", Path("map.ma8"), pl.DataFrame({"x": [0.0]}))
    with pytest.raises(ValueError, match="axes index must not be negative"):
        render(
            FigureSpec(traces=(TraceSpec("map", "x", "x", "x", "heatmap", -1),)),
            {"map": dataset},
        )
