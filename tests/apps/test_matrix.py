# This file is part of a software collection for data aquisition (matr1x).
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
"""
Matrix test module.

This module contains tests for the matrix data acquisition software.
"""

import sys
import time
from pathlib import Path

import polars as pl
import pytest

import matr1x.core.eval
import matr1x.core.util
from matr1x.apps import cli as matrix_cli
from matr1x.core.config import output_extension
from matr1x.core.execthread import ExecThread, matrix_script_process
from matr1x.core.models import ExecutionLines, MeasurementData


def run_matrix(monkeypatch, *args: str) -> int:
    """Run the matrix CLI in-process and return its exit code."""
    monkeypatch.setattr(sys, "argv", ["matrix", *args])
    with pytest.raises(SystemExit) as exc:
        matrix_cli.main()
    return int(exc.value.code or 0)


def test_matrix_dummy(input_dir: Path, tmp_path: Path, monkeypatch):
    """
    Test basic matrix functionality with dummy sweep data.

    Tests running matrix with a simple dummy sweep input file and verifies
    the output data file format and contents.

    Asserts
    -------
    return code is 0
    exactly one new file is created
    output has 6 data columns
    dataset has shape (9,)
    """
    inputfile = input_dir / "sys_dummy_sweep_all.sw8"
    outputfile = tmp_path / f"{inputfile.stem}{output_extension}"
    # headless urwid screen, see UrwidMeasurement.prepare
    monkeypatch.setenv("CI", "true")
    ret = run_matrix(monkeypatch, "-i", str(inputfile), "-o", str(outputfile))
    assert ret == 0
    # find created datafile
    files = list(tmp_path.glob(inputfile.stem + "*"))
    assert len(files) == 1
    # check file contains data
    datafile = files.pop()
    h, d = matr1x.core.eval.loadmatrix(datafile, to_polars=True)
    assert len(h["columns"]) == 6  # check number of data columns
    # Note that one point is not recorded in the datafile
    assert isinstance(d, pl.DataFrame), f"Expected pl.DataFrame, got {type(d)}"
    assert d.shape == (9, 6)  # check shape of dataset


def test_matrix_dummy_merged(input_dir: Path, tmp_path: Path, monkeypatch):
    """
    Test matrix functionality with merged dummy data.

    Tests running matrix with merged dummy data input and verifies the
    output data file format and contents.

    Asserts
    -------
    return code is 0
    at least one output file exists
    output has 10 data columns
    dataset has shape (11,)
    """
    inputfile = input_dir / "sys_dummy_merged.sw8"
    outputfile = tmp_path / f"test_merged{output_extension}"
    ret = run_matrix(monkeypatch, "-i", str(inputfile), "-o", str(outputfile), "--plain")
    assert ret == 0
    # open latest datafile and check data shape
    files = sorted(
        tmp_path.glob(f"test_merged*{output_extension}"), key=lambda p: p.stat().st_mtime
    )
    assert len(files) >= 1
    h, d = matr1x.core.eval.loadmatrix(files[-1], to_polars=True)
    assert len(h["columns"]) == 10  # check number of data columns
    assert isinstance(d, pl.DataFrame), f"Expected pl.DataFrame, got {type(d)}"
    assert d.shape == (11, 10)  # check shape of dataset


def test_matrix_dummy_hdf5(input_dir: Path, tmp_path: Path, monkeypatch):
    """
    Test matrix functionality with HDF5 dummy data.

    Tests running matrix with HDF5 format dummy data input and verifies the
    output data file format and contents, including various dataset
    shapes.

    Asserts
    -------
    return code is 0
    at least one output file exists
    output has 8 data columns
    datasets have expected shapes for flat, 1D, 2D arrays
    """
    inputfile = input_dir / "sys_dummy_hdf5_sweep.sw8"
    outputfile = tmp_path / f"test_hdf5.h5{output_extension}"
    ret = run_matrix(monkeypatch, "-i", str(inputfile), "-o", str(outputfile), "--plain")
    assert ret == 0
    # open latest datafile and check data shape
    files = sorted(tmp_path.glob(f"test_hdf5*{output_extension}"), key=lambda p: p.stat().st_mtime)
    assert len(files) >= 1
    h, d = matr1x.core.eval.loadmatrix(files[-1])
    assert len(h["columns"]) == 8  # check number of data columns
    assert d["devhdfp4_flat"].shape == (10 * 4,)  # check shape of dataset
    assert d["devhdfp4_1d"].shape == (10, 4)  # check shape of dataset
    assert d["devhdfp4_2d"].shape == (10, 2, 2)  # check shape of dataset
    assert d["rand2d_1"].shape == (10, 4, 4)  # check shape of dataset
    assert d["rand2d_2"].shape == (10, 4, 4)  # check shape of dataset
    assert d["timeUTC"].shape == (10,)  # check shape of dataset


