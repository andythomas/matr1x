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
"""Example system for one SMU used in voltage or current mode."""

from types import MappingProxyType

from pydantic import Field

from matr1x.core.models import LocalTCPIPSocketVisaResource, SystemConfigModel
from matr1x.core.system import (
    ConfigRef,
    Device,
    Parameter,
    ReadOnlyParameter,
    StatefulSystem,
)
from matr1x.devices.dummy import dummy


class SmuConfig(SystemConfigModel):
    """Configuration shared by the SMU modes."""

    address: LocalTCPIPSocketVisaResource = Field(
        "TCPIP::localhost::10011::SOCKET",
        description="Local TCP/IP socket used by the dummy SMU",
    )
    initial_p2: float = Field(3.14, description="Initial p2 value")


class Smu(StatefulSystem):
    """One SMU with exclusive voltage and current modes."""

    states = ("voltage", "current")
    state_exclusion_groups = MappingProxyType(
        {
            "voltage": "smu_mode",
            "current": "smu_mode",
        }
    )

    def __init__(self, state: str):
        """Initialize the configuration shared by the SMU modes."""
        super().__init__(state)
        self.load_config(SmuConfig, "tests.input.system_smu")


class SmuVoltage(Smu, state="voltage"):
    """Use the SMU as a voltage source."""

    # Both modes declare the same device key. Merging them is rejected
    # by the shared exclusion group, so the key stays unique in a
    # measurement.
    smu: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_p2")},
    )
    voltage: Parameter[float] = Parameter(
        unit="V",
        setter=["smu", "p2"],
        getter=["smu", "p2"],
    )


class SmuCurrent(Smu, state="current"):
    """Use the SMU as a current source."""

    smu: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_p2")},
    )
    current: ReadOnlyParameter[float] = ReadOnlyParameter(
        unit="A",
        getter=["smu", "p5"],
    )
