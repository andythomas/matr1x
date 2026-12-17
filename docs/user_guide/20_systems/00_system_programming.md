# System Programming

A system file is a Python module that represents one particular measurement
setup. The matrix measurement suite loads it as a system definition. The
`System` subclass is used automatically when the file is loaded by either
`sweep-generator` or `matrix-script`.

This section gives an overview; the first chapter applies the declarations to
the bundled `system_dummy.py` as a minimal example.

## What a system file declares

A system file has three recurring parts:

1. _One_ local subclass of `System`.
2. Device declarations that describe how to construct instrument drivers.
3. Parameter declarations that define the values a measurement can read or
   write.

A system may also register metadata in its `__init__` method, for example the
source of the setup. Metadata is written to the measurement header, separate from the parameter
columns.

## Declaration and opening

A device declaration records the driver class and its constructor arguments.
The driver is constructed when the measurement opens the system. While the
system is open, accessing the device attribute returns a live driver instance.
After the system is closed, that access raises an error; class access still
returns the device declaration.
