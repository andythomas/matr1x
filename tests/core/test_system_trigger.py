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
"""Tests for the intrinsic trigger handling of parameter reads."""

from __future__ import annotations

from pathlib import Path

from matr1x.core.system import MergedSystem, Parameter, ReadOnlyParameter, System


class TriggerDemoSystem(System):
    """Provide a triggerable parameter without devices for unit tests."""

    voltage: Parameter[float] = Parameter(
        unit="V", setter="write_voltage", getter="read_voltage", trigger="fire"
    )
    label: ReadOnlyParameter[str] = ReadOnlyParameter(getter="read_label")

    def __init__(self):
        """Initialize counters used by the fake device functions."""
        super().__init__()
        self.triggers = 0
        self.reads = 0
        self.voltage_value = 0.0

    def write_voltage(self, value: float) -> None:
        """Store a voltage value."""
        self.voltage_value = value

    def read_voltage(self) -> float:
        """Read the stored voltage value."""
        self.reads += 1
        return self.voltage_value

    def fire(self) -> None:
        """Count a trigger."""
        self.triggers += 1

    def read_label(self) -> str:
        """Return a constant label."""
        return "demo"


class FirstSystem(TriggerDemoSystem):
    """First subsystem of a merged pair."""


class SecondSystem(TriggerDemoSystem):
    """Second subsystem of a merged pair."""


def test_read_triggers_before_getter():
    """A read of a triggerable parameter fires its trigger first."""
    system = TriggerDemoSystem()
    system.opened = True

    assert system.voltage == 0.0
    assert system.triggers == 1
    assert system.reads == 1


def test_repeated_reads_trigger_again():
    """Each read consumes the triggered result, so it triggers again."""
    system = TriggerDemoSystem()
    system.opened = True

    _ = system.voltage
    _ = system.voltage
    assert system.triggers == 2
    assert system.reads == 2


def test_explicit_trigger_is_not_repeated_by_read():
    """A read after an explicit trigger does not trigger a second time."""
    system = TriggerDemoSystem()
    system.opened = True

    system.voltage = 5.0
    system.trigger()
    assert system.triggers == 1

    value = system.read_value("voltage")
    assert value == 5.0
    assert system.triggers == 1
    assert system.reads == 1


def test_set_marks_trigger_needed_again():
    """A new setpoint requires a fresh trigger before the next read."""
    system = TriggerDemoSystem()
    system.opened = True

    system.voltage = 5.0
    system.trigger()
    _ = system.read_value("voltage")
    assert system.triggers == 1

    system.voltage = 7.0
    _ = system.read_value("voltage")
    assert system.triggers == 2
    assert system.reads == 2


def test_read_without_trigger_is_untouched():
    """Parameters without a trigger are read without triggering."""
    system = TriggerDemoSystem()
    system.opened = True

    assert system.label == "demo"
    assert system.triggers == 0


def test_measurement_point_does_not_double_trigger(tmp_path: Path):
    """trigger() followed by take_measurement_point triggers once only."""
    system = TriggerDemoSystem()
    system.opened = True

    system.voltage = 5.0
    system.trigger()
    assert system.triggers == 1

    values = system.take_measurement_point(tmp_path / "data.ma8")
    assert values == [5.0, "demo"]
    assert system.triggers == 1
    assert system.reads == 1


def test_merged_read_triggers_owning_subsystem():
    """A merged read fires the owning subsystem's trigger exactly once."""
    first = FirstSystem()
    second = SecondSystem()
    first.opened = True
    second.opened = True
    merged = MergedSystem([first, second])

    value = merged.read_value("voltage")
    assert value == 0.0
    assert first.triggers == 1
    assert first.reads == 1
    assert second.triggers == 0
    assert second.reads == 0


def test_merged_measurement_point_does_not_double_trigger(tmp_path: Path):
    """The merged set, trigger, read sequence triggers once per parameter."""
    first = FirstSystem()
    second = SecondSystem()
    first.opened = True
    second.opened = True
    merged = MergedSystem([first, second])

    merged.set_value("voltage", 5.0)
    merged.trigger()
    assert first.triggers == 1

    values = merged.take_measurement_point(tmp_path / "data.ma8")
    assert values[0] == 5.0
    assert first.triggers == 1
    assert first.reads == 1
    assert second.triggers == 0
