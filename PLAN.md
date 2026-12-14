# Matrix Analyzer — Design and Build Plan

A new GUI application for scientific data analysis, complementing
`matrix-preview` (quick visualization) with a tool for real data
science: publication-quality viewgraphs, reproducible analysis and —
in a later version — exportable batch scripts.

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
   analysis and as a plain Python script for batch processing.

### Non-Goals (version 1)

- Notebook/script export UI (the journal is built in from day one,
  the export buttons come later).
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
    PLUGINS[Loader plugins - ma6 built-in, external formats]
    MODEL[Data model - Dataset with polars DataFrame, FigureSpec]
    BACKEND[Plot backend - Plotly figure JSON]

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
│   │   └── ma6.py          # built-in ma6/ma7/ma8 loader
│   └── plotting.py         # FigureSpec -> rendered figure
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

---

## 3. Design Decisions

### 3.1 Plot backend — **decided: Plotly**

Requirements sharpened during discussion: **very large datasets**
(10⁵–10⁶+ points occur) and **3D data** (surfaces/maps, possibly
3D scatter) must be supported alongside publication-quality 2D,
Qt embedding, and headless batch export.

**Altair is out** (decided): Vega-Lite embeds the full data as JSON
into the chart spec and renders on the CPU in a browser engine —
unusable at 10⁵–10⁶ points, and it has no real 3D support either.

Remaining candidates:

|                                | matplotlib                                                     | Plotly                                                                       | pyqtgraph (+GL)                                     | VisPy / fastplotlib                |
| ------------------------------ | -------------------------------------------------------------- | ---------------------------------------------------------------------------- | --------------------------------------------------- | ---------------------------------- |
| Publication quality 2D         | excellent (PDF/SVG/EPS)                                        | good (SVG/PDF via kaleido)                                                   | limited                                             | poor                               |
| LaTeX/math in labels           | yes (mathtext/usetex)                                          | yes (MathJax)                                                                | no                                                  | no                                 |
| Large 2D data                  | good for static; sluggish interactively at 10⁶                 | good — WebGL traces (`scattergl`) up to ~10⁶; JSON transfer cost remains     | excellent (native)                                  | excellent (GPU, 10⁷+)              |
| 3D                             | `mplot3d`: static OK, interaction weak (no depth buffer, slow) | **excellent**: `scatter3d`, `surface`, `volume` in WebGL, smooth rotate/zoom | good (`GLViewWidget`, OpenGL)                       | excellent                          |
| Headless batch export          | first class (`Agg`)                                            | `kaleido` (pure-Python wheel; needs Chrome runtime, see note)                | offscreen Qt (`QT_QPA_PLATFORM=offscreen`) — clunky | needs GPU/EGL on cluster — fragile |
| Embedding in Qt                | native canvas                                                  | `QWebEngineView` (Monaco precedent in `matr1x/gui/editor/code_editor.py`)    | native                                              | native                             |
| Declarative / fit with journal | own spec layer needed                                          | **native** — a figure is a JSON dict                                         | own spec layer needed                               | own spec layer needed              |
| polars input (see 3.4)         | via `to_numpy()` (zero-copy)                                   | native (plotly express ≥5.24, via narwhals)                                  | via `to_numpy()`                                    | via `to_numpy()`                   |
| Maturity / team fit            | very high                                                      | high                                                                         | already a dependency                                | young, API churn (fastplotlib)     |
| Bokeh                          | —                                                              | —                                                                            | —                                                   | _rejected: no real 3D_             |

**Assessment:**

- **Plotly** is the strongest "modern" candidate. It is declarative
  (figure = JSON dict → the `FigureSpec` maps 1:1, journal replay
  and session persistence come almost for free), covers 2D _and_
  interactive 3D in one API, handles large data far better than
  Altair via WebGL traces, supports LaTeX labels through MathJax,
  and embeds via `QWebEngineView` exactly like the Monaco editor
  already does. Caveats: (i) data still crosses a Python→JSON→JS
  boundary — at many millions of points this costs memory/time;
  `plotly-resampler` (dynamic downsampling) is the established
  mitigation; (ii) static export needs `kaleido`, which ships a
  headless Chromium — functional for batch scripts but a heavy
  dependency; (iii) print-polish control is a notch below
  matplotlib.
