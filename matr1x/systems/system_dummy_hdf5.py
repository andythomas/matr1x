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
Defines a system for demonstration of the HDF5 data file format option.

Note: The hdf5 data format is needed for multidimensional datasets but
includes a rather large overhead which is only compensated for if at
each single data point a large number of values is stored. For simple
floating point values it is recommended to stick to the ascii format. In
case you are interested in the overhead for chunked data storage in hdf5
see
https://davis.lbl.gov/Manuals/HDF5-1.8.7/Advanced/Chunking/index.html
"""

# ============================
# Custom import area
# ============================
import numpy

from matr1x.core.system import Parameter, ReadOnlyParameter, System
from matr1x.devices.dummy import dummy


# ============================
# This area contains the required System definition and
# the optional reimplementation of the set and reset function
# ============================
class Hdf5(System):
    """
    Measurement system with HDF5 support for testing matr1x-matrix.

    Extends the base System class to provide a dummy system
    with HDF5 capabilities for testing purposes.
    """

    devhdfp4_flat: ReadOnlyParameter[numpy.ndarray] = ReadOnlyParameter(
        unit="cnt",
        getter=["devhdf", "p4"],
        dtypes="f8",
        chunks=4,
    )
    devhdfp4_1d: ReadOnlyParameter[numpy.ndarray] = ReadOnlyParameter(
        unit="cnt",
        getter=["devhdf", "p4"],
        chunks=(4,),
    )
    devhdf_p3: Parameter[list[float]] = Parameter(
        name=["devhdf p3a", "devhdf p3b"],
        unit=["cnta", "cntb"],
        setter=["devhdf", "p3"],
        getter=["devhdf", "p3"],
        chunks=[1, 1],
        dtypes=["i8", "i8"],
    )
    devhdfp4_2d: ReadOnlyParameter[numpy.ndarray] = ReadOnlyParameter(
        unit="cnt",
        getter="get_p4",
        getter_kwargs={"shape": (2, 2)},
        chunks=(2, 2),
    )
    rand2d: ReadOnlyParameter[list[numpy.ndarray]] = ReadOnlyParameter(
        name=["rand2d_1", "rand2d_2"],
        unit=["cnt", "cnt"],
        getter=numpy.random.random,
        getter_args=[(2, 4, 4)],
        chunks=[(4, 4), (4, 4)],
    )

    def __init__(self):
        """
        Initialize the system.

        Sets up the system with a dummy source for HDF5 testing.
        """
        super().__init__()
        self.dcdata["source"] = "dummy system with HDF5 for testing matr1x-matrix"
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
        self.add_dev("devhdf", dummy, args=("TCPIP::localhost::10010::SOCKET",))

        # enforce HDF5 flag, will be set automatically if needed by any Parameter
        # self.hdf5 = True

        # The parameters are declared as class variables above.

    def get_p4(self, shape=-1):
        """
        Get and reshape the p4 parameter from the devhdf device.

        Parameters
        ----------
        shape : int or tuple, optional
            The shape to reshape the p4 array to. Default is
            -1 (flattened array).

        Returns
        -------
        numpy.ndarray
            The reshaped p4 parameter array.
        """
        return numpy.asarray(self.devs["devhdf"].p4).reshape(shape)
