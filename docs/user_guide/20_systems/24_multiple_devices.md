# Multiple Devices and Configuration

`system_dummy_feature.py` coordinates two dummy instruments and adds a typed
configuration model. It demonstrates how one system file combines devices,
parameters, configuration, and lifecycle hooks.

## The complete example

{{< include "../../../matr1x/systems/system_dummy_feature.py" lines="16-1000" >}}

## What the file does

`Feature` is the local `System` subclass. It declares the devices `dev1` and
`dev2` and four parameters. `dev1` and `dev2` are both typed as `Device[dummy]`. Their addresses are read
from the configuration through `ConfigRef`, so the constructor arguments are
resolved only when the measurement opens the system. The declaration for
`dev1` also sets initial driver values: `p1` starts at `5`, and `p4` starts as
the array `[5, 3, 2, 1]`. The `config_params` entries expose driver attributes
for configuration introspection.

## Configuration model

`FeatureConfig` derives from `SystemConfigModel`. `Feature.__init__` loads it
from the section `matr1x.systems.system_dummy_feature`, validates every value,
and makes it available as `self.config`.

The dummy consumes four values when it opens the measurement:

- `measurement_mode` selects `"VOLT"` or `"CURR"` for `dev2`;
- `output_enabled` enables or disables the simulated output;
- `dev1_address` and `dev2_address` select the local TCP/IP sockets used by the
  two dummy devices.

The remaining fields demonstrate configuration syntax. `reference_value` is a
`SciFloat` wrapped in `GuiField`, with bounds and a fixed number of decimals.
`averaging_count` and `settling_time` show validated numeric ranges.
`config_file` uses the `FilePath` type. The dummy does not read these four
values during a measurement; they illustrate validation and editor hints.

The fields can be overridden in TOML:

```toml
[matr1x.systems.system_dummy_feature]
measurement_mode = "CURR"
output_enabled = false
dev1_address = "TCPIP::localhost::10008::SOCKET"
dev2_address = "TCPIP::localhost::10009::SOCKET"
```

The [configuration options](../configuration_options.md) chapter describes the
complete TOML interface and the GUI hints.

## Four parameter declarations

| Declaration | Type | Columns | Demonstrates |
|---|---|---|---|
| `dev1_p3` | `Parameter[list[float]]` | `dev1 p3a`, `dev1 p3b` | List-valued names and units. |
| `dev1_p2` | `Parameter[float]` | `dev1 p2` | Explicit column name, trigger, and default. |
| `dev1_p1` | `ReadOnlyParameter[float]` | `dev1 p1` | A value that scripts cannot write. |
| `dev2_p1` | `Parameter[float]` | `dev2 p1` | Method-based setter and getter. |

`dev1_p3` supplies two `name` entries and two `unit` entries. One Python value,
a list with two entries, is therefore expanded into the columns `dev1 p3a` and
`dev1 p3b`, with units `cnta` and `cntb`. The setter and getter write and read
the driver's `p3` channel as one list value.

`dev1_p2` uses an explicit name that contains a space. It also declares a
trigger on the driver's `trg` channel and a default of `5.0`. The default
applies when a prepared sweep omits the column; it does not initialize the
driver.

`dev1_p1` is a `ReadOnlyParameter`. Reading it returns the driver's `p1`
channel after the system is open. Assignment raises `AttributeError`, so sweep
generators and scripts never offer it as a settable input.

`dev2_p1` shows a second declaration style: `setter="set_dev2_p1"` and
`getter="get_dev2_p1"` name methods on the system instead of a device path.
Those methods access the live `dev2` handle and read or write its `p1` channel.
Scripts still use the parameter by its public name, `system.Feature.dev2_p1`;
the methods remain an implementation detail.

## Lifecycle hooks

`Feature.set` first calls the base implementation to open both devices. It then
writes `10` to the `dev1` channel `p2` and applies `measurement_mode` and
`output_enabled` to `dev2`. Finally it records a description in the measurement
header.

`Feature.reset` writes `0` to the `dev1` channel `p2`. If matrix reports an
`errored` status, it also writes `-1` to the `dev2` channel `p1` as an error
marker. Both cases then call the base reset to close the devices safely.

## Physical analogy

Imagine `dev1` as the main instrument in the measurement:

| Declaration | Physical reading |
|---|---|
| `dev1_p3` | a captured trace with two columns |
| `dev1_p2` | a triggered source value |
| `dev1_p1` | a fixed monitor readback |
| `dev2_p1` | a second instrument measured through methods |

The concrete names reflect the two-instrument subject of this chapter. They
also make the data columns unique when `Feature` is merged with another dummy
system.

## Using the system

A script writes all writable parameters and measures one point:

```python
init_datafile("feature_measurement")

for value in range(11):
    system.Feature.dev1_p3 = [value, value + 10]
    system.Feature.dev1_p2 = value
    system.Feature.dev2_p1 = 2 * value
    measure_system()
```

Each iteration produces the columns `dev1 p3a`, `dev1 p3b`, `dev1 p2`,
`dev1 p1`, `dev2 p1`, and `timeUTC`. With `value = 1`, the data point contains
`1` and `11` from `dev1_p3`, `1` from `dev1_p2`, the fixed readback `5` from
`dev1_p1`, and `2` from `dev2_p1`.

## Merged measurement

Load `system_dummy_feature` with the
[triggered measurement system](triggered_measurements.md) to combine both
capabilities:

```python
system.Measurement.scope = [1.0, 2.0]
system.Measurement.setpoint3 = 3.0
system.Feature.dev1_p2 = 4.0
system.Feature.dev2_p1 = 5.0
measure_system()
```

The merged data contains the measurement columns `scope a`, `scope b`,
`setpoint3`, and `measured`, followed by the feature columns. The system
accessors, `system.Measurement` and `system.Feature`, keep the declarations
distinct in the script.
