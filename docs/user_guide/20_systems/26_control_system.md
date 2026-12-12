# A Control System

`system_dummygui.py` exposes a running control GUI as a measurement system. It
shows how a script reads and writes the same values that an operator can
control interactively.

## The complete example

{{< include "../../../matr1x/systems/system_dummygui.py" lines="16-1000" >}}

## Two programs, one instrument

The example uses two cooperating programs:

- `control-dummy` is the control GUI. It owns the dummy instrument, provides
  operator widgets, and opens a local SCPI server on port `8897`;
- `system_dummygui.py` is the measurement system. Its `gui` device connects to
  that server and sends commands for the declared parameters.

Start the control GUI before opening the measurement system:

```sh
control-dummy
```

In a source checkout, use `uv run control-dummy`. The application must remain
running while the measurement is active. If another program already uses port
`8897`, the connection fails; the system address and the control GUI port must
match.

The system imports `control_dummy.clientdevice`. This SCPI device is generated
from the same command dictionaries that build the control GUI, so both sides
use one command vocabulary. A real control GUI normally exports or generates a
similar client device for measurement systems.

## The system declarations

`GuiIntegration` declares one device and four parameters:

| Declaration | Type | Columns | Role |
|---|---|---|---|
| `gui` | `Device[SCPIdeviceProtocol]` | — | SCPI client for the control GUI. |
| `guiv1` | `Parameter[int]` | `guiv1` | Text selector from the first panel. |
| `guiv2v3` | `Parameter[list[float]]` | `guiv2`, `guiv3` | A setpoint and a progress value. |
| `guiv4` | `Parameter[bool]` | `guiv4` | Checkbox and interlock. |
| `guiv5` | `ReadOnlyParameter[float]` | `guiv5` | Pressure readout from the second panel. |

The device key `gui` is unique among the bundled systems. Its constructor
argument is the control GUI's socket address, and the optional `name` argument
gives the connection a readable identifier.

`guiv1` uses the control command `:v1`. The first GUI panel presents V1 as a
text selector and logs its value.

`guiv2v3` is one parameter with two columns. The control command `:v2v3`
accepts a pair of floats, rounds both to two decimals, and writes them to the
dummy channels `p2` and `p5`. Reading the command returns the current V2 and
V3 values. This is the same list-valued declaration style used for array data,
but here the two entries map to two related control-panel fields.

`guiv4` maps to the command `:v4`, which writes the dummy channel `p6`. In the
demo, V4 is also an interlock: setting it to `False` triggers the control GUI's
panic state. Use `True` during normal measurements.

`guiv5` is read-only. The second control panel generates a fake pressure value
and publishes it through `:v5`; the system exposes it as a measured column but
provides no setter.

## Reading and writing

A script writes the writable parameters and measures after the control GUI has
refreshed:

```python
init_datafile("control_measurement")

for field in range(11):
    system.GuiIntegration.guiv2v3 = [field, field * 10]
    wait(until="+1s")
    measure_system()
```

The wait gives the first control panel one refresh cycle. Each measurement
point stores the columns `guiv1`, `guiv2`, `guiv3`, `guiv4`, `guiv5`, and
`timeUTC`, in that order. The two entries assigned through `guiv2v3` appear
separately as `guiv2` and `guiv3`; `guiv5` is read back from the control panel
and cannot be written by the script.

The same parameters appear in `sweep-generator`, except that `guiv5` is omitted
from the settable columns because it is read-only. A sweep can therefore change
V1, the V2/V3 pair, and V4 while the control GUI remains available for
interactive operation.

## Physical analogy

Imagine the control GUI as the front panel of one instrument:

| Declaration | Physical reading |
|---|---|
| `guiv1` | a mode selector with named choices |
| `guiv2v3` | a setpoint field and its progress display |
| `guiv4` | an enable checkbox used as an interlock |
| `guiv5` | a pressure gauge that only publishes its reading |

The system mirrors the panel values as data columns. It does not duplicate the
GUI logic; the control application remains responsible for hardware access,
operator feedback, refresh timing, and safety behavior such as the panic state.

## Merged measurement

Because the `gui` device key and all five column names are unique, this system
can also be merged with the other dummy systems. Load it together with
`system_dummy_meas`, for example, and address the two systems by their
accessors:

```python
system.Measurement.setpoint3 = 5.0
system.GuiIntegration.guiv2v3 = [1.0, 10.0]
wait(until="+1s")
measure_system()
```

The control GUI stays open for interactive operation while the merged
measurement records its values alongside the other system columns.
