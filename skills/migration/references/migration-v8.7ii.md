# Upgrade to v8.7

## Replace `set_value`, `read_value`, and `trigger_value` in matrix-script

The matrix-script builtins `set_value()`, `read_value()`, and `trigger_value()`
are deprecated in 8.7.0 and remain available until at least 8.9.0. Access the
parameter descriptors of the merged system instead.

Before:

```python
init_datafile("dummy_measurement")

set_value("setpoint", 5.0)
value = read_value("setpoint")
trigger_value("setpoint")
measure_system()
```

After:

```python
init_datafile("dummy_measurement")

system.Dummy.setpoint = 5.0
value = system.Dummy.setpoint
measure_system()
```

For a merged measurement, address the system that owns the parameter:

```python
# Before
set_value("dev1 p2", 4.0)
value = read_value("dev1 p2")

# After
system.Feature.dev1_p2 = 4.0
value = system.Feature.dev1_p2
```

1. Find the system class and parameter declaration that own the column. Use
   `system.<SystemClass>.<parameter>` for an ordinary system. For a stateful
   system, use the generated accessor, for example
   `system.<SystemClass>_<state>.<parameter>`.
2. Replace `set_value(column, value)` with assignment:
   `system.<SystemClass>.<parameter> = value`.
3. Replace `read_value(column)` with a descriptor read:
   `value = system.<SystemClass>.<parameter>`.
4. Use the class-attribute name, not the data-column name, after the accessor.
   For example, the column `dev1 p2` is accessed as `system.Feature.dev1_p2`.
5. Assign a list for a multi-column parameter. Do not assign one scalar per
   column.
6. If `set_value()` or `read_value()` used a numeric index, identify the
   column and its owning system first. There is no index-based replacement.
   For each literal index, determine the column from the data header or the
   `help` output and replace it with the owning accessor and parameter. If the
   index is computed at runtime, keep the deprecated call until removal or
   rewrite the script around explicit named accessors.
7. Do not substitute the internal `system.set_value(index, value)` or
   `system.read_value(index)` methods for the builtins. They bypass the script
   bookkeeping, and the editor cannot validate numeric access.
8. Remove `trigger_value()` calls. There is no replacement. A trigger declared
   for a parameter is executed by `measure_system()` for each measurement
   point. Review any script that relied on an explicit trigger outside a
   measurement.
9. Only replace the bare script builtins. The internal
   `System.set_value()`, `System.read_value()`, and `System.trigger_value()`
   methods are not part of this migration.

## Validation

1. Search the migrated scripts for remaining bare `set_value`, `read_value`,
   and `trigger_value` calls. Numeric calls in particular cannot be checked
   by the editor and must be resolved manually.
2. Open every migrated script and verify that it shows no IDE issues.
3. Compare the resulting data columns and values with a run of the previous
   script when a measurement without hardware risk is possible. Column names
   and units must not change.
