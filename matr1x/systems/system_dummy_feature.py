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

Here different types of syntaxes which can be used in the device/column
definitions are demonstrated.
"""
# ============================
# Custom import area
# ============================

from typing import Literal

from pydantic import Field

from matr1x.core.models import (
    FilePath,
    GuiField,
    LocalTCPIPSocketVisaResource,
    SciFloat,
    SystemConfigModel,
)
from matr1x.core.system import Parameter, System
from matr1x.devices.dummy import dummy


class FeatureConfig(SystemConfigModel):
    """Configuration for the dummy feature system."""

    # These options demonstrate how to use Pydantic for configuration.
    # The types and default values are used for validation.
    measurement_mode: Literal["CURR", "VOLT"] = Field("VOLT", description="Measurement mode")
    output_enabled: bool = Field(True, description="Enable the simulated output")
    reference_value: SciFloat = GuiField(
        3.3215,
        ge=-1e9,
        le=99,
        description="Reference value",
        decimals=4,
    )
    config_file: FilePath = Field("~/.matr1x.toml", description="Config file path")
    averaging_count: int = Field(
        10,
        ge=1,
        le=1000,
        description="Number of samples to average",
    )
    settling_time: float = GuiField(
        0.5,
        ge=0.0,
        le=60.0,
        multiple_of=0.1,
        decimals=1,
        description="Settling time in seconds",
    )
    dev1_address: LocalTCPIPSocketVisaResource = Field(
        "TCPIP::localhost::10008::SOCKET",
        description="Local TCP/IP socket used by dummy device dev1",
    )
    dev2_address: LocalTCPIPSocketVisaResource = Field(
        "TCPIP::localhost::10009::SOCKET",
        description="Local TCP/IP socket used by dummy device dev2",
    )


# ============================


# ============================
# This area contains the required System definition and
# the optional reimplementation of the set and reset function
# ============================
class Feature(System):
    """Measurement system for dummy feature demonstration."""

    # Parameters declared as class variables are available as
    # `system.Feature.dev1_p3` and `system.Feature.dev1_p2` in scripts.
    dev1_p3: Parameter[list[float]] = Parameter(
        name=["dev1 p3a", "dev1 p3b"],
        unit=["cnta", "cntb"],
        setter=["dev1", "p3"],
        getter=["dev1", "p3"],
    )
    dev1_p2: Parameter[float] = Parameter(
        name="dev1 p2",
        unit="cnt",
        setter=["dev1", "p2"],
        getter=["dev1", "p2"],
        trigger=["dev1", "trg"],
        default=5.0,
    )

    def __init__(self):
        """
        Initialize the system.

        Initializes the measurement system by setting up
        default configurations, updating them from user settings, and
        initializing data collection attributes.
        """
        super().__init__()
        # Load and validate configuration
        self.load_config(FeatureConfig, "matr1x.systems.system_dummy_feature")

        self.dcdata["source"] = "Dummy feature system"
        self.dcdata["publisher"] = "matr1x measurement suite"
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
        # device initialization is done by providing the class name of the device
        # together with the constructor arguments needed to initialize the class later
        # Here dev1, dev2 will be initialized when self.set() is called.
        # The third parameter (args) accepts a list/tuple (even for single parameter!)
        # of arguments that is passed upon device initialization when self.set() is
        # called.
        # The fourth parameter (kwargs) accepts a dictionary with keyword arguments.
        # The fifth parameter (config_params) can be a dictionary specifying possible
        # query options which allow to readout the configuration of a device which will
        # be stored in the data file header.
        self.add_dev(
            "dev1",
            dummy,
            args=(self.config.dev1_address,),
            kwargs={"p1": 5, "p4": [5, 3, 2, 1]},
            config_params={"p4": "p4"},
        )
        self.add_dev(
            "dev2",
            dummy,
            args=(self.config.dev2_address,),
            config_params={"p2": "p2"},
        )
        # ============================
        # define columns for measurement
        # ============================
        # Parameters declared as class variables above are registered first.
        # The legacy add_param form remains available and appends below; the
        # first argument is the column name, the second the unit. Further
        # parameters are the set and read functions (keyword setter/getter).
        # Those can be specified as callable function or as list with the entries
        # [device_name, method, optional (extra) arguments, optional keyword arguments]
        # Alternatively a string can be passed, which resolves to a function of self,
        # i.e., has to be defined in the system.
        # Further keyword arguments include the trigger function, chunks
        # (=length of readout array, used only for HDF5 systems), and a default value
        # to be used when setting the device (used if no value is specified
        # in the sweep file)
        self.add_param("dev1 p1", "cnt", None, ["dev1", "p1"])
        self.add_param("dev2 p1", "cnt", "set_dev2_p1", "get_dev2_p1")

    def get_dev2_p1(self):
        """
        Test function for using in parameter getter.

        In order to use a method as a getter it should must have no
        required arguments.
        """
        return self.devs["dev2"].p1

    def set_dev2_p1(self, value):
        """
        Test function for using in parameter setter.

        In order to use a method as setter it must have exactly one
        argument, which corresponds to the value to which the parameter
        should be set.
        """
        self.devs["dev2"].p1 = value

    def set(self, *args, **kwargs):
        """
        Initialize and configure the measurement.

        Is called by matrix upon initialization of the
        measurement. The devices in the devs dictionary are
        opened/initialized and can be configured if necessary.
        """
        # wrap base system function for safe handling of opening
        super().set(*args, **kwargs)
        # configure devices upon initialization
        self.devs["dev1"].p2 = 10
        self.devs["dev2"].configure(
            measurement_mode=self.config.measurement_mode,
            output_enabled=self.config.output_enabled,
        )
        # add a comment when set is finished
        # this might not be required (i.e. added automatically) depending on your device
        self.dcdata["description"] = (
            f"configuring dev2 for '{self.config.measurement_mode}' measurements"
        )

    def reset(self, *args, **kwargs):
        """
        Deinitialize the measurement.

        Is called by matrix upon deinitialization of the
        measurement.
        """
        # set some parameter upon deinitializtion
        self.devs["dev1"].p2 = 0
        if "status" in kwargs and kwargs["status"] == "errored":
            # perform special cleanup on error
            self.devs["dev2"].p1 = -1
        # wrap base system function for safe handling of opening
        super().reset(*args, **kwargs)