- **matplotlib** remains the gold standard for the final
  publication figure, but its interactive 3D is genuinely weak —
  it would not satisfy "we have 3D data" for exploration.
- **VisPy/fastplotlib** win on raw GPU speed (10⁷+) but lose on
  publication export, cluster headlessness, and maturity — not a
  base for a long-lived tool in this suite yet.
- **pyqtgraph** is a fine interactive fallback (already a
  dependency, `matrix-preview` uses it) but cannot produce the
  viewgraph quality this app exists for.

**Decision: Plotly as the single backend for v1**, with
`plotly-resampler` added later if interactive performance at the
largest files demands it.

_Note on kaleido packaging (verified):_ kaleido ≥1.0 is a plain
pure-Python wheel on PyPI (`py3-none-any`), installable on Linux,
Windows and macOS alike — but since v1 it **no longer bundles
Chromium**. At runtime it uses an existing Chrome installation, or
downloads a compatible one via `kaleido.get_chrome_sync()` (CLI:
`plotly_get_chrome`). Consequences:

- Pin `plotly >= 6.1.1` (first version supporting the kaleido v1
  API) and `kaleido >= 1.0`, both inside the `analyzer` optional
  extra (see 3.6).
- Provision Chrome during setup: call `kaleido.get_chrome_sync()`
  from `matr1x/apps/post_install.py` (per-user download, no admin
  rights needed) so figure export works out of the box on lab
  machines without Chrome.
- Batch scripts on clusters need the same one-time provisioning —
  document this in the manual.

_Fallback option (hybrid, not chosen):_ matplotlib for publication
2D + pyqtgraph `GLViewWidget` for 3D exploration. Avoids web-view
and the Chrome runtime entirely and maximizes 2D print quality, at
the price of two render paths behind `FigureSpec` and no
interactive-3D export.

_Rejected:_ Altair (data size, no 3D), Bokeh (no 3D),
VisPy/fastplotlib (maturity, headless export), a fully pluggable
backend abstraction in v1 (cost before need — the `FigureSpec`
indirection in 3.5 already keeps the door open).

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

Discovery combines two mechanisms, checked in this order:

1. **Entry points** (primary): installed packages register loaders
   under the group `matr1x.analyzer.loaders`. The built-in ma6
   loader registers itself the same way in
   `pyproject.toml` — so ma6 support is genuinely "just
   another module", fulfilling requirement 1, and `ifwlib` or user
   packages can add formats identically:

   ```toml
   [project.entry-points."matr1x.analyzer.loaders"]
   ma6 = "matr1x.analyzer.loaders.ma6:Ma6Loader"
   ```

2. ~~User plugin directory~~ — **rejected.** This would have meant
   scanning a folder (e.g. `~/.config/matr1x/analyzer_loaders/`)
   and importing any `*.py` file found there. Convenient for
   one-off formats, but it executes arbitrary unversioned files and
   bypasses dependency management. **Decision: entry points only** —
   a loader must live in an installed package that declares itself
   in its `pyproject.toml`, exactly like the repo registers its
   applications today.

The built-in matrix loader registers **all matrix suffixes**
(`.ma6`, `.ma7`, `.ma8`) as a single loader, since they share one
reader (`loadmatrix`) — mirroring how the rest of the repo treats
them (**decided**).

The `LoaderRegistry` resolves which loader opens a file by suffix
first, `sniff()` as tie-breaker, and builds the file-dialog filter
string from all registered loaders.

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

    @recorded
    def save_figure(self, path: str | Path) -> None: ...
