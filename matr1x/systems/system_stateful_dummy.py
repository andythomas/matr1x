# This file is part of a software collection for data acquisition (matr1x).
# Copyright (C) 2006-2026 matr1x developers
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
"""Define a stateful dummy system for testing and demonstration."""

from types import MappingProxyType

from pydantic import Field

from matr1x.core.models import LocalTCPIPSocketVisaResource, SystemConfigModel
from matr1x.core.system import ConfigRef, Device, Parameter, StatefulSystem
from matr1x.devices.dummy import dummy


class StatefulDummyConfig(SystemConfigModel):
    """Configuration for one selected dummy state."""

    address: LocalTCPIPSocketVisaResource = Field(
        ...,
        description="Local TCP/IP socket used by the dummy device",
    )
    initial_p2: float = Field(3.14, description="Initial p2 value")


class StatefulDummy(StatefulSystem):
    """Dummy system with exclusive and independently usable states."""

    states = ("primary", "primary_fast", "secondary")
    state_exclusion_groups = MappingProxyType(
        {
            "primary": "primary_device",
            "primary_fast": "primary_device",
            "secondary": "secondary_device",
        }
    )

    def __init__(self, state: str):
        """Initialize the dummy system in one predefined state."""
        super().__init__(state)
        self.dcdata["source"] = "stateful dummy system for testing matr1x"
        self.load_config(
            StatefulDummyConfig,
            "matr1x.systems.system_stateful_dummy",
        )


class StatefulDummyPrimary(StatefulDummy, state="primary"):
    """Parameters and the device available in the primary state."""

    # Each state declares its own device, so device keys stay unique
    # when state classes are merged. The config references are resolved
    # when set() opens the device.
    primary: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_p2")},
    )

    p2: Parameter[float] = Parameter(
        name="primary p2",
        unit="cnt",
        setter=["primary", "p2"],
        getter=["primary", "p2"],
    )


class StatefulDummyPrimaryFast(StatefulDummy, state="primary_fast"):
    """Parameters and the device available in the primary_fast state."""

    primary_fast: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_p2")},
    )

    p2: Parameter[float] = Parameter(
        name="primary_fast p2",
        unit="cnt",
        setter=["primary_fast", "p2"],
        getter=["primary_fast", "p2"],
    )


class StatefulDummySecondary(StatefulDummy, state="secondary"):
    """Parameters and the device available in the secondary state."""

    secondary: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_p2")},
    )

    p2: Parameter[float] = Parameter(
        name="secondary p2",
        unit="cnt",
        setter=["secondary", "p2"],
        getter=["secondary", "p2"],
    )
