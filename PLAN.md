# Matrix Analyzer — Design and Build Plan

A new GUI application for scientific data analysis, complementing
`matrix-preview` (quick visualization) with a tool for real data
science: publication-quality viewgraphs, reproducible analysis and —
in a later version — exportable marimo notebooks.

Working title: **matrix-analyzer** (entry point `matrix-analyzer`,
module `matr1x.apps.matrix_analyzer`).

---

## 1. Goals and Non-Goals

### Goals (version 1)

1. **Modular data loading.** The app can open `.ma8` files, but the
   loader itself is a plugin. External files/packages can register
   additional file formats without touching the application code.
2. **Scientific plotting.** Loaded data can be shown as a
   publication-quality viewgraph.
3. **Scriptable core.** Every action performed via the GUI (load,
   select columns, plot, style, ...) is also available as a plain
   Python API call. The GUI is a thin layer on top of this API.
4. **Recordable sessions.** The sequence of actions is recorded
   internally as a _journal_, so a later version can export the
   journal as a marimo notebook for interactive, reproducible
   analysis; a flat Python script rendering of the same journal
   remains available as a secondary form.

### Non-Goals (version 1)

- Notebook export UI (the journal is built in from day one, the
  export buttons come later).
- Command-line execution of the exported artefact as a supported
  mode. The deliverable is a marimo notebook that runs in the
  browser under marimo.
- Static figure files written from an exported notebook: replaying
  the journal produces the figure on screen, and writing PDF/SVG
  files stays a GUI action (see 3.3).
- Data _editing_ (fitting, filtering, arithmetic). The command
  architecture is designed so these can be added as commands later.
- Live/updating data (that remains `matrix-preview` territory).

---

## 2. Architecture Overview

The central design decision is a strict three-layer split:

```mermaid
graph TD
    GUI[GUI shell - PySide6 MainWindow, menus, dialogs]
    SESSION[AnalysisSession - headless Python API + journal]
    PLUGINS[Loader plugins - matrix loader built-in, external formats]
    MODEL[Data model - Dataset with polars DataFrame, FigureSpec]
    BACKEND[Plot backend - matplotlib Figure]

    GUI -->|calls only| SESSION
    SESSION --> PLUGINS
    SESSION --> MODEL
    SESSION --> BACKEND
```

**Rule: the GUI never touches data or the plot directly.** A menu
click translates into exactly one `AnalysisSession` method call. The
session executes the operation, appends it to the journal, and emits
a change notification the GUI listens to. This single rule is what
makes GUI use and scripting equivalent — a batch script is simply
the same sequence of session calls without the GUI.

### Proposed package layout

The application logic lives in its own subpackage; the file in
`apps/` is the thin GUI entry point, consistent with how the other
tools are launched (compare `matr1x/apps/preview.py`):

```
matr1x/
├── analyzer/
│   ├── __init__.py         # re-exports AnalysisSession, Dataset
│   ├── model.py            # Dataset, ColumnInfo dataclasses
│   ├── session.py          # AnalysisSession: the headless API
│   ├── journal.py          # ActionRecord, Journal
│   ├── export.py           # Journal -> script / marimo notebook
│   ├── loaders/
│   │   ├── __init__.py     # LoaderRegistry, discovery
│   │   ├── base.py         # DataLoader protocol
│   │   └── matrix.py      # built-in matrix loader (.ma6/.ma7/.ma8)
│   └── plotting.py         # FigureSpec -> matplotlib Figure
└── apps/
    └── matrix_analyzer.py  # PySide6 app, main(), MainWindow
```

`matr1x.analyzer` is Qt-free and depends only on the core layer
(`matr1x.core.eval.loadmatrix`). It enters the import-linter
contracts in `pyproject.toml` as an additional Qt-free layer
directly above `matr1x.core` (add it to the `layers` contract and
to the `forbidden` Qt contract); the new entry point
`matr1x.apps.matrix_analyzer` is added to the "entry points are
independent" contract.

`matr1x.analyzer` imports matplotlib through the object-oriented API
only (`Figure`, `Axes`, no `pyplot`), so rendering is headless and
selects no global backend. The Qt canvas backend (`backend_qtagg`)
is imported exclusively by `matr1x/apps/matrix_analyzer.py`.

---

## 3. Design Decisions

### 3.1 Plot backend — **decided: matplotlib**

Requirements: **publication-quality 2D** first class (vector
PDF/SVG/EPS with embedded fonts), **3D data** supported as static
viewgraphs, **very large datasets** (10⁵–10⁶+ points) rendered
without freezing the GUI, native Qt embedding, native notebook cell
output, and headless rendering for tests.

Candidates:

