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
"""System classes for data acquisition and instrument control."""

from matr1x.core.system.base import (
    ALLOWED_SIGNATURE_TYPES,
    BUILTIN_TYPES,
    ConfigParameter,
    ConfigRef,
    ConfigScheme,
    ConfigValue,
    DcDict,
    Device,
    DeviceRef,
    Parameter,
    ReadOnlyParameter,
    StatefulSystem,
    System,
    T,
)
from matr1x.core.system.info import get_system_capability, get_system_info
from matr1x.core.system.merged import MergedSystem

__all__ = [
    "ALLOWED_SIGNATURE_TYPES",
    "BUILTIN_TYPES",
    "ConfigParameter",
    "ConfigRef",
    "ConfigScheme",
    "ConfigValue",
    "DcDict",
    "Device",
    "DeviceRef",
    "MergedSystem",
    "Parameter",
    "ReadOnlyParameter",
    "StatefulSystem",
    "System",
    "T",
    "get_system_capability",
    "get_system_info",
]
