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

from matr1x.core.system import Device, System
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

    def __init__(self):
        """Initialize the dummy measurement parameters."""
        super().__init__()
        self.dcdata["source"] = "dummy system for testing system merging"
        # ============================
        # define columns for measurement
        # ============================
        # first parameter is column name, second is units,
        # Further parameters are the set function and read function, respectively.
        # Those can be specified as callable function or as list with the entries
        # [device_name, method, optional (extra) arguments, optional keyword arguments]
        # Optional keyword arguments can be given for the trigger-function, chunks
        # (=length of readout array, used only for HDF5 systems), and the default value
        # to be used when setting the device (if no value is specified in the sweep
        # file)
        self.add_param(
            ["devmeas p3a", "devmeas p3b"],
            ["cnta", "cntb"],
            ["devmeas", "p3"],
            ["devmeas", "p3"],
        )
        self.add_param(
            "devmeas p2",
            "cnt",
            setter=["devmeas", "p2"],
            getter=["devmeas", "p2"],
            trigger=["devmeas", "trg"],
            default=5,
        )
        self.add_param("devmeas p1", "cnt", None, ["devmeas", "p5"])
