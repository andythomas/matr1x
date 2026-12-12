# Upgrade to v8.7

## Replace `add_dev` and `add_param` with class-variable declarations

`System.add_dev()` and `System.add_param()` are deprecated in 8.7.0 and remain
available until at least 8.9.0. Declare static devices and parameters as class
variables instead. Class-variable declarations also enable dot access in
matrix-script.

Entries created only at runtime cannot be expressed as class variables. Keep
using `add_dev()` or `add_param()` for those entries until a replacement for
runtime registration is available.

## Devices

Before:

```python
from matr1x.core.system import System
from matr1x.devices.dummy import dummy


class Legacy(System):
    def __init__(self):
        super().__init__()
        self.add_dev(
            "dev",
            dummy,
            args=("TCPIP::localhost::10008::SOCKET",),
            kwargs={"p1": 5},
        )
```

After:

```python
from matr1x.core.system import Device, System
from matr1x.devices.dummy import dummy


class Legacy(System):
    dev: Device[dummy] = Device(
        dummy,
        args=("TCPIP::localhost::10008::SOCKET",),
        kwargs={"p1": 5},
    )
```

1. Move each registration from `__init__` into the class body.
2. The attribute name becomes the device key. If the key is already a valid
   identifier, use it unchanged. Otherwise choose a valid attribute name and
   update every parameter path that refers to the old key.
3. Keep `args`, `kwargs`, and `config_params` unchanged. Keep declarations in
   their original order because later devices may reference earlier ones.
4. Replace accesses such as `self.devs["dev"]` with `self.dev` in methods of
   the same class. Do not use another device's key as an attribute.
5. If a valid legacy key differs from the chosen attribute name, pass the key
   explicitly:

   ```python
   instrument: Device[dummy] = Device(
       dummy,
       name="legacy_instrument",
       args=("TCPIP::localhost::10008::SOCKET",),
   )
   ```

## Parameters

Before:

```python
class Legacy(System):
    def __init__(self):
        super().__init__()
        self.add_param("dev_p2", "V", setter=["dev", "p2"], getter=["dev", "p2"])
        self.add_param(
            "dev1 p3",
            "V",
            setter=["dev", "p3"],
            getter=["dev", "p3"],
            dtype="f8",
        )
```

After:

```python
from typing import Any

from matr1x.core.system import Device, Parameter, System
from matr1x.devices.dummy import dummy


class Legacy(System):
    dev: Device[dummy] = Device(dummy, args=("TCPIP::localhost::10008::SOCKET",))

    dev_p2: Parameter[float] = Parameter(
        unit="V",
        setter=["dev", "p2"],
        getter=["dev", "p2"],
    )
    dev1_p3: Parameter[Any] = Parameter(
        name="dev1 p3",
        unit="V",
        setter=["dev", "p3"],
        getter=["dev", "p3"],
        dtypes="f8",
    )
```

1. Move each registration from `__init__` into the class body.
2. The attribute name becomes the column name unless `name=` is supplied. Use
   `name=` when the legacy column name differs from the attribute name. Pass a
   list to `name` and `unit` for a multi-column parameter.
3. Pass the legacy name and unit as constructor arguments. Keep `setter`,
   `getter`, `trigger`, `default`, `chunks`, and the `*_args`/`*_kwargs`
   arguments unchanged.
4. Rename the `dtype` argument to `dtypes`.
5. Declare a parameter without a setter as `ReadOnlyParameter` instead of
   `Parameter`.
6. Annotate the parameter with its element type, for example
   `Parameter[float]`, `Parameter[list[float]]`, or `Parameter[str]`. Use
   `Parameter[Any]` when the element type is not known.
7. Update method bodies that use `self.devs["dev"]` to use `self.dev`.
8. If a parameter is added dynamically under a name computed at runtime, keep
   `add_param()` for now and migrate it when runtime registration is replaced.

## Validation

1. Search the migrated system files for remaining `add_dev` and `add_param`
   calls. Only runtime-created entries should remain.
2. Run `ty check` and resolve any descriptor annotation or attribute errors.
3. Open every migrated system in matrix-script and verify that the merged
   accessors are available, i.e. the IDE shows no issues when writing
   for example `system.Legacy.dev_p2`.
4. Verify that the data columns and units are unchanged.
