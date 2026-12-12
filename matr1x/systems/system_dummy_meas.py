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
"""
Defines a system for testing and demonstration purposes.

Provides a sample implementation to showcase how various
systems can be merged together.
"""

from matr1x.core.system import Device, Parameter, ReadOnlyParameter, System
from matr1x.devices.dummy import dummy


class Measurement(System):
    """Dummy measurement system with a repeatable point."""

    # The device is instantiated when set() is called upon start of the
    # measurement; declaration alone never opens it.
    # The device key is unique across the bundled dummy systems so that
    # several of them can be merged into one measurement.
    instrument3: Device[dummy] = Device(
        dummy,
        args=("TCPIP::localhost::10005::SOCKET",),
        kwargs={"p5": 5, "p4": [5, 3, 2, 1]},
        config_params={"p4": "p4"},
    )

    scope: Parameter[list[float]] = Parameter(
        name=["scope a", "scope b"],
        unit=["a.u.", "a.u."],
        setter=["instrument3", "p3"],
        getter=["instrument3", "p3"],
    )
    setpoint3: Parameter[float] = Parameter(
        unit="a.u.",
        setter=["instrument3", "p2"],
        getter=["instrument3", "p2"],
        trigger=["instrument3", "trg"],
        default=5,
    )
    measured: ReadOnlyParameter[float] = ReadOnlyParameter(
        unit="a.u.",
        getter=["instrument3", "p5"],
    )

    def __init__(self):
        """Initialize the dummy measurement parameters."""
        super().__init__()
        self.dcdata["source"] = "dummy system for testing system merging"
        # The parameters are declared as class variables above.
