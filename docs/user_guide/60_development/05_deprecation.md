# Deprecation

Software packages evolve over time and our package is no exception.
There will be APIs, configuratons and other things that will be deprecated in the future.
In the next sections, we will explain the lifecycle.

## Python Versions

The currently supported Python versions are also supported by our
software package. End of life Python versions are removed without
further notice.

## The Deprecation Lifecycle

When a feature is replaced, it progresses through three distinct phases across releases.

Assuming the current stable version is **`v8.4.0`**, the deprecation sequence works as follows:

| Version                          | Phase                    |
| :------------------------------- | :----------------------- |
| **`v8.5.0`** _(dev: `8.4.0dev`)_ | **Soft Deprecation**     |
| **`v8.6.0`** _(dev: `8.5.0dev`)_ | **Explicit Deprecation** |
| **`>=v8.7.0`**                   | **Hard Removal**         |

- **Soft Deprecation** The legacy item is marked as deprecated in the reference and migration guides. Editor and type-checker diagnostics flag new use, and `matrix-script` marks deprecated functions in its help output. Authoring APIs produce no runtime notification or Python warning, so existing measurements keep running unchanged. Legacy import paths additionally log one warning per process and show a GUI notification. The replacement API is available.
- **Explicit Deprecation** Runtime notices for the item are escalated to an **explicit alert** that must be dismissed manually, and the release notes call out the item to alert holdouts.
- **Hard Removal** The old item is completely removed from the codebase. Calling it will result in an error.

Please note that GUI notifications overwrite each other and inform the corresponding system programmer of any deprecated items as soon as possible.

## Upgrade Timeline

- **Release Cadence:** We target a minor release (`8.x.0`) every **2 to 3 months**.
- **Migration Window:** Users have a window of approximately **6 months** (spanning two minor versions) between the initial deprecation warning and hard removal at the third released version.
- **Automated Migration Assistance** To simplify upgrades, whenever possible we will release automated tools such as migration skills alongside deprecations to assist you in updating your codebase automatically.

## Deprecated items

| Item                                     | Deprecation | Removal |
| :--------------------------------------- | :----------: | :------: |
| initialized `system`                     |    8.5.0    | >=8.7.0 |
| `root_path` in config                    |    8.5.0    | >=8.7.0 |
| `ntot` in `init_datafile`                |    8.6.0    | >=8.8.0 |
| numpy input to `delta`/`delta3p`         |    8.6.0    | >=8.8.0 |
| numpy return from `loadmatrix`           |    8.6.0    | >=8.8.0 |
| `[matr1x.scripts]` config section        |    8.6.0    | >=8.8.0 |
| legacy import paths (re-export shims)    |    8.6.0    | >=8.8.0 |
| `logging_format` config entry            |    8.6.0    | >=8.8.0 |
| `set_value`/`read_value`/`trigger_value` |    8.7.0    | >=8.9.0 |
| `System.add_dev`/`System.add_param`      |    8.7.0    | >=8.9.0 |
| legacy numbered `.<number>t` sweep files |    8.7.0    | >=9.0.0 |
| `GuiDict` instances in control windows   |    8.7.0    | >=9.0.0 |
[^logfmt]: Removed already in the current `development` version: the entry is
    ignored and triggers a warning for two releases; the warning check itself
    is removed in `>=8.8.0`.

Legacy sweep inputs carry a numbered `.<number>t` suffix, such as `.5t`
or `.9t`, and are replaced by the v8 `.sw8` format. To migrate a sweep,
open it in the Sweep Generator and save it; saving writes `.sw8`. Opening
a legacy sweep shows a five-second soft notice. Legacy inputs are removed
in v9.0.0.

Passing already-created `GuiDict` instances to `ControlWindow` or
`control_main` is deprecated. Pass the `GuiDict` subclass instead, so
the control window creates and owns the panel:

```python
control_main("example", ControlWindow, guidicts=(ExamplePanel,))
```

Legacy instances still work until v9.0.0 and produce a warning in the
log and a five-second soft notice.

## Removed in the current and previous `development` versions

::: {.panel-tabset}

### Current

| Item                                    | Deprecation |              Remedy              |
| :-------------------------------------- | :---------: | :------------------------------: |
| `duplicate_output_to_logfile` migration |    8.4.0    | set it in the `[matr1x]` section |
| `print_to_comment` migration            |    8.4.0    | set it in the `[matr1x]` section |

### 8.5.x

| Item                 | Deprecation |           Remedy           |
| :------------------- | :---------: | :------------------------: |
| `function` in sweep  |    8.0.1    |    use `matrix_script`     |
| SR830 lock in driver |    8.0.1    | use `pymeasure` equivalent |
| `sys` use in systems |    8.0.1    |     rename to `system`     |
| `loadh5matrix`       |    8.1.0    |      use `loadmatrix`      |

:::
