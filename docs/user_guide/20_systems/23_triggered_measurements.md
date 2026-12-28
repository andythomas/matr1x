# Triggered Measurements

`system_dummy_meas.py` extends the one-instrument pattern with three
capabilities: array-valued data, a triggered scalar with a default, and a
read-only monitor value. The module is also one half of the bundled merged
measurement example.

## The complete example

{{< include "../../../matr1x/systems/system_dummy_meas.py" lines="16-1000" >}}

## What the file does

`Measurement` declares one instrument and three parameters. Its device key is
`instrument3`, typed as `Device[dummy]`. The numbered key lets several bundled
dummy systems be merged into one measurement. Its initial values are part of
the declaration: `p5` starts at `5`, and `p4` starts as the array
`[5, 3, 2, 1]`. The driver is still constructed only when the measurement opens
the system. The `__init__` method records the module's source in the
measurement header.

| Declaration | Type | Columns | Role |
|---|---|---|---|
| `instrument3` | `Device[dummy]` | — | Constructs the driver; unique device key. |
| `scope` | `Parameter[list[float]]` | `scope a`, `scope b` | Array-valued data. |
| `setpoint3` | `Parameter[float]` | `setpoint3` | Triggered scalar. |
| `measured` | `ReadOnlyParameter[float]` | `measured` | Monitor value. |

The `setpoint3` parameter repeats the `setpoint` role with the same number as
the device key. `scope` and `measured` are already unique, so they keep their
role names.

All three parameters use the unit `a.u.` because their channels stand in for
arbitrary measurement quantities.

The `scope` parameter shows how one declaration can represent several columns.
Its `name` and `unit` entries are lists, so one Python value, a list with two
entries, is written to and read from the device channel `p3`.

## Trigger and default

`setpoint3` declares a trigger in addition to its setter and getter:

```python
trigger = ["instrument3", "trg"]
```

A trigger is called once per measurement point, before the getter reads the
value. It marks the start of an acquisition; it does not receive the setpoint.
The getter then fetches the result. The dummy driver's `trg` method is a no-op,
but the declaration shows where a real instrument's acquisition command
belongs.

The same parameter declares `default=5`. Matrix uses that value when a prepared
sweep input omits the `setpoint3` column. The default does not initialize the
driver: the dummy starts `p2` at `0.0` until a script or sweep writes a value.

## A read-only value

`measured` is declared as a `ReadOnlyParameter`. Reading it returns the driver's
`p5` channel, which starts at `5` in this example. Trying to write it raises
`AttributeError`. Read-only parameters therefore appear in the data header but
not among the settable columns of a sweep.

## Physical analogy

Imagine `instrument3` as a measurement instrument with array-valued data, a
triggered scalar source, and a monitor readback:

| Declaration | Physical reading |
|---|---|
| `scope` | array-valued data, for example a captured trace |
| `setpoint3` | one triggered source value |
| `measured` | the measured monitor value |

## Using the measurement

A script sets the writable parameters and measures one point:

```python
init_datafile("dummy_measurement")

for value in range(11):
    system.Measurement.scope = [value, value + 1]
    system.Measurement.setpoint3 = value
    measure_system()
```

`measure_system()` triggers every parameter and then reads every column. Each
loop iteration writes one point and stores the expanded values in the data
file.

The module also works in a merged measurement. Load it together with
`system_dummy_feature`, then address the systems by their accessors:

```python
system.Measurement.setpoint3 = 5.0
system.Feature.dev1_p2 = 3.0
measure_system()
```

The sweep generator lists the columns from both systems, and the accessors keep
the parameter names distinct in the script.
