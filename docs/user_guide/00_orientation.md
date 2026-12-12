# Orientation

As described before, a person with some experience in Python programming creates a small, so-called system file that connects to the instrument drivers.
To give a better idea of the required coding effort and the resulting instrument control, we will have a look at an example.

## Required coding effort

We will have a look at `system_dummy.py`, which is part of this package.
The declarations are covered in more detail in [System Programming](systems/system_programming.md),
starting with [The Dummy System](systems/system_dummy.md).

{{< include "matr1x/systems/system_dummy.py" lines="16-1000" >}}

The `dummy` device driver is imported to mimic a device but to be able to run the example on any computer.
Then, `Device` and `System` are imported to declare the device and as the base class for the system definition.
The file defines exactly one local `System` subclass, `Dummy`, which Matrix detects and instantiates.
Metadata can be added using a subset of the [Dublin Core vocabulary](https://en.wikipedia.org/wiki/Dublin_Core).
In our example, only "source" is set.
The device is declared as a class variable and is not opened by the declaration itself.
When a measurement opens the system, the driver is constructed from the declared `args` and `kwargs`.
Finally, one `Parameter` is added to the system, which is used to read and write data from the device.
Now, we can utilize this system-file in several ways.

## No-Code instrument control

We can load the system file into the sweep generator and use it to control the device.
This is shown in the screenshot below.
![Sweep generator with loaded system file](assets/orientation/sweep-generator.light.png)
We added a sweep that starts at 0 and increases to 10 in steps of 1.
Afterwards, we added a second sweep that starts at 10 and decreases back to 0 in steps of 1.
In a real device, we could imagine a voltage source, where we could sweep the voltage from 0 to 10 V and back to 0 V.
The sweep can be visualized utilizing the preview icon in the toolbar.
![Sweep generator preview](assets/orientation/sweep-preview.light.png)
If we got the desired sweep, we can save it as a file.
Afterwards, we can startup `matrix-gui` and can load this sweep file.
![Matrix GUI](assets/orientation/matrix-gui.light.png)
We enter more information to be saved as metadata (Creator, Identifier and a description) and press queue measurement.
Pressing "Start" would now perform the measurement.

## Script instrument control

If a more fine grained control is needed, a script can be used to control the device.
The example shows the basic functionality.
In a nutshell, any Python code plus a few custom commands for the device control and read-out can be used.
![Script instrument control](assets/orientation/matrix-script.light.png)
In our case, the values are swept from 0 to 10 in steps of 1.
After each step, the a measurement is performed and the following lines illustrate the required coding effort.

```python
init_datafile("orientation_output")

for value in range(11):
    system.Dummy.setpoint = value
    measure_system()
```

For scripts whose measurement flow is statically known, `matrix-script`
automatically determines the total number of points for progress and remaining
time estimation. Dynamic loops and branches continue to run normally, but do
not have a known total.

## Declaring devices

Devices are declared like parameters: as typed class variables.
The declaration records the driver class and its constructor arguments,
but does not open a connection.
The optional references `ConfigRef` and `DeviceRef` read a configuration
value or an earlier device attribute when the system is opened.

```python
from matr1x.core.system import ConfigRef, Device, Parameter, System
from matr1x.devices.dummy import dummy


class Example(System):
    instrument: Device[dummy] = Device(
        dummy,
        args=(ConfigRef("address"),),
        kwargs={"p2": 5.0},
    )
    setpoint: Parameter[float] = Parameter(
        unit="a.u.",
        setter=["instrument", "p2"],
        getter=["instrument", "p2"],
    )
```

The live driver is available as `system.Example.instrument` while the measurement is open.
The legacy `add_dev` form remains supported for existing systems.

### One instrument with several modes

An instrument such as an SMU often has mutually exclusive operating modes.
Represent each mode by its own state class and declare the same device key in every state class.
The shared `state_exclusion_groups` entry prevents both modes from being merged into one measurement.
The following example uses the dummy driver in place of an SMU for brevity:

```python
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
    address: LocalTCPIPSocketVisaResource = Field(
        "TCPIP::localhost::10011::SOCKET",
        description="Local TCP/IP socket used by the dummy SMU",
    )


class Smu(StatefulSystem):
    states = ("voltage", "current")
    state_exclusion_groups = MappingProxyType(
        {"voltage": "smu_mode", "current": "smu_mode"}
    )

    def __init__(self, state: str):
        super().__init__(state)
        self.load_config(SmuConfig, "my_system.smu")


class SmuVoltage(Smu, state="voltage"):
    smu: Device[dummy] = Device(dummy, args=(ConfigRef("address"),))
    voltage: Parameter[float] = Parameter(
        unit="V", setter=["smu", "p2"], getter=["smu", "p2"]
    )


class SmuCurrent(Smu, state="current"):
    smu: Device[dummy] = Device(dummy, args=(ConfigRef("address"),))
    current: ReadOnlyParameter[float] = ReadOnlyParameter(
        unit="A", getter=["smu", "p5"]
    )
```

## Data Preview

Matrix Preview can show the raw data from the measurement.
Basic row selection, zooming and metadata inspection are available.
![Data preview](assets/orientation/matrix-preview.light.png)
This concludes the orientation examples showcasing most of the basic functionality.
