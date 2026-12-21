# The Dummy System

`system_dummy.py` is the smallest complete example system. It describes one
instrument with one writable value.

## The complete example

{{< include "../../../matr1x/systems/system_dummy.py" lines="16-1000" >}}

## What the file does

The file imports the `dummy` driver to make the example runnable without
hardware. It also imports `Device`, `Parameter`, and `System` from the core
system package. The single local subclass, `Dummy`, is the system that Matrix
detects and instantiates.

The class contains two declarations:

| Declaration | Role | Meaning |
|---|---|---|
| `instrument` | Instrument | Constructs the dummy driver when the system opens. |
| `setpoint` | Setpoint | Writes and reads the driver channel `p2` through the parameter machinery. |

`instrument` is typed as `Device[dummy]`, i.e. a device of the type `dummy`.
The constructor argument `"TCPIP::localhost::10007::SOCKET"` is stored in the
declaration and used only when the measurement opens the system.

`setpoint` is typed as `Parameter[float]`, i.e. a parameter of type `float`. The
parameter defines the unit `a.u.` (arbitrary units), which is stored in the
data files. The setter and getter use the path `["instrument", "p2"]`, that is,
the `p2` attribute of the `instrument` driver. Because no explicit `name` is
given, the identifier `setpoint` is also the data-column name. Matrix reads
these declarations to determine the input and output columns of a measurement.

The `__init__` method adds the metadata value `source`, which is written to the
measurement header.

## Physical analogy

For intuition, imagine `instrument` as a voltage source and `setpoint` as its
voltage setpoint. Assigning `setpoint` writes that voltage; reading it returns
the dummy driver's `p2` value.

A script can sweep the parameter and measure after each step. Open
`matrix-script`, load `system_dummy.py`, and write the following script in the
editor window:

```python
init_datafile("dummy_measurement")

for value in range(11):
    system.Dummy.setpoint = value
    measure_system()
```

`system.Dummy.setpoint = value` sets the parameter through the system.
Direct instrument access bypasses measurement bookkeeping.

A sweep can also be prepared without code. Start `sweep-generator`, load
`system_dummy.py`, and add a sweep to the `setpoint` column. The
[Sweep Generator](../sweep_generator.md) section describes its interface.
