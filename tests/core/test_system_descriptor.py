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

from matr1x.core import script_api
from matr1x.core.error_handling import Success
from matr1x.core.execthread import Status
from matr1x.core.system import MergedSystem, Parameter, ReadOnlyParameter, System
from matr1x.core.system.info import get_system_info
from matr1x.core.util import generate_script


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
        self.reads += 1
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


class OtherSystem(System):
    """Provide a second subsystem for merged-system tests."""

    resistance: Parameter[float] = Parameter(
        unit="Ohm", setter="write_resistance", getter="read_resistance"
    )

    def __init__(self):
        """Initialize the stored resistance."""
        super().__init__()
        self.value = 0.0

    def write_resistance(self, value: float) -> None:
        """Store a resistance value."""
        self.value = value

    def read_resistance(self) -> float:
        """Read the stored resistance value."""
        return self.value


def test_parameters_register_in_definition_order():
    """Class variables register with legacy column names and annotations."""
    system = DemoSystem()

    assert [parameter.attr_name for parameter in system.parameters] == [
        "field",
        "voltage",
        "label",
    ]
    assert system.columns == [["Bx", "By"], "voltage", "label"]
    assert system.units == [["T", "T"], "V", ""]
    assert [parameter.annotation for parameter in system.parameters] == [
        "list[float]",
        "float",
        "str",
    ]
    assert [parameter.settable for parameter in system.parameters] == [True, True, False]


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


def test_read_only_descriptor_rejects_assignment():
    """Read-only parameters remain readable but reject writes."""
    system = DemoSystem()
    system.opened = True

    assert system.label == "demo"
    with pytest.raises(AttributeError, match="read-only"):
        setattr(system, "label", "other")  # noqa: B010


def test_inheritance_and_override_keep_declared_parameters():
    """Subclasses inherit base descriptors and may override one parameter."""

    class Inherited(DemoSystem):
        """Add one parameter to the base declaration."""

        extra: Parameter[float] = Parameter(unit="A", setter="write_extra", getter="read_extra")

        def write_extra(self, value: float) -> None:
            """Store an extra value."""
            self.extra_value = value

        def read_extra(self) -> float:
            """Read the extra value."""
            return getattr(self, "extra_value", 0.0)

    class Override(DemoSystem):
        """Override the inherited voltage declaration."""

        voltage: Parameter[float] = Parameter(
            unit="mV", setter="write_voltage", getter="read_voltage"
        )

    inherited = Inherited()
    assert [parameter.attr_name for parameter in inherited.parameters] == [
        "field",
        "voltage",
        "label",
        "extra",
    ]
    assert inherited.parameters[3].annotation == "float"

    override = Override()
    assert [parameter.attr_name for parameter in override.parameters] == [
        "field",
        "voltage",
        "label",
    ]
    assert override.parameters[1] is Override.voltage
    assert override.parameters[1].annotation == "float"
    assert override.parameters[1].unit == "mV"


def test_legacy_add_param_appends_after_declared_parameters():
    """The add_param compatibility path appends parameters without identifiers."""

    class Mixed(DemoSystem):
        """Mix class-variable and legacy parameter declarations."""

        extra: Parameter[float] = Parameter(unit="A", setter="write_extra", getter="read_extra")

        def __init__(self):
            """Register one legacy parameter after the declared ones."""
            super().__init__()
            self.add_param("legacy", "V", None, "read_label")  # ty: ignore[deprecated]

        def write_extra(self, value: float) -> None:
            """Store an extra value."""
            self.extra_value = value

        def read_extra(self) -> float:
            """Read the extra value."""
            return getattr(self, "extra_value", 0.0)

    system = Mixed()
    assert [parameter.attr_name for parameter in system.parameters] == [
        "field",
        "voltage",
        "label",
        "extra",
        None,
    ]
    assert system.columns[-1] == "legacy"


def test_metadata_collection_does_not_read_devices():
    """Information gathering never triggers parameter getters."""

    class Guarded(System):
        """Fail if metadata collection reads the guarded parameter."""

        guarded: Parameter[float] = Parameter(getter="read_guarded")

        def read_guarded(self) -> float:
            """Raise instead of returning a value."""
            raise AssertionError("metadata collection must not read parameters")

    system = Guarded()
    methods, variables = system.methods_and_variables
    assert methods == []
    assert variables == []
    info = system.grab_information()
    assert info["parameters"]["param_0"]["attr_name"] == "guarded"


def test_descriptor_information_comes_from_subprocess():
    """Subprocess metadata exposes parameter identifiers and annotations."""
    result = get_system_info(["matr1x.systems.system_dummy_feature"])

    assert isinstance(result, Success)
    info = result.value
    assert info.parameters["param_0"].attr_name == "dev1_p3"
    assert info.parameters["param_0"].annotation == "list[float]"
    assert info.parameters["param_1"].attr_name == "dev1_p2"
    assert "dev1_p2: Parameter[float]" in info.stub


def test_merged_system_routes_descriptor_to_owner():
    """Descriptor writes go through the subsystem that owns the parameter."""
    binary = DemoSystem()
    other = OtherSystem()
    merged = MergedSystem([binary, other])

    merged.DemoSystem.voltage = 3.0
    assert binary.voltage_value == 3.0
    assert merged.read_value("voltage") == 3.0

    info = merged.grab_information()
    assert info["parameters"]["param_1"]["accessor"] == "DemoSystem"
    assert info["parameters"]["param_1"]["attr_name"] == "voltage"


def test_descriptor_updates_script_setvalues(monkeypatch):
    """Descriptor assignment updates the script setpoint bookkeeping."""
    monkeypatch.setattr(script_api, "_state", None)
    monkeypatch.setattr(Parameter, "set_observer", None)
    system = MergedSystem([DemoSystem()])
    script = "".join(generate_script("system.DemoSystem.voltage = 1.0\n"))

    script_api.install(
        system,
        lambda *args, **kwargs: None,
        lambda *args, **kwargs: None,
        lambda *args, **kwargs: "",
        Status(),
        script,
        "descriptor.matrix",
    )
    state = script_api._get_state()
    index = system.columns.index("voltage")
    assert state.setvalues[index] is None

    system.DemoSystem.voltage = 1.0
    assert state.setvalues[index] == 1.0
