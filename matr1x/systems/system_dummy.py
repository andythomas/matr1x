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
"""Minimal system for testing and demonstration purposes."""

# a dummy device is used to make it runable
from matr1x.core.system import Device, Parameter, System
from matr1x.devices.dummy import dummy


class Dummy(System):
    """Dummy system for testing and demonstration purposes."""

    # The device is instantiated with the given args when set() is called
    # upon start of the measurement; declaration alone never opens it.
    dev = Device(dummy, args=("TCPIP::localhost::10007::SOCKET",))

    # The setter/getter entries reference the device by name and
    # attribute, e.g. self.devs["dev"].p2.
    dev_p2 = Parameter(
        "dev p2",  # parameter name, must be unique
        "cnt",  # parameter unit for the data file header
        ["dev", "p2"],  # setter attribute/function
        ["dev", "p2"],  # getter attribute/function
    )

    def __init__(self):
        """Initialize the dummy system metadata."""
        super().__init__()
        self.dcdata["source"] = "dummy system for testing matr1x-matrix"
