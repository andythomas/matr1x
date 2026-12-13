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
"""Tests for class-variable parameter descriptors."""

from __future__ import annotations

import pytest

from matr1x.core.system import Parameter, ReadOnlyParameter, System


class DemoSystem(System):
    """Provide descriptor parameters without devices for unit tests."""

    field: Parameter[list[float]] = Parameter(
        name=["Bx", "By"], unit=["T", "T"], setter="write_field", getter="read_field"
    )
    voltage: Parameter[float] = Parameter(unit="V", setter="write_voltage", getter="read_voltage")
    label: ReadOnlyParameter[str] = ReadOnlyParameter(getter="read_label")

    def __init__(self):
        """Initialize storage used by the descriptor setters and getters."""
        super().__init__()
        self.field_value: list[float] = [0.0, 0.0]
        self.voltage_value = 0.0
        self.reads = 0

    def write_field(self, value: list[float]) -> None:
        """Store a vector field value."""
        self.field_value = value

    def read_field(self) -> list[float]:
        """Read the stored vector field value."""
        return self.field_value

    def write_voltage(self, value: float) -> None:
        """Store a voltage value."""
        self.voltage_value = value

    def read_voltage(self) -> float:
        """Read the stored voltage value."""
        self.reads += 1
        return self.voltage_value

    def read_label(self) -> str:
        """Return a constant label."""
        return "demo"


def test_descriptor_reads_and_writes_through_getter_and_setter():
    """Reading performs a device access and writing uses set_value routing."""
    system = DemoSystem()
    with pytest.raises(RuntimeError, match="open"):
        _ = system.voltage

    system.opened = True
    assert system.voltage == 0.0
    assert system.reads == 1

    system.voltage = 2.5
    assert system.voltage_value == 2.5
    assert system.voltage == 2.5
    assert system.reads == 2

    system.field = [1.0, 2.0]
    assert system.field == [1.0, 2.0]

    assert system.label == "demo"
    with pytest.raises(AttributeError, match="read-only"):
        setattr(system, "label", "other")  # noqa: B010
