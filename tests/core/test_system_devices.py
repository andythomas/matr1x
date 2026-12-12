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

from types import MappingProxyType, SimpleNamespace
from typing import Any, ClassVar, cast

import pytest
from pydantic import BaseModel

from matr1x.core import script_api
from matr1x.core.error_handling import Success
from matr1x.core.models import SystemReference
from matr1x.core.system import (
    ConfigRef,
    Device,
    DeviceRef,
    MergedSystem,
    Parameter,
    ReadOnlyParameter,
    StatefulSystem,
    System,
)
from matr1x.core.system.info import get_system_info
from matr1x.devices.dummy import dummy


class Driver:
    """Record construction arguments for descriptor tests."""

    instances: ClassVar[list[Driver]] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs
        self.connection = kwargs.get("connection", args[0] if args else None)
        self.sharedlock = object()
        self.closed = False
        type(self).instances.append(self)

    def close(self) -> None:
        """Mark the fake driver as closed."""
        self.closed = True


class ExplodingDriver:
    """Fail whenever a test accidentally constructs a driver."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise AssertionError("driver must not be constructed during introspection")


class DevConfig(BaseModel):
    """Provide the configuration values referenced by device declarations."""

    address: str = "TCPIP::localhost::10007::SOCKET"
    initial: str = "5"


@pytest.fixture(autouse=True)
def reset_driver_log() -> None:
    """Keep the construction log isolated per test."""
    Driver.instances.clear()


def computed_args(system: System) -> tuple[Any, ...]:
    """Build constructor arguments from the loaded configuration."""
    return (system.config.address,)


def computed_kwargs(system: System) -> dict[str, Any]:
    """Build constructor keyword arguments from the loaded configuration."""
    return {"initial": system.config.initial}


def never_called(system: System) -> tuple[Any, ...]:
    """Fail if introspection resolves a declaration."""
    raise AssertionError("device declarations must not be resolved during introspection")


def test_declaration_does_not_construct_driver():
    """Class definition, import, and construction leave the driver untouched."""

    class Declared(System):
        dev: Device[Driver] = Device(Driver, args=("address",))

    assert Driver.instances == []
    assert isinstance(Declared.dev, Device)
    system = Declared()
    assert Driver.instances == []
    assert type(system).dev is Declared.dev


def test_declaration_seeds_legacy_entries_and_config_params():
    """Declarations seed the legacy entry shape without constructing drivers."""
    address = ConfigRef("address")
    initial = ConfigRef("initial")

    class Declared(System):
        first: Device[Driver] = Device(
            Driver,
            args=(address,),
            kwargs={"initial": initial},
            config_params={"name": "*idn?"},
        )
        second: Device[Driver] = Device(Driver, args=computed_args)

    system = Declared()
    assert list(system.devs) == ["first", "second"]
    assert system.devs["first"][0] is Driver
    assert system.devs["first"][1][0] is address
    assert system.devs["first"][2]["initial"] is initial
    assert system.devs["second"][2] == {}
    assert system._devs_init["first"] is system.devs["first"]
    assert system.system_config_params == {"first": {"name": "*idn?"}}
    assert Driver.instances == []


def test_descriptor_access_requires_an_open_system():
    """Reads raise before open and after the lifecycle restores declarations."""

    class Declared(System):
        dev: Device[Driver] = Device(Driver, args=("address",))

    system = Declared()
    with pytest.raises(RuntimeError, match="open"):
        _ = system.dev

    system.set()
    handle = system.dev
    assert handle is system.devs["dev"]

    system.close()
    assert handle.closed
    assert isinstance(system.devs["dev"], list)
    with pytest.raises(RuntimeError, match="initialized"):
        _ = system.dev

    system.reset()
    with pytest.raises(RuntimeError, match="open"):
        _ = system.dev


def test_class_access_never_returns_a_shared_handle():
    """Class access returns the descriptor while instances stay independent."""

    class Declared(System):
        dev: Device[Driver] = Device(Driver, args=("address",))

    first = Declared()
    second = Declared()
    first.set()
    second.set()

    assert isinstance(Declared.dev, Device)
    assert Declared.dev is not first.devs["dev"]
    assert first.dev is not second.dev
    assert first.dev is first.devs["dev"]
    assert second.dev is second.devs["dev"]
    assert len(Driver.instances) == 2


def test_device_assignment_is_rejected():
    """Scripts cannot replace a device handle by assignment."""

    class Declared(System):
        dev: Device[Driver] = Device(Driver, args=("address",))

    system = Declared()
    with pytest.raises(AttributeError, match="set"):
        system.dev = Driver()


def test_declaration_order_name_override_and_subclass_override():
    """Declarations keep class-body order and honour explicit keys."""

    class Ordered(System):
        second: Device[Driver] = Device(Driver, args=("b",))
        first: Device[Driver] = Device(Driver, args=("a",), name="primary")

    system = Ordered()
    assert list(system.devs) == ["second", "primary"]
    system.set()
    assert [driver.args for driver in Driver.instances] == [("b",), ("a",)]

    class Base(System):
        dev: Device[Driver] = Device(Driver, args=("base",))

    class Derived(Base):
        dev: Device[Driver] = Device(Driver, args=("derived",))

    assert Derived().devs["dev"][1] == ("derived",)

    class Shadowed(Base):
        dev = cast(Any, "not a device")

    assert "dev" not in Shadowed().devs


def test_duplicate_device_keys_are_rejected():
    """Two attribute names may not resolve to the same device key."""
    with pytest.raises(ValueError, match="drive"):

        class Duplicate(System):
            first: Device[Driver] = Device(Driver, name="drive")
            second: Device[Driver] = Device(Driver, name="drive")


def test_declared_and_added_devices_coexist():
    """Declared devices register before later add_dev calls."""

    class Mixed(System):
        declared: Device[Driver] = Device(Driver, args=("declared",))

        def __init__(self) -> None:
            super().__init__()
            self.add_dev("added", Driver, args=("added",))  # ty: ignore[deprecated]

    system = Mixed()
    assert list(system.devs) == ["declared", "added"]
    system.set()
    assert [driver.args for driver in Driver.instances] == [
        ("declared",),
        ("added",),
    ]

    class Collides(System):
        declared: Device[Driver] = Device(Driver)

        def __init__(self) -> None:
            super().__init__()
            self.add_dev("declared", Driver)  # ty: ignore[deprecated]

    with pytest.raises(ValueError, match="declared"):
        Collides()


def test_config_reference_resolves_after_config_loading():
    """ConfigRef reads the loaded configuration during set()."""

    class Configured(System):
        address = ConfigRef("address")
        dev: Device[Driver] = Device(Driver, args=(address,))

        def __init__(self) -> None:
            super().__init__()
            self.config = DevConfig(address="TCPIP::localhost::10008::SOCKET")

    system = Configured()
    assert system.devs["dev"][1][0] is Configured.address
    system.set()
    assert Driver.instances[0].args == ("TCPIP::localhost::10008::SOCKET",)


def test_missing_config_key_names_device_and_key():
    """A missing config attribute fails with a device-aware message."""

    class Missing(System):
        dev: Device[Driver] = Device(Driver, args=(ConfigRef("absent"),))

    with pytest.raises(ValueError, match="dev.*absent"):
        Missing().set()


def test_device_reference_resolves_an_earlier_sibling():
    """DeviceRef reads a driver initialized earlier in declaration order."""

    class Chained(System):
        first: Device[Driver] = Device(Driver, args=("connection",))
        second: Device[Driver] = Device(Driver, args=(DeviceRef("first", "connection"),))

    system = Chained()
    system.set()
    assert Driver.instances[1].args == ("connection",)


def test_forward_and_missing_device_references_fail_clearly():
    """Forward references and missing sibling attributes name the devices."""

    class Forward(System):
        second: Device[Driver] = Device(Driver, args=(DeviceRef("first", "connection"),))
        first: Device[Driver] = Device(Driver, args=("connection",))

    with pytest.raises(ValueError, match="second.*first.*declare"):
        Forward().set()

    class MissingAttr(System):
        first: Device[Driver] = Device(Driver, args=("connection",))
        second: Device[Driver] = Device(Driver, args=(DeviceRef("first", "absent"),))

    with pytest.raises(ValueError, match="second.*absent.*first"):
        MissingAttr().set()


def test_whole_side_callables_run_once_after_config_loading():
    """Both callable sides are invoked once, before the driver constructor."""
    calls: list[tuple[str, int]] = []

    def args(system: System) -> tuple[Any, ...]:
        calls.append(("args", len(Driver.instances)))
        return (system.config.address,)

    def kwargs(system: System) -> dict[str, Any]:
        calls.append(("kwargs", len(Driver.instances)))
        return {"initial": system.config.initial}

    class Computed(System):
        dev: Device[Driver] = Device(Driver, args=args, kwargs=kwargs)

        def __init__(self) -> None:
            super().__init__()
            self.config = DevConfig()

    system = Computed()
    system.set()
    assert calls == [("args", 0), ("kwargs", 0)]
    assert Driver.instances[0].args == (DevConfig().address,)
    assert Driver.instances[0].kwargs == {"initial": DevConfig().initial}


def test_callable_result_is_not_resolved_again():
    """References inside a callable result are passed through verbatim."""

    def returns_reference(system: System) -> tuple[Any, ...]:
        return (ConfigRef("address"),)

    class Computed(System):
        dev: Device[Driver] = Device(Driver, args=returns_reference)

    system = Computed()
    system.set()
    assert isinstance(Driver.instances[0].args[0], ConfigRef)


def test_callable_values_only_resolve_at_the_whole_side():
    """A callable inside an args tuple is a plain constructor value."""
    invoked: list[str] = []

    def plain_value() -> str:
        invoked.append("called")
        return "value"

    class Literal(System):
        dev: Device[Driver] = Device(Driver, args=(plain_value, "second"))

    system = Literal()
    system.set()
    assert invoked == []
    assert Driver.instances[0].args[0] is plain_value


def test_callable_failures_propagate_with_the_device_key(capsys):
    """A raising callable leaves the original exception in place."""

    def exploding(system: System) -> tuple[Any, ...]:
        raise RuntimeError("boom")

    class Broken(System):
        broken: Device[Driver] = Device(Driver, args=exploding)

    with pytest.raises(RuntimeError, match="boom"):
        Broken().set()
    assert "broken" in capsys.readouterr().out


def test_callable_wrong_shape_names_device_and_type():
    """Callables must return the documented container shapes."""

    def bad_args(system: System) -> Any:
        return 42

    def bad_kwargs(system: System) -> Any:
        return []

    class BrokenArgs(System):
        dev: Device[Driver] = Device(Driver, args=bad_args)

    class BrokenKwargs(System):
        dev: Device[Driver] = Device(Driver, kwargs=bad_kwargs)

    with pytest.raises(TypeError, match="dev.*tuple"):
        BrokenArgs().set()
    with pytest.raises(TypeError, match="dev.*dict"):
        BrokenKwargs().set()


def test_added_entries_resolve_references_and_callables():
    """Legacy add_dev entries use the same resolution rules."""
    calls: list[str] = []

    def legacy_args(system: System) -> tuple[Any, ...]:
        calls.append("args")
        return (system.config.address,)

    def legacy_kwargs(system: System) -> dict[str, Any]:
        calls.append("kwargs")
        return {"initial": system.config.initial}

    class Legacy(System):
        def __init__(self) -> None:
            super().__init__()
            self.config = SimpleNamespace(address="legacy", initial="9")
            self.add_dev(  # ty: ignore[deprecated]
                "legacy", Driver, args=legacy_args, kwargs=legacy_kwargs
            )
            self.add_dev(  # ty: ignore[deprecated]
                "referenced", Driver, args=(DeviceRef("legacy", "connection"),)
            )

    system = Legacy()
    system.set()
    assert calls == ["args", "kwargs"]
    assert Driver.instances[0].args == ("legacy",)
    assert Driver.instances[0].kwargs == {"initial": "9"}
    assert Driver.instances[1].args == ("legacy",)


def test_shared_connection_from_a_callable_result_is_reused():
    """Resolved callable arguments still feed the shared-bus logic."""

    def shared_args(system: System) -> tuple[Any, ...]:
        return ("TCPIP::first::SOCKET::sharedwith", "second")

    class Shared(System):
        first: Device[Driver] = Device(Driver, args=("first-connection", "x"))
        second: Device[Driver] = Device(Driver, args=shared_args)

    system = Shared()
    system.set()
    assert Driver.instances[1].args[0] == "first-connection"
    assert Driver.instances[1].kwargs["sharedlock"] is Driver.instances[0].sharedlock


def test_close_restores_declarations_and_set_resolves_again():
    """Closing keeps reference declarations so reopening recomputes them."""
    address = ConfigRef("address")

    class Configured(System):
        dev: Device[Driver] = Device(Driver, args=(address,))

        def __init__(self) -> None:
            super().__init__()
            self.config = DevConfig(address="first")

    system = Configured()
    system.set()
    first_handle = system.dev
    system.close()
    assert system.devs["dev"][1][0] is address
    assert len(Driver.instances) == 1

    system.config = DevConfig(address="second")
    system.set()
    assert system.dev is not first_handle
    assert Driver.instances[1].args == ("second",)
    assert len(Driver.instances) == 2


def test_add_dev_rejects_duplicates():
    """The legacy registration entry point keeps device keys unique."""

    class Duplicate(System):
        declared: Device[Driver] = Device(Driver)

        def __init__(self) -> None:
            super().__init__()
            self.add_dev("declared", Driver)  # ty: ignore[deprecated]

    with pytest.raises(ValueError, match="declared"):
        Duplicate()


def test_discovery_skips_device_attributes():
    """Metadata discovery never reads a declared device descriptor."""

    class Guarded(System):
        dev: Device[ExplodingDriver] = Device(ExplodingDriver)

        def ping(self) -> str:
            """Return a constant marker."""
            return "pong"

    system = Guarded()
    methods, variables = system.methods_and_variables
    assert "dev" not in [item.name for item in methods + variables]
    assert "ping" in [item.name for item in methods]
    script_api._inject_decorator(system, lambda function: function)
    assert system.ping() == "pong"


def test_information_gathering_never_resolves_declarations():
    """grab_information renders declarations without calling or constructing."""

    class Metadata(System):
        dev: Device[ExplodingDriver] = Device(ExplodingDriver, args=never_called)

    system = Metadata()
    info = system.grab_information()
    device = info["devices"]["dev"]
    assert device["name"] == "dev"
    assert ExplodingDriver.__name__ in device["description"]
    assert device["annotation"] == "ExplodingDriver"
    assert device["driver_module"] is None
    assert device["driver_name"] is None
    assert "0x" not in device["description"]


def test_subprocess_information_does_not_construct_drivers(tmp_path):
    """Subprocess introspection never imports a driver into a live instance."""
    marker = tmp_path / "constructed.marker"
    source = tmp_path / "system_declared_device.py"
    source.write_text(
        "\n".join(
            (
                "from pathlib import Path",
                "",
                "from matr1x.core.system import Device, System",
                "",
                f"MARKER = Path({str(marker)!r})",
                "",
                "class ExplodingDriver:",
                "    def __init__(self, *args, **kwargs):",
                '        MARKER.write_text("constructed")',
                '        raise AssertionError("must not construct")',
                "",
                "class DeclaredSystem(System):",
                '    dev: Device[ExplodingDriver] = Device(ExplodingDriver, args=("address",))',
            )
        )
    )

    result = get_system_info([source])

    assert isinstance(result, Success)
    device = result.value.devices["dev"]
    assert device.name == "dev"
    assert device.attr_name == "dev"
    assert device.annotation == "ExplodingDriver"
    assert device.driver_module is None
    assert device.driver_name is None
    assert "dev: _Any" in result.value.stub
    assert str(source) not in result.value.stub
    assert not marker.exists()


def test_inherited_declarations_reach_stateful_state_classes():
    """Family declarations seed every concrete state class."""

    class Family(StatefulSystem):
        states = ("one", "two")
        dev: Device[Driver] = Device(Driver, args=("shared",))

    class One(Family, state="one"):
        pass

    class Two(Family, state="two"):
        pass

    one = One("one")
    assert list(one.devs) == ["dev"]
    assert isinstance(One.dev, Device)
    one.set()
    assert one.dev is one.devs["dev"]
    assert Two("two").devs["dev"][1] == ("shared",)


def test_merged_qualified_access_routes_to_the_owner():
    """Descriptor reads follow the owning subsystem after merging."""

    class OwnerSystem(System):
        dev: Device[Driver] = Device(Driver, args=("owner",))

    owner = OwnerSystem()
    merged = MergedSystem([owner])
    merged.set()

    assert merged.OwnerSystem.dev is merged.devs["dev"]
    assert merged.devs["dev"] is owner.devs["dev"]
    device = merged.grab_information()["devices"]["dev"]
    assert device["attr_name"] == "dev"
    assert device["accessor"] == "OwnerSystem"


def test_coexisting_states_merge_distinct_device_keys():
    """Independent state groups with distinct device keys merge cleanly."""

    class Family(StatefulSystem):
        states = ("primary", "secondary")
        state_exclusion_groups = MappingProxyType({"primary": "primary", "secondary": "secondary"})

    class Primary(Family, state="primary"):
        primary: Device[Driver] = Device(Driver, args=("primary",))

    class Secondary(Family, state="secondary"):
        secondary: Device[Driver] = Device(Driver, args=("secondary",))

    primary = Primary("primary")
    secondary = Secondary("secondary")
    merged = MergedSystem([primary, secondary])
    assert set(merged.devs) == {"primary", "secondary"}

    merged.set()
    assert merged.Family_primary.primary is merged.devs["primary"]
    assert merged.Family_secondary.secondary is merged.devs["secondary"]
    assert [driver.args for driver in Driver.instances] == [
        ("primary",),
        ("secondary",),
    ]


def test_smu_pattern_shares_one_key_and_excludes_modes():
    """A shared device key with writable/read-only modes stays exclusive."""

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
    assert cast(Any, SmuVoltage.voltage).settable
    assert not cast(Any, SmuCurrent.current).settable

    with pytest.raises(ValueError, match="share exclusion group"):
        MergedSystem([voltage, current])


def test_smu_example_fixture(input_dir):
    """The bundled SMU fixture documents one lazy, shared device key."""
    source = input_dir / "system_smu.py"
    info = get_system_info([SystemReference(source=str(source), state="voltage")])
    assert isinstance(info, Success)
    device = info.value.devices["smu"]
    assert device.annotation == "dummy"
    assert device.driver_module == "matr1x.devices.dummy"
    assert "from matr1x.devices.dummy import dummy as _dummy_0" in info.value.stub
    assert "smu: _dummy_0" in info.value.stub

    voltage_result = System.from_file(SystemReference(source=str(source), state="voltage"))
    current_result = System.from_file(SystemReference(source=str(source), state="current"))
    assert isinstance(voltage_result, Success)
    assert isinstance(current_result, Success)
    voltage = voltage_result.value
    current = current_result.value
    assert list(voltage.devs) == ["smu"]
    assert list(current.devs) == ["smu"]
    with pytest.raises(ValueError, match="share exclusion group"):
        MergedSystem([voltage, current])

    voltage.set()
    try:
        assert cast(Any, voltage).smu is voltage.devs["smu"]
        assert cast(Any, voltage).voltage == 3.14
    finally:
        voltage.close()


def test_merged_duplicate_device_names_still_fail():
    """Merging systems keeps rejecting duplicate device keys."""

    class FirstSystem(System):
        dev: Device[Driver] = Device(Driver, args=("first",))

    class SecondSystem(System):
        dev: Device[Driver] = Device(Driver, args=("second",))

    with pytest.raises(ValueError, match="Duplicate device name"):
        MergedSystem([FirstSystem(), SecondSystem()])


def test_device_has_no_state_aware_api():
    """Device declarations do not accept a states filter."""
    with pytest.raises(TypeError):
        cast(Any, Device)(Driver, states=("one", "two"))


def test_bundled_systems_declare_devices(repo_root):
    """Bundled systems use device descriptors instead of add_dev calls."""
    for path in (repo_root / "matr1x" / "systems").glob("system_*.py"):
        assert ".add_dev(" not in path.read_text(), f"{path.name} uses add_dev"


def test_device_metadata_records_driver_import():
    """Device metadata exposes the driver binding used by the stub."""

    class Metadata(System):
        dev: Device[dummy] = Device(dummy, args=computed_args)

    info = Metadata().grab_information()
    device = info["devices"]["dev"]
    assert device["name"] == "dev"
    assert device["attr_name"] == "dev"
    assert device["accessor"] == "Metadata"
    assert device["annotation"] == "dummy"
    assert device["driver_module"] == "matr1x.devices.dummy"
    assert device["driver_name"] == "dummy"
    assert "computed_args" in device["description"]
    assert "0x" not in device["description"]
