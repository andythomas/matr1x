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
"""Tests that generated system stubs type-check descriptor usage."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from matr1x.core.error_handling import Success
from matr1x.core.system.info import get_system_info

SYSTEM_SOURCE = '''"""A minimal system used by the typing test."""
from __future__ import annotations

from matr1x.core.system import Parameter, ReadOnlyParameter, System


class StubSystem(System):
    """Provide settable, read-only and inferred parameters."""

    value: Parameter[float] = Parameter(
        unit="V", setter="write_value", getter="read_value"
    )
    label: ReadOnlyParameter[str] = ReadOnlyParameter(getter="read_label")
    bare: Parameter = Parameter(unit="s", default=0.0)

    def read_value(self) -> float:
        """Return a value."""
        return 0.0

    def write_value(self, value: float) -> None:
        """Store a value."""

    def read_label(self) -> str:
        """Return a label."""
        return "label"
'''

USER_SOURCE = """\
system.StubSystem.value = 1.0
system.StubSystem.value = "bad"
system.StubSystem.label = "bad"
system.StubSystem.unknown = 1
value = system.StubSystem.value
system.add_comment("ok")
"""

FIRST_MERGED_SOURCE = '''"""The first system used by the merged typing test."""
from __future__ import annotations

from matr1x.core.system import Parameter, System


class FirstSystem(System):
    """Provide one settable parameter."""

    value: Parameter[float] = Parameter(unit="V", setter="write_value", getter="read_value")

    def read_value(self) -> float:
        """Return a value."""
        return 0.0

    def write_value(self, value: float) -> None:
        """Store a value."""
'''

SECOND_MERGED_SOURCE = '''"""The second system used by the merged typing test."""
from __future__ import annotations

from matr1x.core.system import Parameter, System


class SecondSystem(System):
    """Provide one string parameter."""

    label: Parameter[str] = Parameter(unit="", setter="write_label", getter="read_label")

    def read_label(self) -> str:
        """Return a label."""
        return "label"

    def write_label(self, value: str) -> None:
        """Store a label."""
'''

MERGED_USER_SOURCE = """\
system.FirstSystem.value = 1.0
system.FirstSystem.value = "bad"
system.SecondSystem.label = "ok"
system.SecondSystem.unknown = 1
value: float = system.FirstSystem.value
"""


def test_stub_reports_descriptor_typing_errors(tmp_path: Path):
    """The generated stub types valid access and reports invalid use."""
    ty = shutil.which("ty")
    if ty is None:
        pytest.skip("ty executable is not available")

    system_file = tmp_path / "system_stub.py"
    system_file.write_text(SYSTEM_SOURCE)
    info_result = get_system_info([system_file])
    assert isinstance(info_result, Success)
    info = info_result.value
    assert "value: Parameter[float]" in info.stub
    assert "label: ReadOnlyParameter[str]" in info.stub
    assert "bare: ReadOnlyParameter[float]" in info.stub

    script = tmp_path / "user_script.py"
    script.write_text(info.stub + USER_SOURCE)
    result = subprocess.run(
        [ty, "check", "--output-format", "concise", str(script)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    diagnostics = result.stdout.splitlines()
    errors = [line for line in diagnostics if "error[" in line]
    assert len(errors) == 3
    assert sum("invalid-assignment" in line for line in errors) == 2
    assert sum("missing-attribute" in line for line in errors) == 1
    assert all(str(script) in line for line in errors)


def test_merged_stub_reports_descriptor_typing_errors(tmp_path: Path):
    """The merged stub types subsystem accessors and their descriptors."""
    ty = shutil.which("ty")
    if ty is None:
        pytest.skip("ty executable is not available")

    first_file = tmp_path / "first_system.py"
    first_file.write_text(FIRST_MERGED_SOURCE)
    second_file = tmp_path / "second_system.py"
    second_file.write_text(SECOND_MERGED_SOURCE)
    info_result = get_system_info([first_file, second_file])
    assert isinstance(info_result, Success)
    info = info_result.value
    assert "class FirstSystem(_System):" in info.stub
    assert "class SecondSystem(_System):" in info.stub
    assert "def FirstSystem(self) -> FirstSystem" in info.stub
    assert "def SecondSystem(self) -> SecondSystem" in info.stub

    script = tmp_path / "merged_user_script.py"
    script.write_text(info.stub + MERGED_USER_SOURCE)
    result = subprocess.run(
        [ty, "check", "--output-format", "concise", str(script)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    diagnostics = result.stdout.splitlines()
    errors = [line for line in diagnostics if "error[" in line]
    assert len(errors) == 2
    assert sum("invalid-assignment" in line for line in errors) == 1
    assert sum("missing-attribute" in line for line in errors) == 1
    assert all(str(script) in line for line in errors)


DEVICE_SYSTEM_SOURCE = '''"""A system declaring a dummy device used by the typing test."""
from __future__ import annotations

from matr1x.core.system import Device, System
from matr1x.devices.dummy import dummy


class DeviceSystem(System):
    """Provide one typed device handle."""

    dev: Device[dummy] = Device(dummy, args=("TCPIP::localhost::10008::SOCKET",))
'''

DEVICE_USER_SOURCE = """\
device = system.DeviceSystem.dev
system.DeviceSystem.dev = 1
system.DeviceSystem.missing = 1
"""


def test_stub_types_declared_devices(tmp_path: Path):
    """The stub imports and annotates a declared driver type."""
    ty = shutil.which("ty")
    if ty is None:
        pytest.skip("ty executable is not available")

    system_file = tmp_path / "device_system.py"
    system_file.write_text(DEVICE_SYSTEM_SOURCE)
    info_result = get_system_info([system_file])
    assert isinstance(info_result, Success)
    info = info_result.value
    assert info.devices["dev"].attr_name == "dev"
    assert info.devices["dev"].driver_module == "matr1x.devices.dummy"
    assert info.devices["dev"].driver_name == "dummy"
    assert "from matr1x.devices.dummy import dummy as _dummy_0" in info.stub
    assert "dev: _dummy_0" in info.stub

    script = tmp_path / "device_user_script.py"
    script.write_text(info.stub + DEVICE_USER_SOURCE)
    result = subprocess.run(
        [ty, "check", "--output-format", "concise", str(script)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    diagnostics = result.stdout.splitlines()
    errors = [line for line in diagnostics if "error[" in line]
    assert len(errors) == 2
    assert sum("invalid-assignment" in line for line in errors) == 1
    assert sum("missing-attribute" in line for line in errors) == 1
    assert all(str(script) in line for line in errors)
