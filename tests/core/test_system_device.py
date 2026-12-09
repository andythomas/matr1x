"""Tests for device declarations via the Device descriptor."""

from types import SimpleNamespace

import pytest

from matr1x.core.system import ConfigRef, Device, DeviceRef, StatefulSystem, System


class FakeDevice:
    """Minimal device stand-in without any instrument connection."""

    def __init__(self, address="", p2=0.0, **kwargs):
        self.address = address
        self.p2 = p2
        self.connection = f"conn:{address}"
        self.kwargs = kwargs
        self.closed = False

    def close(self):
        """Mark the device as closed."""
        self.closed = True


class SimpleSystem(System):
    """System with a single class-declared device."""

    dev1 = Device(FakeDevice, args=("addr1",), kwargs={"p2": 1.0})


class RefSystem(System):
    """System with config and device references in the declaration."""

    dev1 = Device(FakeDevice, args=(ConfigRef("addr"),))
    dev2 = Device(FakeDevice, args=(DeviceRef("dev1", "connection"),))


class MultiState(StatefulSystem):
    """Stateful system with state-filtered and stateless devices."""

    states = ("a", "b")

    dev_a = Device(FakeDevice, states=("a",))
    dev_b = Device(FakeDevice, states=("b",))
    dev_any = Device(FakeDevice)


def test_declaration_does_not_instantiate():
    """Check that declaration alone does not instantiate."""
    system = SimpleSystem()
    assert isinstance(system.devs["dev1"], list)
    assert system.devs["dev1"][0] is FakeDevice


def test_access_before_set_raises():
    """Check that device access before set() raises."""
    system = SimpleSystem()
    with pytest.raises(RuntimeError, match="call set\\(\\)"):
        _ = system.dev1
    with pytest.raises(RuntimeError, match="call set\\(\\)"):
        _ = SimpleSystem.dev1


def test_access_after_set_returns_device():
    """Check that device access works after set()."""
    system = SimpleSystem()
    system.set()
    dev = system.dev1
    assert isinstance(dev, FakeDevice)
    assert dev.address == "addr1"
    assert dev.p2 == 1.0
    # class-level access returns the shared instance
    assert SimpleSystem.dev1 is dev


def test_close_resets_declaration():
    """Check that close() resets the declaration for reuse."""
    system = SimpleSystem()
    system.set()
    system.close()
    with pytest.raises(RuntimeError, match="call set\\(\\)"):
        _ = system.dev1
    # re-set instantiates again
    system.set()
    assert isinstance(system.dev1, FakeDevice)


def test_config_ref_resolution():
    """Check that ConfigRef resolves against the config."""
    system = RefSystem()
    system.config = SimpleNamespace(addr="tcp://1")
    system.set()
    assert system.dev1.address == "tcp://1"


def test_device_ref_resolution():
    """Check that DeviceRef resolves against a sibling device."""
    system = RefSystem()
    system.config = SimpleNamespace(addr="tcp://1")
    system.set()
    assert system.dev2.address == "conn:tcp://1"


def test_state_filtering():
    """Check that state-filtered devices are state-bound."""
    system = MultiState("a")
    assert "dev_a" in system.devs
    assert "dev_any" in system.devs
    assert "dev_b" not in system.devs
    with pytest.raises(AttributeError, match="not available in state 'a'"):
        _ = system.dev_b


def test_stateful_class_access_rejected():
    """Check that class access of stateful devices fails."""
    with pytest.raises(AttributeError, match="stateful device"):
        _ = MultiState.dev_a


def test_stateful_instance_access_after_set():
    """Check stateful instance access after set()."""
    system = MultiState("b")
    system.set()
    assert isinstance(system.dev_b, FakeDevice)
    assert isinstance(system.dev_any, FakeDevice)
    # stateless device is shared at class level
    assert MultiState.dev_any is system.dev_any


def test_device_validation():
    """Check validation of declaration arguments."""
    with pytest.raises(TypeError):
        Device("not a class")  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="empty"):
        Device(FakeDevice, states=())
    with pytest.raises(ValueError, match="unique"):
        Device(FakeDevice, states=("a", "a"))
    with pytest.raises(ValueError, match="empty"):
        ConfigRef("")
    with pytest.raises(ValueError):
        DeviceRef("", "attr")


def test_add_dev_still_works():
    """Check that add_dev keeps working alongside declarations."""

    class Legacy(System):
        def __init__(self):
            super().__init__()
            self.add_dev("old", FakeDevice, args=("legacy",))

    system = Legacy()
    system.set()
    assert isinstance(system.devs["old"], FakeDevice)
    assert system.devs["old"].address == "legacy"
