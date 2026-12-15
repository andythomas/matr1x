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
"""Headless analysis API used by matrix-analyzer."""

from matr1x.analyzer.model import ColumnInfo, Dataset, GridData
from matr1x.analyzer.plotting import AxesSpec, FigureSpec, TraceSpec, render
from matr1x.analyzer.session import AnalysisSession

__all__ = [
    "AnalysisSession",
    "AxesSpec",
    "ColumnInfo",
    "Dataset",
    "FigureSpec",
    "GridData",
    "TraceSpec",
    "render",
]