```

The `@recorded` decorator appends an `ActionRecord(method,
args, kwargs)` to `session.journal`. Constraint for all recorded
methods: **arguments must be plain, serializable values** (str,
numbers, bools, paths) — never Qt objects or ndarrays — otherwise
the later export cannot round-trip them.

Recording is a session-level switch: `AnalysisSession(record=False)`
still exposes the full API and updates the figure, but appends
nothing to the journal. Exported notebooks replay through such a
session, because a reactive notebook re-executes cells — replay
must never extend the journal it was rendered from (3.8).

The eventual export (v2) then renders:

```python
from matr1x.analyzer import AnalysisSession

session = AnalysisSession()
ds = session.load("sample_042.ma6")
session.plot_xy(ds, x="B_field", y="R_xx")
session.set_labels(xlabel="B (T)", ylabel="R (Ohm)")
session.save_figure("sample_042.pdf")
```

The primary v2 export renders the same calls as a marimo notebook
(3.8); the flat script above remains available as the secondary
form for batch runs.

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
  so handing data to any plot backend costs nothing; plotly express
  even accepts polars frames natively. Wrapping `loadmatrix()`
  output is a one-liner (`pl.DataFrame(dict_of_arrays)`).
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
  which polars handles efficiently and plotly consumes directly for
  3D scatter. Surface/heatmap rendering pivots to a grid on demand
  (`df.pivot(...)` → 2D array); the pivot result can be cached in
  the render layer. This keeps a _single_ data model instead of a
  parallel `GridDataset` class. Should true N-D volumetric data
  appear later, an `xarray`-based dataset variant can be added
  behind the same `Dataset` interface.

```python
@dataclass(frozen=True)
class Dataset:
    dataset_id: str            # journal-stable reference
    source: Path
    data: pl.DataFrame         # columns incl. long-format 3D data
    units: dict[str, str]      # column name -> unit
    metadata: dict[str, Any]   # free-form (ma6: HeaderDict)
