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
"""Dummy system demonstrating integration of a control gui (control_dummy)."""
# ============================
# Custom import area
# ============================

from matr1x.control import control_dummy
from matr1x.core.system import Parameter, ReadOnlyParameter, System

# ============================


# ============================
# define system class
class GuiIntegration(System):
    """Dummy system demonstrating integration of a control gui (control_dummy)."""

    guiv1: Parameter[int] = Parameter(
        unit="int",
        setter=["gui", "v1"],
        getter=["gui", "v1"],
    )
    guiv2v3: Parameter[list[float]] = Parameter(
        name=["guiv2", "guiv3"],
        unit=["float", "float"],
        setter=["gui", "v2v3"],
        getter=["gui", "v2v3"],
    )
    guiv4: Parameter[bool] = Parameter(
        unit="bool",
        setter=["gui", "v4"],
        getter=["gui", "v4"],
    )
    guiv5: ReadOnlyParameter[float] = ReadOnlyParameter(
        unit="float",
        getter=["gui", "v5"],
    )

    def __init__(self):
        """Initialize the control GUI device and its parameters."""
        super().__init__()
        self.dcdata["source"] = "dummy system with GUI for testing matr1x-matrix"
        # ========================================================================
        # This is the main system area.
        # Device definition and configuration takes place here, but devices do
        # not yet get opened!
        #
        # IMPORTANT:
        #   The devices are not allowed to be opened here!
        #   Otherwise the import would block any other use of the devices.
        #   Make sure to adhere to this or errors will occur!
        # ========================================================================
        self.add_dev(
            "gui",
            control_dummy.clientdevice,
            ("TCPIP::localhost::8897::SOCKET",),
            kwargs={"name": "control-dummy"},
        )
        # The parameters are declared as class variables above.
