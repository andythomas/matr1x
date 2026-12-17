# HDF5 Data Files

`system_dummy_hdf5.py` demonstrates multidimensional readback and automatic
HDF5 storage. It shows how parameter chunks decide the shape of each stored
data point.

## The complete example

{{< include "../../../matr1x/systems/system_dummy_hdf5.py" lines="16-1000" >}}

## What the file does

`Hdf5` declares one dummy device, `devhdf`, and five readout declarations. The
device address is `"TCPIP::localhost::10010::SOCKET"`; the driver is constructed
only when the measurement opens the system. The `__init__` method records the
source metadata.

The declarations combine scalar parameters with array-valued ones. The array
parameters make the system require HDF5: a chunk size greater than one, a
trailing chunk shape, or nested chunk tuples cannot be represented by the plain
text format. Matrix therefore writes an HDF5 data file automatically. The
module docstring notes that HDF5 has storage overhead and is intended for
measurements that store many values per point.

## The parameter declarations

| Declaration | Columns | `chunks` | Stored shape per point |
|---|---|---|---|
| `devhdfp4_flat` | `devhdfp4_flat` | `4` | One flat group of four values. |
| `devhdfp4_1d` | `devhdfp4_1d` | `(4,)` | One row with four values. |
| `devhdf_p3` | `devhdf p3a`, `devhdf p3b` | `[1, 1]` | Two scalar columns. |
| `devhdfp4_2d` | `devhdfp4_2d` | `(2, 2)` | One two-by-two array. |
| `rand2d` | `rand2d_1`, `rand2d_2` | `[(4, 4), (4, 4)]` | Two four-by-four arrays. |

`devhdfp4_flat` and `devhdfp4_1d` both read the driver's `p4` channel, but
declare different chunk shapes. A chunk of `4` appends four values to one flat
dataset, while `(4,)` adds a trailing dimension so each measurement point
becomes one row of length four. With ten points and four values per point, their
datasets contain `40` values in total, shaped as `(40,)` and `(10, 4)`.

`devhdf_p3` is the only settable declaration. It uses two column names, two
units, two chunk sizes, and two HDF5 dtypes. Its `name` and `unit` entries are
lists, so one Python list value is distributed over the columns `devhdf p3a`
and `devhdf p3b`. The dtype entries `"i8"` apply only to the HDF5 datasets;
plain text files do not use them.

`devhdfp4_2d` uses a system method as its getter. `get_p4` reads the driver's
`p4` channel and reshapes it to the shape given in `getter_kwargs`. The
declaration supplies `(2, 2)`, so each stored point has two trailing
dimensions.

`rand2d` declares two columns and one callable getter,
`numpy.random.random`. The argument in `getter_args` produces an array with a
leading axis of length two; one slice is stored in each of the two columns. Each
column has chunks `(4, 4)`, so ten points produce datasets shaped `(10, 4, 4)`.
The random values make this declaration suitable for testing array storage, not
for a repeatable physical measurement.

## HDF5 storage

The `chunks` entry defines the length or shape of one readback value. A scalar
declaration with `chunks=1` remains compatible with plain text. A larger chunk,
a tuple chunk, or a list of tuple chunks makes the measurement multidimensional
and switches the file format to HDF5.

The HDF5 file contains one dataset per data column. Scalar columns grow along
the measurement-point axis. Tuple chunks add trailing dimensions, for example
`(10, 2, 2)` after ten points. Header metadata and comments are stored alongside
the datasets.

The `dtypes` entry selects the HDF5 storage type, such as `"f8"` for an
eight-byte float or `"i8"` for an eight-byte integer. For multi-column
parameters, `dtypes` is a list with one entry per column. The defaults are
`"f8"` when no dtype is supplied.

## Using the system

Only `devhdf_p3` has a setter. A script writes that parameter and measures each
point:

```python
init_datafile("hdf5_measurement")

for value in range(1, 11):
    system.Hdf5.devhdf_p3 = [value, value + 0.5]
    measure_system()
```

`init_datafile` creates an HDF5 file because the system requires it. Each call
to `measure_system()` appends one point to every dataset. After ten points, the
flat declaration has shape `(40,)`, the one-dimensional declaration has shape
`(10, 4)`, the two-by-two declaration has shape `(10, 2, 2)`, and each random
column has shape `(10, 4, 4)`.

Open the result with `loadmatrix`. With the default output extension, the file
name is `hdf5_measurement.h5.ma8`:

```python
header, data = loadmatrix("hdf5_measurement.h5.ma8")
print(data["devhdfp4_1d"].shape)
```

The generated file name combines the `.h5` marker with the configured output
extension. `loadmatrix` detects the HDF5 format from the file contents and
returns the datasets with their stored dimensions.