def test_matrix_script_dummy_merged(input_dir: Path, tmp_path: Path, monkeypatch):
    """
    Test matrix script functionality with merged dummy data.

    Tests running a matrix script with merged dummy data. Generates script,
    processes it, and verifies output data format and contents.

    Asserts
    -------
    script process completes without error
    at least one output file exists
    output has 10 data columns
    dataset has shape (22, 10)
    """
    # generates a test script in the same fashion as done by
    # matrix_script, code is partially duplicated but should not require
    # changes except for bugfixes
    inputfile = input_dir / "test.matrix"
    with inputfile.open() as f:
        user_script = f.read()
    script_file = tmp_path / "generated.matrix"
    script_file.write_text("".join(matr1x.core.util.generate_script(user_script)))
    monkeypatch.chdir(tmp_path)
    matrix_script_process(
        str(script_file), {}, "", None, ["system_dummy_feature", "system_dummy_meas"]
    )
    files = list(tmp_path.glob(f"epische_messdatei*{output_extension}"))
    assert len(files) >= 1
    h, d = matr1x.core.eval.loadmatrix(files[-1], to_polars=True)
    assert len(h["columns"]) == 10
    assert isinstance(d, pl.DataFrame), f"Expected pl.DataFrame, got {type(d)}"
    assert d.shape == (22, 10)


def test_matrix_script_dot_access(input_dir: Path, tmp_path: Path, monkeypatch):
    """
    Test class-variable parameter access in a matrix script.

    Asserts
    -------
    script process completes without error
    exactly one output file exists
    descriptor assignments are written as setpoints
    """
    inputfile = input_dir / "script_dot_access.matrix"
    user_script = inputfile.read_text()
    script_file = tmp_path / "dot_access_generated.matrix"
    script_file.write_text("".join(matr1x.core.util.generate_script(user_script)))
    monkeypatch.chdir(tmp_path)
    matrix_script_process(
        str(script_file), {}, "", None, ["system_dummy_feature", "system_dummy_meas"]
    )
    files = list(tmp_path.glob(f"dot_access*{output_extension}"))
    assert len(files) == 1
    h, d = matr1x.core.eval.loadmatrix(files[0], to_polars=True)
    columns = h["columns"]
    assert isinstance(d, pl.DataFrame), f"Expected pl.DataFrame, got {type(d)}"
    assert d.shape == (2, len(columns))
    assert d["dev1 p2"].to_list() == [1.0, 2.0]
    assert d["dev1 p3a"].to_list() == [1.0, 2.0]
    assert d["dev1 p3b"].to_list() == [11.0, 12.0]


def test_empty_script(tmp_path: Path, monkeypatch):
    """
    Test running an empty matrix script.

    Tests that an empty script can be processed without errors.

    Asserts
    -------
    script process completes without error
    """
    script_file = tmp_path / "empty.matrix"
    script_file.write_text("")
    monkeypatch.chdir(tmp_path)
    matrix_script_process(str(script_file), {}, "", None, [])


@pytest.mark.parametrize(
    ("user_script", "expected_lines"),
    [
        (
            'for i in range(2):\n    set_value("timeUTC", 0.001)\n    wait(0.001)\n',
            [2, 3, 2, 3],
        ),
        (
            'def set_time():\n    set_value("timeUTC", 0.001)\n\nset_time()\n',
            [2],
        ),
    ],
)
def test_matrix_script_reports_only_user_line_numbers(user_script, expected_lines, monkeypatch):
    """Keep the nearest user line highlighted during external work."""
    script = matr1x.core.util.generate_script(user_script)
    thread = ExecThread(script, {}, "", None, [])
    generated_lines: list[int] = []

    def collect_line_numbers(data: MeasurementData) -> None:
        if isinstance(data, ExecutionLines):
            generated_lines.append(data.lines[0])

    with monkeypatch.context() as patch:
        patch.setattr(thread, "report", collect_line_numbers)
        # Record the original process-wide function so the context restores it
        # after the generated script decorates time.sleep.
        patch.setattr(time, "sleep", time.sleep)
        thread.run()

    offset = matr1x.core.util.get_script_prefix_offset()
    reported_lines = [line - offset for line in generated_lines]
    distinct_lines = [
        line
        for index, line in enumerate(reported_lines)
        if index == 0 or line != reported_lines[index - 1]
    ]

    assert distinct_lines == expected_lines
    assert all(1 <= line <= len(user_script.splitlines()) for line in reported_lines)