|                                | matplotlib                                      | Altair                                     | Bokeh                             | VisPy / fastplotlib       | pyqtgraph (+GL)            |
| ------------------------------ | ----------------------------------------------- | ------------------------------------------ | --------------------------------- | ------------------------- | -------------------------- |
| Publication quality 2D         | **excellent** (PDF/SVG/EPS, embedded fonts)     | good (Vega-Lite, browser print)            | good (browser print)              | poor                      | limited                    |
| LaTeX/math in labels           | yes (mathtext/usetex)                           | no                                         | no                                | no                        | no                         |
| Large 2D data                  | good for static; sluggish interactively at 10⁶  | poor — full data as JSON, CPU rendering     | poor — CPU rendering              | excellent (GPU, 10⁷+)     | excellent (native)         |
| 3D                             | `mplot3d`: good static, interaction weak        | no                                         | no                                | excellent                 | good (`GLViewWidget`)      |
| Embedding in Qt                | **native canvas** (`FigureCanvasQTAgg`)         | web view required                          | web view required                 | native                    | native                     |
| Notebook (3.8)                 | **native cell output in marimo**                | `mo.ui.altair_chart`                       | not applicable                    | poor                      | poor                       |
| Declarative / fit with journal | own spec layer (`FigureSpec`, 3.5)              | chart spec                                 | own spec layer                    | own spec layer            | own spec layer             |
| Headless rendering             | first class (`Agg`, no extra runtime)           | browser engine needed                      | browser engine needed             | needs GPU/EGL — fragile   | offscreen Qt — clunky      |
| Dependency status              | already declared by the `mcp` extra             | new package                                | new package                       | new package               | **already a core dependency** |

**Decision: matplotlib (`>= 3.6`, the pin already declared by the
`mcp` extra) as the single backend.** It is the strongest fit on
every requirement that matters here, and it introduces no new
dependency family: the suite already renders matplotlib figures in
`matr1x/apps/mcp.py`.

- Render through the object-oriented API (`Figure`/`Axes`), never
  `pyplot`, so `matr1x.analyzer` stays Qt-free and free of global
  backend state.
- GUI: `FigureCanvasQTAgg` + `NavigationToolbar2QT` — a native
  canvas with pan/zoom and view state that survives session updates
  (Step 9).
- Notebook: marimo renders the same `Figure` natively as cell output
  (3.8).
- Headless tests and batch-style replays: `Agg` canvas, no display
  needed.
- Export: `fig.savefig(path)` writes PDF/SVG/EPS/PNG with no extra
  package and no browser runtime.

_Accepted limitations_ (explicitly signed off):

- **3D exploration is weak.** `mplot3d` has no depth buffer and
  redraws slowly on rotate/zoom. 3D is supported for _static_
  viewgraphs (`plot_surface`, `plot_wireframe`, 3D scatter), not for
  exploration; `matrix-preview` (pyqtgraph) remains the fast-look
  tool.
- **Interactive performance at 10⁶ points is sluggish** in the GUI
  canvas. Interactivity belongs to the exported notebook, where
  widget changes re-render server-side; acceptable for
  selection-before-plot workflows, not for live scrubbing.
- **No hover read-out, legend toggling or lasso selection** in the
  GUI canvas. Its role is to show the figure, not to interrogate it.

_Rejected:_ Altair (large data, no 3D), Bokeh (no 3D),
VisPy/fastplotlib (print quality, maturity, headless export),
pyqtgraph as the viewgraph backend (cannot produce the print quality
this app exists for, and `matrix-preview` already covers fast
preview), and a hybrid matplotlib-for-2D + pyqtgraph-for-3D split
(two render paths behind `FigureSpec` for a limitation that is
accepted instead).

### 3.2 Loader plugin mechanism

A loader is anything satisfying this protocol (in
`analyzer/loaders/base.py`):

```python
class DataLoader(Protocol):
    """A data format that matrix-analyzer can open."""

    name: str                    # "Matrix ASCII data"
    suffixes: tuple[str, ...]    # (".ma6", ".ma7", ".ma8")

    def sniff(self, path: Path) -> bool:
        """Return True if this loader can read the file."""

    def load(self, path: Path) -> Dataset:
        """Read the file and return a Dataset."""
```

Two mechanisms were considered:

- **(a) A plugin directory scan** (`~/.config/matr1x/analyzer/`, a
  package entry folder). Simple, but silently picks up stale files,
  gives no version or dependency metadata, and duplicates an
  existing repo-wide pattern.
- **(b) Python entry points** (`importlib.metadata`), already used in
  the repo for related extensions and carrying name, version and
  distribution metadata for free.