```

Datasets are immutable in v1 (polars operations return new frames,
which matches this naturally); future analysis commands derive _new_
datasets (functional style), which keeps journal replay
deterministic. The session holds `dict[str, Dataset]` — multiple
files can be open, addressed by their `dataset_id` in every recorded
call (never by Python object reference).

Dataset ids must be **unique within a session**. A loader only
_proposes_ an id (`Ma6Loader` uses the filename stem); the session
uniquifies the proposal in `load()` before storing the dataset, so
two files sharing a name — or the same file loaded twice — coexist
(implemented in Step 6). Recorded calls always carry the final,
uniquified id, which `load()` returns.

### 3.5 Plot description: `FigureSpec`

The session does not push pixels; it maintains a declarative
`FigureSpec` (traces, labels, scales, ...). `plotting.py` renders a
`FigureSpec` with the chosen backend — for Plotly the spec
translates nearly 1:1 into the figure JSON shown in the GUI web
view, while a batch script renders the same spec to PDF/SVG via
kaleido without any GUI. This keeps rendering out of the recorded
layer and is the second half of what makes headless operation work.

### 3.6 Optional dependencies during development — **decided**

While matrix-analyzer is under development, everything it — and
only it — needs stays out of the core dependency list. All new
packages go into an optional extra in `pyproject.toml` (the repo
already uses this pattern for `elab`, `mcp`, `ppms`):

```toml
[project.optional-dependencies]
analyzer = [
    "plotly >= 6.1.1",
    "kaleido >= 1.0",
]
analyzer-notebook = [
    "marimo >= 0.26",
]
```

`polars` needs no entry here: it is already a core dependency of
`matr1x.core.eval.loadmatrix`. `marimo` gets a dedicated extra (3.8)
so that the GUI and batch export stay installable without its server
stack; it requires Python ≥ 3.11, which the repo already does
(≥ 3.11.5).

Installed via `pip install matr1x[analyzer]` (add
`matr1x[analyzer-notebook]` for notebook export). Rules that follow:

- **Guarded imports at the entry point.** The `matrix-analyzer`
  console entry is always registered, so `main()` (and the test
  suite) must fail gracefully: catch `ImportError` for the extra's
  packages and show a clear message (GUI dialog / stderr) naming
  `pip install matr1x[analyzer]`.
- **No `matr1x.analyzer` imports outside the app.** Nothing
  outside `matr1x/analyzer/` and `matr1x/apps/matrix_analyzer.py`
  may import the extra's packages, so all other apps keep working
  on a base install. `ruff`/CI keep this honest because the core
  test environment installs only the base dependencies.
- **Tests skip, not fail**, when the extra is absent:
  `pytest.importorskip("plotly")` / `pytest.importorskip("kaleido")`
  at module level in analyzer test files where needed (polars is a
  core dependency and always installed).
- **Notebook export needs no marimo import.** `journal.to_notebook()`
  only emits text, so it works on a plain `analyzer` install; only
  *running* a notebook needs marimo (3.8), and its round-trip test
  skips without `analyzer-notebook`.
- Chrome provisioning in `matr1x/apps/post_install.py` (3.1) runs
  only if kaleido is importable.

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
- Desktop integration: `matr1x/apps/post_install.py` (new icon
  `matr1x-matrix-analyzer.png` in `matr1x/apps/icons/`).

### 3.8 Journal export — **decided: marimo notebooks**

The journal (3.3) is the recorded sequence of session calls, so
exporting it means rendering one call per entry into executable
code. The primary export is a **marimo notebook**: a plain `.py`
file (`app = marimo.App()`, cells as `@app.cell` functions), which
is git-friendly, opens in the marimo editor, and also runs as a
batch script (`python notebook.py`) — so the parameterized batch
use case needs neither a server nor a separate export step.

_How the journal maps onto cells:_

- Each `ActionRecord` renders as one `session.<method>(...)` call;
  entries are grouped into a handful of cells (setup, loads,
  traces, styling, export), not one cell per entry, so the notebook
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
- `mo.ui.plotly(...)` or plain cell output displays the rendered
  `FigureSpec`; no new render path is needed because the figure is
  already Plotly JSON (3.5).

_Batch behaviour:_ running `python notebook.py` prints cell output
to the terminal and the `save_figure()` cell writes the
PDF/SVG/PNG through kaleido (3.1) — the same figure as the GUI.

_Costs:_ the generator writes marimo's cell syntax, which is not a
frozen format and moves with releases. Mitigation: pin the version
floor (`marimo >= 0.26`), emit a deliberately minimal notebook (no
clever DAG tricks, explicit `return`s), and let the round-trip test
(Step 11) catch format drift. marimo is also a fast-moving
dependency (~monthly releases) with a sizeable server stack —
hence its own `analyzer-notebook` extra (3.6), not the `analyzer`
extra.

_Rejected — hand-emitted Jupyter notebooks (`.ipynb`):_ nbformat
is a stable, specified format, but emitting it duplicates the
built-in `marimo export ipynb` conversion, adds `nbformat` (plus
`nbclient`/Jupyter to run or validate), and forfeits the reactive
widgets and `mo.ui.plotly()` display that make notebooks worth
exporting. Jupyter-only colleagues derive the `.ipynb` from the
notebook, one CLI command away.

_Script export stays_ as a secondary renderer over the same journal
(`journal.to_script()`, 3.3), giving the flat batch form directly
and via `marimo export script` from the notebook. Export code lives
in a Qt-free, marimo-free module (`analyzer/export.py`): it only
emits text, so both renderers work on a plain `analyzer` install.

---

## 4. Build Steps

Each step leaves the repository in a working, testable state. Run
`ruff format`, `ruff check`, `ty check`, and `pytest` after every
step.

### Step 1 — Scaffold the application shell

- Create the `matr1x/analyzer/` subpackage (empty modules with
  docstrings) and add it and the entry point to the import-linter
  contracts (section 2).
- Create `matr1x/apps/matrix_analyzer.py` with a `MainWindow`
  (based on `MMainWindow`) and `main()`, following the structure of
  `matr1x/apps/preview.py` (window title/icon, `MApplication`,
  logging window, quit/settings actions, Windows `AppUserModelID`).
- Register `matrix-analyzer = "matr1x.apps.matrix_analyzer:main"`
  under `[project.gui-scripts]` and create the empty `analyzer` and
  `analyzer-notebook` optional extras in `pyproject.toml` (section
  3.6), including the guarded-import error message in `main()`.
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

### Step 3 — Loader protocol, registry, and the ma6 module

- `analyzer/loaders/base.py`: `DataLoader` protocol +
  `LoaderError`.
- `analyzer/loaders/ma6.py`: `Ma6Loader` wrapping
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

**Deliverable:** `LoaderRegistry` opens ma6 files headlessly.

### Step 4 — Plugin discovery

- Entry-point discovery via `importlib.metadata.entry_points(
group="matr1x.analyzer.loaders")`; add the ma6 entry point to
  `pyproject.toml` (section 3.2). Entry points only —
  no plugin-directory scan (decided, 3.2).
- Defensive loading: a broken plugin logs a warning and is skipped,
  never crashes the app.
- Test: register a dummy loader (e.g. a `.csv` loader defined in the
  test) and verify discovery, precedence, and the broken-plugin
  path.

**Deliverable:** external packages can add formats; ma6 is provably
"just another module".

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
`Ma6Loader` proposes `dataset_id = path.stem` and the session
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

### Step 8 — Plotting core (`FigureSpec` + Plotly)

- Add `plotly >= 6.1.1` and `kaleido >= 1.0` to the `analyzer`
  optional extra in `pyproject.toml` (section 3.6;
  `plotly-resampler` deferred until proven necessary).
- `analyzer/plotting.py`: `FigureSpec`/`TraceSpec` dataclasses and
  `render(spec, datasets)`; the spec translates nearly 1:1 into a
  `plotly.graph_objects.Figure`. Define a house template
  (fonts, tick style, colorway) so viewgraphs look consistent.
  Trace types for v1: 2D line/scatter (`scattergl` above a point
  threshold), heatmap, and 3D surface/scatter for long-format 3D
  data (pivot on render, section 3.4).
- Every `TraceSpec` references its data by dataset id: one figure
  freely combines traces from several datasets — in particular a
  viewgraph with one plot from each of two loaded files, either
  overlaid on one axes or on two subplots (decision #6, section
  5). Default trace names include the dataset id so same-named
  columns from different files stay distinguishable in the legend.
- Session methods: `plot_xy()`, `plot_map()` (3D/heatmap),
  `clear_figure()`, `set_labels()`, `set_scale()`, `set_limits()`,
  `save_figure()` — all `@recorded`, backend-neutral signatures.
  `set_labels()`/`set_scale()`/`set_limits()` gain an optional
  `axes: int = 0` keyword to address subplots — a purely additive
  extension, the step-5 stub signatures remain valid.
- Test: headless — build a spec via session calls, render, assert
  on figure contents (axes labels, number of traces); load two
  fixture files and assert one figure carries a trace from each
  (overlay and two-subplot variant); save to a tmp PDF via
  kaleido.

**Deliverable:** full analysis workflow works from a Python prompt —
this is the acceptance test for the "scriptable" requirement.

### Step 9 — GUI plotting

- Embed the plot as central widget: a `QWebEngineView` showing the
  figure HTML with locally bundled `plotly.js` (shipped inside the
  package — no CDN, offline lab machines), following the
  `CodeEditor` pattern in `matr1x/gui/editor/code_editor.py` (JS
  console piped to the logger, proper page cleanup in `closeEvent`);
  re-rendered on session change notification.
- Plot controls dock: a **dataset selector** (combo box listing
  all open datasets, kept in sync with the dataset panel), x/y
  column combo boxes (repopulated when the selected dataset
  changes), add-trace button, log-scale checkboxes, label/title
  fields, File → Export Figure (PDF/SVG/PNG). Add-trace always
  targets the selected dataset, so traces from different files can
  be combined in one viewgraph without closing anything.
- All controls call session methods only; controls also _reflect_
  session state so scripted changes show up in the GUI.
- Test: `qtbot` — load two fixtures, add one trace from each via
  the widgets, assert the canvas shows two lines and the journal
  contains two `load` and two `plot_xy` records with distinct
  dataset ids.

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
- Chrome provisioning for kaleido in `matr1x/apps/post_install.py`
  (`kaleido.get_chrome_sync()` if no Chrome is found, see 3.1).
- Documentation: user page under `user_guide/`, changelog entry via
  `templates/CHANGELOG.md.j2`.

### Step 11 (later version) — Notebook and script export

- Add `marimo >= 0.26` to the `analyzer-notebook` extra (3.6).
- `analyzer/export.py`: `journal.to_notebook() -> str` (section
  3.8) and `journal.to_script() -> str` (section 3.3), both
  rendering the same `Journal`; plus "Export as script…" /
  "Export as notebook…" in the journal dock (Step 10).
- Notebook round-trip test: record a session, export, run the
  emitted notebook as a script in a subprocess (`python nb.py`,
  marimo installed via the `analyzer-notebook` extra), and compare
  the saved figure against the recorded session. Module-level
  `pytest.importorskip("marimo")` (3.6).
- Script round-trip test: record, export, `exec` against a fresh
  session, compare the final `FigureSpec`. Journals are not
  compared because replay runs with recording off (3.3).
- Follow-ups enabled by this design: parameterized batch runs (one
  notebook, many files, `mo.ui.text`/`mo.ui.file` inputs),
  `marimo export ipynb`/`html` for hand-off, replay-based undo,
  session save/restore.

---

## 5. Decisions and Open Questions

| #   | Topic                    | Status                                                                                                                           |
| --- | ------------------------ | -------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Name                     | **decided:** `matrix-analyzer`                                                                                                   |
| 2   | Plot backend (3.1)       | **decided:** Plotly (`plotly >= 6.1.1`, `kaleido >= 1.0`); Chrome provisioned via `matr1x/apps/post_install.py`; Altair/Bokeh/VisPy rejected |
| 3   | Plugin mechanism (3.2)   | **decided:** entry points only, no plugin-directory scan                                                                         |
| 4   | Recording approach (3.3) | **decided:** recorded API calls (option b); undo/redo deferred, replay-based undo possible later                                 |
| 5   | Matrix suffixes (3.2)    | **decided:** one loader registering `.ma6/.ma7/.ma8`, mirroring the rest of the repo                                             |
| 6   | Multiple figures         | **decided:** see below                                                                                                           |
| 7   | Data model (3.4)         | **decided:** polars DataFrame inside `Dataset`; 3D/gridded data in long format, pivot on render                                  |
| 8   | Dependencies (3.6)       | **decided:** analyzer-only packages live in the `analyzer` extra, notebook export in `analyzer-notebook`; core stays untouched    |
| 9   | Multi-file figures (3.4) | **decided:** session uniquifies loader-proposed dataset ids (Step 6); traces reference datasets by id, so one figure mixes files |
| 10  | Journal export (3.8)     | **decided:** native marimo notebook as primary export (`marimo >= 0.26`, own extra), flat script as secondary renderer; hand-emitted `.ipynb` rejected (loses `marimo export ipynb`) |

**Decision for #6 (multiple figures):**
v1 uses _one figure per window_, where the figure may contain
multiple axes/subplots (`FigureSpec` holds a subplot grid, rendered
via `plotly.subplots.make_subplots`; the `axes` argument of
`plot_xy()` addresses them). Several independent figures are
achieved by opening several windows — each `MainWindow` owns one
session, mirroring how `matrix-preview` spawns new instances. True
multi-figure sessions (one journal driving several figures) can be
added later by giving recorded plot commands a `figure` id
parameter, which the current API design does not preclude.

All design questions are now settled — implementation can start at
Step 1.
