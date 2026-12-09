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
# ============================
# Custom import area
# ============================

from matr1x.core.system import Device, Parameter, System
from matr1x.devices.dummy import dummy

# ============================


# ============================
# This area contains the required system definition and
# the optional reimplementation of the set and reset function
# ============================

# ============================


# ============================
# define system class
class MeasSystem(System):
    """Dummy measurement system for testing system merging."""

    # The device is instantiated when set() is called upon start of the
    # measurement; declaration alone never opens it.
    devmeas = Device(
        dummy,
        args=("TCPIP::localhost::10005::SOCKET",),
        kwargs={"p5": 5, "p4": [5, 3, 2, 1]},
        config_params={"p4": "p4"},
    )

    # Parameters reference the device by name.
    devmeas_p3 = Parameter(
        ["devmeas p3a", "devmeas p3b"],
        ["cnta", "cntb"],
        ["devmeas", "p3"],
        ["devmeas", "p3"],
    )
    devmeas_p2 = Parameter(
        "devmeas p2",
        "cnt",
        setter=["devmeas", "p2"],
        getter=["devmeas", "p2"],
        trigger=["devmeas", "trg"],
        default=5,
    )
    devmeas_p1 = Parameter("devmeas p1", "cnt", None, ["devmeas", "p5"])

    def __init__(self):
        """Initialize the dummy system metadata."""
        super().__init__()
        self.dcdata["source"] = "dummy system for testing system merging"
