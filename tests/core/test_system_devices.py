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
"""Tests for declarative device descriptors and lazy resolution."""

from __future__ import annotations

from typing import Any, ClassVar

import pytest

from matr1x.core.system import (
    Device,
    MergedSystem,
    Parameter,
    ReadOnlyParameter,
    StatefulSystem,
    System,
)


class Driver:
    """Record construction arguments for descriptor tests."""

    instances: ClassVar[list[Driver]] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs
        type(self).instances.append(self)


@pytest.fixture(autouse=True)
def reset_driver_log() -> None:
    """Keep the construction log isolated per test."""
    Driver.instances.clear()


def test_declaration_does_not_construct_driver():
    """Class definition, import, and construction leave the driver untouched."""

    class Declared(System):
        dev: Device[Driver] = Device(Driver, args=("address",))

    assert Driver.instances == []
    assert isinstance(Declared.dev, Device)
    system = Declared()
    assert Driver.instances == []
    assert type(system).dev is Declared.dev


def test_smu_pattern_shares_one_key_and_excludes_modes():
    """A shared device key in exclusive states cannot be merged."""

    class SmuFamily(StatefulSystem):
        states = ("voltage", "current")

    class SmuVoltage(SmuFamily, state="voltage"):
        smu: Device[Driver] = Device(Driver, args=("smu",))
        voltage: Parameter[float] = Parameter(
            unit="V", setter="write_voltage", getter="read_voltage"
        )

    class SmuCurrent(SmuFamily, state="current"):
        smu: Device[Driver] = Device(Driver, args=("smu",))
        current: ReadOnlyParameter[float] = ReadOnlyParameter(unit="A", getter="read_current")

    voltage = SmuVoltage("voltage")
    current = SmuCurrent("current")
    assert list(voltage.devs) == ["smu"]
    assert list(current.devs) == ["smu"]

    with pytest.raises(ValueError, match="share exclusion group"):
        MergedSystem([voltage, current])
