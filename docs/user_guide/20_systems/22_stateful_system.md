# Stateful Systems

`system_stateful_dummy.py` describes one instrument with two alternative modes.
A stateful system keeps the modes separate and lets a measurement select one of
them. The example includes the `StatefulDummyConfig` configuration shared by
both modes. The model provides working defaults, and a selected mode can
override them in its own configuration section.

## The complete example

{{< include "../../../matr1x/systems/system_stateful_dummy.py" lines="8-1000" >}}

## States and modes

`StatefulDummy` declares two states:

```python
states = ("mode1", "mode2")
```

The `state_exclusion_groups` mapping assigns both states to the same group,
`instrument_mode`. A measurement therefore selects `mode1` or `mode2`.

Each state has its own complete system class. Both classes use the same names:

| Mode class | State | Device | Parameter |
|---|---|---|---|
| `StatefulDummyMode1` | `mode1` | `instrument2` | `setpoint2` |
| `StatefulDummyMode2` | `mode2` | `instrument2` | `setpoint2` |

Both classes declare the device key `instrument2` and the parameter `setpoint2`.
The shared names are safe because the exclusion group allows only one mode in a
measurement. Matrix rejects a measurement that combines both modes with a 
`ValueError`. The numbered names let this system merge with `system_dummy`
(`instrument`, `setpoint`), hence, the number 2 in both cases. 

Scripts address the selected mode through its generated accessor, for example
`system.StatefulDummy_mode1`; append `.setpoint2` to read or write its
parameter.

## Physical analogy

A source measure unit (SMU) is one instrument with mutually exclusive source
modes. Read the declarations through this example:

| Declaration | SMU reading |
|---|---|
| `instrument2` | the SMU |
| `mode1` | voltage-source mode |
| `mode2` | current-source mode |
| `setpoint2` | sourced voltage or current |

In `mode1`, `setpoint2` is the sourced voltage. In `mode2`, it is the sourced
current. The dummy represents both values with arbitrary units because its single
`p2` channel stands in for either quantity. The `instrument2` device represents
the pattern of a real instrument: one SMU, one active mode, and one `setpoint2`
value in the selected measurement.

## Configuration

`StatefulDummyConfig` defines the configuration shared by the modes:

- `address` is the local TCP/IP socket used by the dummy driver;
- `initial_setpoint` is the starting value written to the driver's `p2`
  channel when the selected mode opens.

Each mode reads its configuration from a section named after the system and the
selected state. The model provides working defaults, so either mode opens
without a section. Override them in TOML when needed:

```toml
[matr1x.systems.system_stateful_dummy.mode1]
address = "TCPIP::localhost::10012::SOCKET"
initial_setpoint = 3.14
```

Use the matching `.mode2` section to override configuration for `mode2`.

## Using one mode

In `sweep-generator` or `matrix-script`, load the file and select one of the two
states. The selected state supplies the system accessor and the `setpoint2`
column. A script can then sweep that mode:

```python
init_datafile("stateful_measurement")

for value in range(11):
    system.StatefulDummy_mode1.setpoint2 = value
    measure_system()
```

For a measurement in the second mode, use
`system.StatefulDummy_mode2.setpoint2`.

The parameter writes and reads the driver channel `p2` in both modes. The
declared unit is `a.u.`, and the data column is named `setpoint2`. The
`__init__` method records the `source` metadata in the measurement header.