**Decision: (b) entry points only**, group
`matr1x.analyzer.loaders`. Discovery is defensive: a plugin that
fails to import logs a warning and is skipped, never taking the app
down. First registration wins on suffix conflicts; the built-in
matrix loader registers `.ma6/.ma7/.ma8` (decision #5, section 5).

### 3.3 Making GUI actions scriptable and recordable — **decided: (b)**

Options considered:

- **(a) Command pattern with command classes** — one class per
  action with `execute()`/`undo()`. Maximum flexibility (undo!), but
  a lot of boilerplate.
- **(b) Recorded API calls (recommended)** — `AnalysisSession`
  exposes plain methods; a decorator records each call (name +
  arguments) into the journal.
- **(c) Post-hoc export of GUI state** — no recording, serialize the
  end state. Cannot reproduce _sequences_ (requirement says
  "sequence ... exportable"), rejected.

**Decision: (b)**, because the session methods _are_ already the
batch API — there is nothing extra to learn, and export is a
mechanical translation. Undo/redo is **not** a v1 requirement;
replay-based undo ("replay journal minus last entry") remains a
cheap later addition as long as sessions stay deterministic.
Sketch:

```python
class AnalysisSession:
    @recorded
    def load(self, path: str | Path, loader: str | None = None) -> str:
        """Load a file, return the dataset id."""

    @recorded
    def plot_xy(self, dataset: str, x: str, y: str, *, axes: int = 0) -> None:
        """Add an x/y trace to the figure."""

    @recorded
    def set_labels(self, *, xlabel: str = ..., ylabel: str = ..., title: str = ...) -> None: ...

    @recorded
    def set_scale(self, *, xlog: bool = ..., ylog: bool = ...) -> None: ...

    def save_figure(self, path: str | Path) -> None:
        """Write the figure; not recorded — it changes no session state."""
```

The `@recorded` decorator appends an `ActionRecord(method, args,
kwargs)` to `session.journal`. Constraint for all recorded methods:
**arguments must be plain, serializable values** (str, numbers,
bools, paths) — never Qt objects or ndarrays — otherwise the later
export cannot round-trip them.

`save_figure()` is deliberately **not** recorded. Writing a file is a
terminal side effect, not session state: a reactive notebook
re-executes cells, so an emitted save cell would rewrite the figure
on every re-run (3.8). Export stays a GUI action.

Recording is a session-level switch: `AnalysisSession(record=False)`
still exposes the full API and updates the figure, but appends
nothing to the journal. Exported notebooks replay through such a
session, because a reactive notebook re-executes cells — replay must
never extend the journal it was rendered from (3.8).

The eventual export (v2) then renders:

```python
from matr1x.analyzer import AnalysisSession

session = AnalysisSession()
ds = session.load("sample_042.ma6")
session.plot_xy(ds, x="B_field", y="R_xx")
session.set_labels(xlabel="B (T)", ylabel="R (Ohm)")
# GUI only, never journaled: session.save_figure("sample_042.pdf")
```

The export renders the same calls as a marimo notebook (3.8); the
flat script below remains available as the secondary form, a
single-file view of the same sequence.

### 3.4 Data model — polars DataFrame as the tabular core

**Decision: once loaded, data lives in a polars DataFrame**, not in
raw numpy dicts.

_Why polars fits here:_

- **Made for the analysis commands to come.** The v2+ roadmap
  (filter, derive columns, group/aggregate) maps directly onto
  polars expressions, which are composable and cheap to record in
  the journal as strings/parameters. Multi-threaded and
  lazy-capable, so "very large datasets" stay responsive.
- **Cheap boundaries.** Arrow-backed memory: `df.to_numpy()` /
  `df[col].to_numpy()` is zero-copy for contiguous numeric columns,
  so handing data to the render layer costs nothing. matplotlib
  needs no polars-specific support because the render layer always
  goes through `to_numpy()`. Wrapping `loadmatrix()` output is a
  one-liner (`pl.DataFrame(dict_of_arrays)`).
- Modern, actively developed, binary wheels for all platforms,
  supports Python ≥ 3.10 (repo minimum).

_Costs / caveats:_

- polars is already a core dependency (the `loadmatrix` reader in
  `matr1x/core/eval.py` uses it), so this adds nothing to the
  dependency list. The conversion happens once, in the loader — no
  other code needs to change.
- polars carries no unit metadata — units stay in a parallel dict
  (as already planned).
- **DataFrames are 2D-tabular; "3D data" needs a convention.**
  Gridded data (e.g. a map z(x, y) from a two-axis sweep) is stored
  in **long format** — columns `x`, `y`, `z`, one row per point —
  which polars handles efficiently, and which the render layer
  pivots to a grid on demand (`df.pivot(...)` → 2D array; the pivot
  result can be cached in the render layer). This keeps a _single_
  data model instead of a parallel `GridDataset` class. Should true
  N-D volumetric data appear later, an `xarray`-based dataset
  variant can be added behind the same `Dataset` interface.

```python
MetadataValue = (
    str | int | float | bool | None | list["MetadataValue"] | dict[str, "MetadataValue"]
)


@dataclass(frozen=True)
class Dataset:
    dataset_id: str                    # journal-stable reference
    source: Path
    data: pl.DataFrame                 # columns incl. long-format 3D data
    units: Mapping[str, str]           # column name -> unit
    metadata: Mapping[str, MetadataValue]  # free-form (matrix formats: HeaderDict)
```

Datasets are immutable in v1 (polars operations return new frames,
which matches this naturally); future analysis commands derive _new_
datasets (functional style), which keeps journal replay
deterministic. The session holds `dict[str, Dataset]` — multiple
files can be open, addressed by their `dataset_id` in every recorded
call (never by Python object reference).

Dataset ids must be **unique within a session**. A loader only
_proposes_ an id (`MatrixLoader` uses the filename stem); the session
uniquifies the proposal in `load()` before storing the dataset, so
two files sharing a name — or the same file loaded twice — coexist
(implemented in Step 6). Recorded calls always carry the final,
uniquified id, which `load()` returns.

### 3.5 Plot description: `FigureSpec`

The session does not push pixels; it maintains a declarative
`FigureSpec` (traces, labels, scales, subplot grid, ...).
`plotting.py` renders a `FigureSpec` into a matplotlib `Figure`
through the object-oriented API, so the same object serves the GUI
canvas (Step 9), marimo cell output (3.8) and headless tests
(`Agg`). Keeping rendering out of the recorded layer is what makes
journal replay deterministic and scripting equivalent to GUI use.
Figure styling is a named house style, shared with the MCP server's
plotting module, rather than a per-backend template.

### 3.6 Optional dependencies during development — **decided**

While matrix-analyzer is under development, everything it — and
only it — needs stays out of the core dependency list. All new
packages go into an optional extra in `pyproject.toml` (the repo
already uses this pattern for `elab`, `mcp`, `ppms`):

```toml
[project.optional-dependencies]
analyzer = [
    "matplotlib >= 3.6",
]
```

`polars` needs no entry here: it is already a core dependency of
`matr1x.core.eval.loadmatrix`. `matplotlib` introduces no new
dependency family either — the `mcp` extra already declares it with
the same pin — but the analyzer names it explicitly so
`pip install matr1x[analyzer]` is self-contained. `marimo` joins
the same extra in Step 11 for notebook export; it requires
Python ≥ 3.11, which the repo already does (≥ 3.11.5).

Installed via `pip install matr1x[analyzer]`. Rules that follow:

- **Guarded imports at the entry point.** The `matrix-analyzer`
  console entry is always registered, so `main()` (and the test
  suite) must fail gracefully: catch `ImportError` for the extra's
  packages and show a clear message (GUI dialog / stderr) naming
  `pip install matr1x[analyzer]`.
- **No Qt or GUI imports in `matr1x.analyzer`.** The analyzer imports
  matplotlib's OO API only; `backend_qtagg` is imported by
  `matr1x/apps/matrix_analyzer.py` alone. Nothing outside
  `matr1x/analyzer/` and `matr1x/apps/matrix_analyzer.py` may import
  the extra's packages, so all other apps keep working on a base
  install; `ruff`/CI keep this honest because the core test
  environment installs only the base dependencies.
- **Tests skip, not fail**, when the extra is absent:
  `pytest.importorskip("matplotlib")` at module level in analyzer
  test files (polars is a core dependency and always installed; the
  notebook round-trip test additionally skips without marimo).
- **Notebook export needs no marimo import.** `journal.to_notebook()`
  only emits text, so it works on a plain `analyzer` install; only
  *running* a notebook needs marimo (3.8), and its round-trip test
  skips without it.

Whether the extras are folded into the core dependencies once the
app stabilizes is deferred to a later release decision.

### 3.7 Reuse of existing infrastructure

Follow `matr1x/apps/preview.py` as the reference implementation for
the shell, importing from the canonical modules below (the
backwards-compatibility shims in the package root — `matr1x.gui_util`,
`matr1x.eval`, ... — must not be used):

- Shell/app: `MApplication`, `AboutBox`, `SaferQSettings` from
  `matr1x/gui/app.py`; `MMainWindow`, `MToolBar`, `check_config`
  from `matr1x/gui/shared.py`.
- Window helpers: `LoggingWindow` from `matr1x/gui/logging.py`;
  `LogWindowMixin`, `FileDropMixin` from `matr1x/gui/mixins.py`;
  `get_matrix_icon` from `matr1x/gui/helpers.py`; `MetaViewerWidget`
  from `matr1x/gui/meta_viewer.py`.
- Error handling: `install_error_handler` from
  `matr1x/core/error_handling.py`.
- Plotting style: the analyzer's house style extends the
  `_PLOT_STYLE`/`plot_ma8` conventions in `matr1x/apps/mcp.py`, so
  MCP output, GUI viewgraphs and notebook figures look alike.
- Desktop integration: `matr1x/apps/post_install.py` (new icon
  `matr1x-matrix-analyzer.png` in `matr1x/apps/icons/`).

### 3.8 Journal export — **decided: marimo notebooks**

The journal (3.3) is the recorded sequence of session calls, so
exporting it means rendering one call per entry into executable
code. The export is a **marimo notebook**: a plain `.py` file
(`app = marimo.App()`, cells as `@app.cell` functions), which is
git-friendly, opens in the marimo editor and runs in the browser via
`marimo edit`/`marimo run`. The notebook is the deliverable in its
own right; it is opened in marimo, not executed from a command line.

Interactivity lives in marimo, not in the plot backend: widgets
(`mo.ui.slider`, `mo.ui.range_slider`, `mo.ui.dropdown`,
`mo.ui.table`, ...) subset or re-style the data, and marimo
re-renders the dependent cells. That split is why the GUI canvas is
view-only and matplotlib's own interactivity is not required (3.1).

_How the journal maps onto cells:_

- Each `ActionRecord` renders as one `session.<method>(...)` call;
  entries are grouped into a handful of cells (setup, loads,
  traces, styling, display), not one cell per entry, so the notebook
  stays readable. A leading markdown cell carries the source
  files, timestamps and the session that produced it.
- Dataset references stay **strings**: `plot_xy("sample-2", ...)`.
  Recording (Step 6) uniquifies ids into names that are not valid
  Python identifiers, so synthesizing variables would need a
  mangling scheme with no benefit — calling the API verbatim is
  exactly what the journal is.
- Cells share one session object, so marimo's dependency graph
  collapses into the journal's order and replay stays
  deterministic.
- The session must run with recording off (3.3): a reactive
  notebook re-executes cells when its inputs change, and replay
  must not append duplicates to the journal it was rendered from.
- Plain cell output displays the rendered matplotlib `Figure`;
  marimo renders it natively as cell output. The figure cell is the
  last cell.
- `save_figure` is never journaled (3.3), so the emitted notebook
  contains no file-writing cell. In a reactive notebook such a cell
  would rewrite the PDF on every re-execution — a side effect that
  belongs to the GUI's Export Figure action, not to the DAG. A user
  who wants a file writes `fig.savefig(...)` in their own cell.

_Notebook behaviour:_ opening the file in marimo (or `marimo run`)
shows the figure and lets the user drag widgets to re-render it. The
exported notebook therefore carries no runtime requirement beyond
matplotlib, which the `analyzer` extra already provides.

_Costs:_ the generator writes marimo's cell syntax, which is not a
frozen format and moves with releases. Mitigation: pin the version
floor (`marimo >= 0.26`), emit a deliberately minimal notebook (no
clever DAG tricks, explicit `return`s), and let the round-trip test
(Step 11) catch format drift. marimo is also a fast-moving
dependency (~monthly releases) with a sizeable server stack, but it
joins the single `analyzer` extra (3.6) so the app has one
installable extra.

_Rejected — hand-emitted Jupyter notebooks (`.ipynb`):_ nbformat
is a stable, specified format, but emitting it duplicates the
built-in `marimo export ipynb` conversion, adds `nbformat` (plus
`nbclient`/Jupyter to run or validate), and forfeits the reactive
widgets and native figure rendering that make notebooks worth
exporting. Jupyter-only colleagues derive the `.ipynb` from the
notebook, one CLI command away.

_Script export stays_ as a secondary renderer over the same journal
(`journal.to_script()`, 3.3), giving the flat form directly and via
`marimo export script`. Export code lives in a Qt-free, marimo-free
module (`analyzer/export.py`): it only emits text, so both renderers
work on a plain `analyzer` install.

---

## 4. Build Steps

Each step leaves the repository in a working, testable state. Run
`ruff format`, `ruff check`, `ty check`, and `pytest` after every
step.

**Typing rule.** Use strict, runtime-evaluable annotations. Do not
add `from __future__ import annotations`; concrete built-in generic
and union syntax is available on Python 3.10+. Avoid `Any` and
`object`: model values with concrete types or recursive aliases
where the data is genuinely free-form (e.g. `MetadataValue` for
file metadata). Keep `ty check` clean.

### Step 1 — Scaffold the application shell

- Create the `matr1x/analyzer/` subpackage (empty modules with
  docstrings) and add it and the entry point to the import-linter
  contracts (section 2).
- Create `matr1x/apps/matrix_analyzer.py` with a `MainWindow`
  (based on `MMainWindow`) and `main()`, following the structure of
  `matr1x/apps/preview.py` (window title/icon, `MApplication`,
  logging window, quit/settings actions, Windows `AppUserModelID`).
- Register `matrix-analyzer = "matr1x.apps.matrix_analyzer:main"`
  under `[project.gui-scripts]` and create the `analyzer` optional
  extra in `pyproject.toml` with `matplotlib >= 3.6` (section 3.6),
  including the guarded-import error message in `main()`.
- Test: `tests/apps/test_matrix_analyzer_gui.py` — window starts
  and is visible (pattern of `tests/apps/test_matrix_preview_gui.py`,
  using `qtbot`/`qapp`); module-level skip if the extra is not
  installed (3.6).

**Deliverable:** an installable app that opens an empty window.

### Step 2 — Data model

- `polars` is already a core dependency, so no `pyproject.toml`
  change is needed for this step (section 3.6).
- Implement `Dataset` (and `ColumnInfo` if needed) in
  `analyzer/model.py` as frozen dataclasses around a
  `pl.DataFrame` (section 3.4).
- Pure Python, no Qt imports — enforce this for everything outside
  `apps/matrix_analyzer.py` (import-linter contract, section 2).
- Test: construction, immutability, column/unit access, long-format
  3D convention (pivot round-trip).

### Step 3 — Loader protocol, registry, and the matrix module

- `analyzer/loaders/base.py`: `DataLoader` protocol +
  `LoaderError`.
- `analyzer/loaders/matrix.py`: `MatrixLoader` wrapping
  `matr1x.core.eval.loadmatrix`, converting the returned column
  dict into a `pl.DataFrame` and mapping `HeaderDict` (from
  `matr1x.core.eval`) into `Dataset.metadata`/`units`. Registers
  all matrix suffixes `.ma6/.ma7/.ma8` (decided, 3.2).
- `analyzer/loaders/__init__.py`: `LoaderRegistry` with
  `register()`, `loader_for(path)`, `file_dialog_filter()`.
- Test: load the existing ma8/ma6 test fixtures in `tests/data/`
  (`ARMR.ma6`, `random_test.ma8`, `random_test.h5.ma8`, ...)
  through the registry; unknown suffix raises a clear
  `LoaderError`.

**Deliverable:** `LoaderRegistry` opens matrix files headlessly.

### Step 4 — Plugin discovery

- Entry-point discovery via `importlib.metadata.entry_points(
group="matr1x.analyzer.loaders")`; add the matrix loader entry point to
  `pyproject.toml` (section 3.2). Entry points only —
  no plugin-directory scan (decided, 3.2).
- Defensive loading: a broken plugin logs a warning and is skipped,
  never crashes the app.
- Test: register a dummy loader (e.g. a `.csv` loader defined in the
  test) and verify discovery, precedence, and the broken-plugin
  path.

**Deliverable:** external packages can add formats; the matrix loader
is provably "just another module".

### Step 5 — Headless session with journal

- `analyzer/journal.py`: `ActionRecord` (frozen dataclass: method
  name, args, kwargs, timestamp) and `Journal` (append, iterate,
  clear).
- `analyzer/session.py`: `AnalysisSession` with the `@recorded`
  decorator and the first methods: `load()`, `close_dataset()`,
  accessors for datasets/columns (accessors are _not_ recorded —
  only state-changing operations are).
- A Qt-free observer hook (`session.changed: list[Callable]` or
  similar) so the GUI can subscribe without the session importing
  Qt.
- Recording is switchable: `AnalysisSession(record=False)` keeps
  the API and figure updates intact but appends nothing — required
  for notebook replay (3.8).
- Test: pure pytest, no GUI — load a file, inspect the journal,
  verify argument serializability, and check that `record=False`
  leaves it empty.

**Deliverable:** the scripting API exists and records itself.

### Step 6 — Unique dataset ids

Loading two files that share a filename stem (e.g. `data.ma6` from
two directories) currently overwrites the first dataset, because
`MatrixLoader` proposes `dataset_id = path.stem` and the session
stores by that id. Multi-file figures (steps 7–9) require that
subsequent loads never clobber open datasets (section 3.4):

- The session — not the loader — owns id assignment:
  `AnalysisSession.load()` treats the loader-provided id as a
  proposal and uniquifies it against the open datasets (append
  `-2`, `-3`, ...) via `dataclasses.replace` on the frozen
  `Dataset`. Loading the same file twice yields two independent
  datasets.
- The `DataLoader` protocol, `Dataset` model, and all existing
  loader code stay unchanged — this is purely a session concern.
- The final id is the return value of `load()` and the id used in
  every recorded call, so journals stay unambiguous and replay
  stays deterministic (section 3.3).
- Test: load two same-stem files (and the same file twice) — both
  datasets stay open under distinct ids; journal replay against a
  fresh session reproduces the same ids.

**Deliverable:** any set of files can be open simultaneously
without id clashes.

### Step 7 — GUI file loading

- Wire `MainWindow` to a session instance: File → Open (dialog
  filter from `LoaderRegistry.file_dialog_filter()`), drag & drop
  via `FileDropMixin`, recent files via `SaferQSettings`.
- Opening a file **adds** a dataset — it never closes or replaces
  datasets that are already open; loading several files
  subsequently is the normal workflow.
- Dataset panel (dock widget): list of _all_ open datasets and
  their columns with units; metadata display can reuse
  `MetaViewerWidget` from `matr1x/gui/meta_viewer.py`.
- Every UI path calls `session.load()` — nothing else.
- Test: `qtbot` test that opens two fixture files via
  `main_window.session.load(...)` and checks that the dataset
  panel lists both.

**Deliverable:** files can be opened from the GUI.

### Step 8 — Plotting core (`FigureSpec` + matplotlib)

- `matplotlib >= 3.6` is already declared by the `analyzer` extra
  (Step 1); it is the same pin the `mcp` extra declares.
- `analyzer/plotting.py`: `FigureSpec`/`TraceSpec` dataclasses and
  `render(spec, datasets) -> matplotlib.figure.Figure`, built with
  the object-oriented API (`Figure.subplots`/`add_subplot`), never
  `pyplot`, so the module stays Qt-free and selects no global
  backend. Define the house style (fonts, tick style, colorway,
  shared with `matr1x/apps/mcp.py`) so viewgraphs look consistent.
  Trace types for v1: 2D line/scatter, heatmap (`pcolormesh` or
  `imshow`), and 3D surface/scatter for long-format 3D data
  (`plot_surface`, `plot_wireframe`, `scatter`; pivot on render,
  section 3.4).
- Every `TraceSpec` references its data by dataset id: one figure
  freely combines traces from several datasets — in particular a
  viewgraph with one plot from each of two loaded files, either
  overlaid on one axes or on two subplots (decision #6, section
  5). Default trace names include the dataset id so same-named
  columns from different files stay distinguishable in the legend.
- Session methods: `plot_xy()`, `plot_map()` (3D/heatmap),
  `clear_figure()`, `set_labels()`, `set_scale()`, `set_limits()`,
  `save_figure()` — all `@recorded` except `save_figure()`, which is
  a file-writing side effect and never enters the journal (3.3,
  3.8). `set_labels()`/`set_scale()`/`set_limits()` gain an optional
  `axes: int = 0` keyword to address subplots — a purely additive
  extension, the step-5 stub signatures remain valid.
- Test: headless (`Agg`) — build a spec via session calls, render,
  assert on figure contents (axes labels, number of lines and
  collections); load two fixture files and assert one figure
  carries a trace from each (overlay and two-subplot variant);
  `save_figure()` writes a tmp PDF via `fig.savefig` with no
  optional runtime.

**Deliverable:** full analysis workflow works from a Python prompt —
this is the acceptance test for the "scriptable" requirement.

### Step 9 — GUI plotting

- Embed the plot as central widget: a `QWidget` hosting a
  `FigureCanvasQTAgg` plus `NavigationToolbar2QT`
  (`matplotlib.backends.backend_qtagg`), a native canvas with
  pan/zoom. On session change notification replace the canvas'
  figure and redraw with `canvas.draw_idle()`, so the current view
  state survives an update.
- Plot controls dock: a **dataset selector** (combo box listing
  all open datasets, kept in sync with the dataset panel), x/y
  column combo boxes (repopulated when the selected dataset
  changes), add-trace button, log-scale checkboxes, label/title
  fields. Add-trace always targets the selected dataset, so traces
  from different files can be combined in one viewgraph without
  closing anything.
- All controls call session methods only; controls also _reflect_
  session state so scripted changes show up in the GUI.
- File → Export Figure (PDF/SVG/PNG) calls `session.save_figure()`,
  which writes through `fig.savefig` and needs no optional package.
- Test: `qtbot` — load two fixtures, add one trace from each via
  the widgets, assert the canvas' matplotlib `Figure` holds two
  lines and the journal contains two `load` and two `plot_xy`
  records with distinct dataset ids.

**Deliverable:** requirement 2 complete; every GUI action is in the
journal.

### Step 10 — Polish and integration

- Journal viewer dock (read-only list of recorded actions) — cheap
  to build, makes the recording concept visible and debuggable, and
  is the natural place for the future "Export as script…" /
  "Export as notebook…" buttons.
- Icon + desktop integration in `matr1x/apps/post_install.py`
  (Linux/macOS/Windows sections, mimetype association for ma6
  optional — `matrix-preview` stays the double-click default).
- Documentation: user page under `user_guide/`, changelog entry via
  `templates/CHANGELOG.md.j2`.

### Step 11 (later version) — Notebook and script export

- Add `marimo >= 0.26` to the `analyzer` extra (3.6).
- `analyzer/export.py`: `journal.to_notebook() -> str` (section
  3.8) and `journal.to_script() -> str` (section 3.3), both
  rendering the same `Journal`; plus "Export as script…" /
  "Export as notebook…" in the journal dock (Step 10). Neither
  renderer emits a `save_figure` entry (3.3).
- Notebook round-trip test: record a session, export, run the
  emitted notebook in a subprocess — a marimo notebook is a plain
  `.py` file, so the test harness executes it with `python nb.py` —
  and compare the figure rendered by the resulting session against
  the recorded session. Module-level `pytest.importorskip("marimo")`
  (3.6).
- Script round-trip test: record, export, `exec` against a fresh
  session, compare the final `FigureSpec`. Journals are not
  compared because replay runs with recording off (3.3).
- Follow-ups enabled by this design: parameterized notebook runs
  (one notebook, many files, `mo.ui.text`/`mo.ui.file` inputs),
  `marimo export ipynb`/`html` for hand-off, replay-based undo,
  session save/restore.

---

## 5. Decisions and Open Questions

| #   | Topic                    | Status                                                                                                                                                          |
| --- | ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Name                     | **decided:** `matrix-analyzer`                                                                                                                                  |
| 2   | Plot backend (3.1)       | **decided:** matplotlib (`matplotlib >= 3.6`, same pin as the `mcp` extra); `FigureCanvasQTAgg` in the GUI, `Agg` headless; Altair/Bokeh/VisPy rejected, pyqtgraph stays with `matrix-preview` |
| 3   | Plugin mechanism (3.2)   | **decided:** entry points only, no plugin-directory scan                                                                                                        |
| 4   | Recording approach (3.3) | **decided:** recorded API calls (option b); `save_figure()` not recorded; undo/redo deferred, replay-based undo possible later                                    |
| 5   | Matrix suffixes (3.2)    | **decided:** one loader registering `.ma6/.ma7/.ma8`, mirroring the rest of the repo                                                                            |
| 6   | Multiple figures         | **decided:** see below                                                                                                                                          |
| 7   | Data model (3.4)         | **decided:** polars DataFrame inside `Dataset`; 3D/gridded data in long format, pivot on render                                                                 |
| 8   | Dependencies (3.6)       | **decided:** all optional packages live in the single `analyzer` extra (`matplotlib`, and `marimo` from Step 11); core stays untouched|
| 9   | Multi-file figures (3.4) | **decided:** session uniquifies loader-proposed dataset ids (Step 6); traces reference datasets by id, so one figure mixes files                                 |
| 10  | Journal export (3.8)     | **decided:** native marimo notebook as the export (`marimo >= 0.26`, added to the `analyzer` extra), flat script as secondary renderer; `save_figure` never journaled; hand-emitted `.ipynb` rejected |
| 11  | Interactivity / 3D (3.1) | **decided:** accepted limitations — matplotlib `mplot3d` is static for exploration, interactive play lives in marimo widgets, `matrix-preview` stays the fast-look tool |

**Decision for #6 (multiple figures):**
v1 uses _one figure per window_, where the figure may contain
multiple axes/subplots (`FigureSpec` holds a subplot grid, rendered
as a matplotlib subplot grid via `Figure.subplots`/`add_subplot`;
the `axes` argument of `plot_xy()` addresses them). Several
independent figures are achieved by opening several windows — each
`MainWindow` owns one session, mirroring how `matrix-preview` spawns
new instances. True multi-figure sessions (one journal driving
several figures) can be added later by giving recorded plot commands
a `figure` id parameter, which the current API design does not
preclude.

All design questions are now settled — implementation can start at
Step 1.
