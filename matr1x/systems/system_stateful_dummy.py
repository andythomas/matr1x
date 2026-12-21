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
        "TCPIP::localhost::10012::SOCKET",
        description="Local TCP/IP socket used by the dummy device",
    )
    initial_setpoint: float = Field(3.14, description="Initial setpoint value")


class StatefulDummy(StatefulSystem):
    """Dummy system with exclusive operating modes."""

    states = ("mode1", "mode2")
    state_exclusion_groups = MappingProxyType(
        {
            "mode1": "instrument_mode",
            "mode2": "instrument_mode",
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


class StatefulDummyMode1(StatefulDummy, state="mode1"):
    """Parameters and the instrument available in the first mode."""

    # Both modes declare the same device key. The shared exclusion group
    # rejects a measurement that combines them, so the key stays unique.
    instrument2: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_setpoint")},
    )

    setpoint2: Parameter[float] = Parameter(
        unit="a.u.",
        setter=["instrument2", "p2"],
        getter=["instrument2", "p2"],
    )


class StatefulDummyMode2(StatefulDummy, state="mode2"):
    """Parameters and the instrument available in the second mode."""

    instrument2: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": ConfigRef("initial_setpoint")},
    )

    setpoint2: Parameter[float] = Parameter(
        unit="a.u.",
        setter=["instrument2", "p2"],
        getter=["instrument2", "p2"],
    )
