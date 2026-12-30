# Developer Guide

This guide covers the MonoKrom Plasma architecture, generated assets, configuration, and the
development/test workflow. It describes the **`pyside6` branch**, which targets Debian 13
(Trixie) and PySide6. The Debian 12 / `main` / PyQt5 branch is legacy.

## Prerequisites

- Python 3.10 or newer
- PySide6
- LinuxCNC 2.9.8 or newer for runtime testing
- The `monokrom-testing` branch of the QtPyVCP fork (the branch MonoKrom builds on;
  it carries the plasma G-code preprocessor changes)
- `qtsass` if you need to rebuild the stylesheet

```bash
git clone https://github.com/kcjengr/qtpyvcp
cd qtpyvcp
git checkout monokrom-testing
python3 -m pip install -e .
```

## Repository layout

| Path | Purpose |
| --- | --- |
| `src/monokrom/plasma/mainwindow.py` | `MainWindow(VCPMainWindow)`, service wiring, signal/HAL setup |
| `src/monokrom/plasma/mainwindow.ui` | Qt Designer layout loaded by QtPyVCP at runtime |
| `src/monokrom/plasma/hal_bridge.py` | `HALBridge` wrapper for HAL/LinuxCNC/MDI access |
| `src/monokrom/plasma/process_filter.py` | `ProcessFilterService` for cut filtering and process CRUD |
| `src/monokrom/plasma/shape_generator.py` | `ShapeGeneratorService` for Quickshape G-code |
| `src/monokrom/plasma/quickshapes.py` | Low-level G-code generators for the 14 shapes |
| `src/monokrom/plasma/consumable_change.py` | `ConsumableChangeService` offset workflow |
| `src/monokrom/plasma/cut_recovery.py` | `CutRecoveryService` post-stop jog/offset workflow |
| `src/monokrom/plasma/sheet_alignment.py` | `SheetAlignmentService` two-point alignment |
| `src/monokrom/plasma/file_ops.py` | `FileOpsService` for load/save/reload |
| `src/monokrom/plasma/mdi_panel.py` | `MdiPanelService` for MDI entry assistance |
| `src/monokrom/plasma/setup.py` | qtplasmac-to-MonoKrom migration tool used by `monokrom_plasma setup` |
| `src/monokrom/common/` | Shared widgets, icons, fonts, SASS, and `monokrom.qss` |
| `src/monokrom/mill/` | Minimal Mill VCP; not documented and not the active target |
| `tests/plasma/` | Pytest suite with mocked HAL/LinuxCNC dependencies |
| `linuxcnc/configs/sim.monokrom/` | Simulation configuration and HAL files |
| `docs/` | Sphinx/MyST documentation source |

There is **no `services/` package**. Each service is a module directly under
`src/monokrom/plasma/`.

## Runtime flow

The entry point is `monokrom.plasma:main`, which calls `monokrom.main("plasma", opts)`.
QtPyVCP then loads `plasma/config.yml`, instantiates the configured `MainWindow` provider, and
loads `mainwindow.ui`.

`MainWindow` initialization is split into four steps:

```python
def __init__(self, *args, **kwargs):
    super(MainWindow, self).__init__(*args, **kwargs)
    self._init_services()
    self._setup_ui_defaults()
    self._connect_signals()
    self._create_hal_pins()
```

- `_init_services()` creates `HALBridge`, `ConsumableChangeService`,
  `SheetAlignmentService`, `CutRecoveryService`, `ShapeGeneratorService`, `FileOpsService`, and
  `ProcessFilterService`, and loads the `plasmaprocesses` plugin.
- `_setup_ui_defaults()` applies initial widget state, backplot defaults, jog defaults, user
  buttons, and locked process filters.
- `_connect_signals()` connects UI signals, including the MDI panel service creation.
- `_create_hal_pins()` adds the VCP's own HAL pins/listeners through `qtpyvcp.hal`.

## Service layer

Services are plain Python classes. Dependencies are passed explicitly so the tests can inject
mocks and run without LinuxCNC or HAL.

### `HALBridge`

Wraps HAL/LinuxCNC/MDI access. Construction is intentionally simple:

```python
bridge = HALBridge(cnchal=None, issue_mdi_fn=None, cmd=None)
```

If the optional dependencies are omitted, the methods fall back to the real LinuxCNC/HAL
modules at call time.

Key methods:

- `get_value(pin_name)` / `set_p(pin_name, value)`
- `send_mdi(gcode)` / `wait_complete()`
- `check_error()`
- `set_offset(axis, value)` / `get_eoffset(axis)` / `set_offsets(x=0, y=0)`

### `ProcessFilterService`

Constructed with the main window. It reads data from the QtPyVCP `plasmaprocesses` plugin and
updates the filter/parameter widgets.

Key methods: `load_ui_filter_data()`, `get_filter_query()`, `get_current_cut()`,
`param_update_from_filters()`, `filter_sub_list_select()`, `add_new_cut_process()`,
`update_cut()`.

### `ShapeGeneratorService`

Constructed with the main window. `generate(shape_index)` routes indices 0–13 to per-shape
methods, which read widget values, call the corresponding function in `quickshapes.py`, and
return `(lines, error_message)`.

The shared parameters come from `_common_params()`. Note that Quickshape generation passes
`gp=0`, `jh=0`, and `jd=0` to `magic_material()`, so puddle jump is not emitted by the shapes.

### `ConsumableChangeService`

Constructed with `HALBridge`. `handle_button()` implements the feed-hold/cycle-start/stop-abort
enablement flow; `toggle_on()` applies the configured X/Y offsets and sets
`plasmac.consumable-change`; `toggle_off()` resets the offsets.

### `CutRecoveryService`

Constructed with `HALBridge`. `handle_button()` enters/exits recovery mode, `set_direction()`
updates `plasmac.paused-motion-speed`, and `move()` applies the incremental recovery move.

### `SheetAlignmentService`

Constructed with `HALBridge`. `handle_toggle()` drives the LASER / REF ON EDGE / WCS 0,0 POINT /
SHEET ALIGNMENT button state, `set_point_1()` and `set_point_2()` record the raw machine
positions, and `align()` sends the five-command `G10`/`G0` sequence. `get_current_points()` and
`reset()` are used by the UI.

### `FileOpsService`

Constructed with the main window. Supports `open_latest()`, `save_file()`, and `reload_file()`.
The actual program-load function is imported lazily so the module can be tested without a
running QtPyVCP application.

### `MdiPanelService`

Constructed with the main window in `_connect_signals()`. Provides `append_char()`,
`clear_params()`, `lookup_params()`, `backspace()`, and `add_space()` for the MDI panel.

## UI and generated assets

The repository commits `.ui` and `.qrc` source files, but not the generated `*_ui.py` or
`*_rc.py` files.

- QtPyVCP loads `mainwindow.ui` at runtime.
- `mainwindow.py` imports `monokrom_rc` and `common_rc`; these resource modules **must exist**
  before the VCP can launch from a fresh clone.
- `*_ui.py` files are generated for Designer/tooling, but they are not the runtime source of
  truth. Do not edit the generated files.

Generate the resources from the repo root:

```bash
pyside6-rcc src/monokrom/common.qrc -o src/monokrom/common_rc.py
pyside6-rcc src/monokrom/plasma/monokrom.qrc -o src/monokrom/plasma/monokrom_rc.py
```

Generate a UI module when tooling needs it:

```bash
pyside6-uic src/monokrom/plasma/mainwindow.ui -o src/monokrom/plasma/mainwindow_ui.py
```

The Debian package build runs `qcompile` to generate these files during packaging.

## Stylesheets

The running VCP uses `src/monokrom/common/monokrom.qss`, which is committed and generated from
SASS. The source entry point is `src/monokrom/common/sass/yellow.scss`.

```bash
cd src/monokrom/common/sass
qtsass ./yellow.scss -o ../monokrom.qss
```

`qtsass` is a development-only tool, not a runtime dependency. Regenerate and commit
`monokrom.qss` when the theme changes.

`src/monokrom/plasma/plasma.qss` exists but is not referenced by `plasma/config.yml`.
Do not confuse it with `mill/plasma.qss`, which does not exist.

## Configuration

MonoKrom uses QtPyVCP YAML configuration with Jinja2 templating. The base config is
`src/monokrom/plasma/config.yml`; a machine can supply a `custom_config.yml` that overrides
selected sections.

- `{{ file.dir }}` resolves paths relative to the config file.
- The default menubar include is **commented out** in the Plasma config.
- The SQLite process database is configured under `data_plugins.plasmaprocesses`.
- `settings:` entries with `persistent: true` are stored by QtPyVCP's persistent data manager
  (pickle by default).

### Migration tool

`monokrom_plasma setup` converts a qtplasmac configuration generated by StepConf/PnCconf into a
MonoKrom configuration. It preserves the hardware layer (HAL, INI axis/joint settings) and
transforms the VCP layer.

```bash
# Non-interactive
monokrom_plasma setup --from-config ~/linuxcnc/configs/my_qtplasmac_config

# Interactive wizard
monokrom_plasma setup --wizard --from-config ~/linuxcnc/configs/my_qtplasmac_config
```

The implementation is in `src/monokrom/plasma/setup.py` (`PrefsParser`, `SettingsMapper`,
`IniTransformer`, `ConfigGenerator`, `Wizard`). See the
[Config Migration](integrator-guide/config-migration.md) guide for the output layout.

## Tests

The test suite uses pytest and mocks the LinuxCNC/HAL dependencies, so a running machine is not
required.

```bash
python3 -m pytest -q
```

The current suite has 365 tests, including coverage for the services, Quickshape generators,
setup/migration classes, and HAL bridge. `tests/plasma/test_setup.py` uses fixtures from
`Supporting-Collateral/hw-configs/`; those directories must remain in place.

There is no test CI workflow and no enforced lint/format configuration. A local `.mypy.ini`
exists but is gitignored.

### End-to-end UI tests

`tests/e2e/` contains opt-in tests that launch the real LinuxCNC plasma sim and the full VCP.
They need a LinuxCNC install and a display, so they are skipped unless `--run-e2e` is given:

```bash
./scripts/run-e2e.sh          # runs each test file in its own bounded session
xvfb-run -a python3 -m pytest -m e2e --run-e2e tests/e2e/test_smoke.py
```

The harness copies the sim config to a temp directory, starts LinuxCNC headless
(`DISPLAY = dummy`), and launches the VCP in-process against the same HAL/NML session. Because
`VCPApplication` is itself a `QApplication`, these tests drive widgets with `QTest` and the
helpers in `tests/e2e/helpers.py` rather than pytest-qt's `qtbot`. The reusable sim/VCP launcher
lives in `tests/e2e/sim_harness.py`; `tests/e2e/inch/` uses it with a copy of the sim configured
for `LINEAR_UNITS = inch`.

Coverage: startup and tab navigation, the HAL wiring contract, jog, machine power/estop/homing,
the MDI panel and queue, MDI motion, cut-process filters and cutchart refresh, all 14 QuickShapes,
program load/run/pause/abort, sheet alignment, user buttons, G-code load/reload, the transform
panel (tiling, mirror, flip, scale, rotation), DRO/homed display state, the exit button, and
filtered-program execution in both metric and inch sims.

These tests are local-only by design: they are not run in CI. Without arguments the runner
gives each file its own pytest process with a timeout, because a long-lived VCP session can
intermittently deadlock between QtPyVCP's HAL poller thread and the main thread.

## Debugging

Use QtPyVCP's built-in options:

```bash
monokrom_plasma --ini <config> --log-level=DEBUG --log-file=/tmp/monokrom.log
```

`--develop` enables live QSS reload while the VCP is running.

For HAL inspection, use `halcmd` against a running LinuxCNC instance:

```text
halcmd show pin plasmac.state-out
halcmd show pin axis.x.eoffset
```

Do not use `MONOKROM_DEBUG`; no code reads it.

## Adding a service

1. Create `src/monokrom/plasma/my_service.py`.
2. Give the class explicit constructor dependencies and keep QtPyVCP imports lazy where tests
   need to import the module without a running application.
3. Instantiate it in `MainWindow._init_services()` if it is needed at startup, or in
   `_connect_signals()` if it is tied to a UI group (as `MdiPanelService` is).
4. Add tests under `tests/plasma/` with mocks for `HALBridge`/QtPyVCP.
5. Document it in this guide.

Example shape:

```python
class MyService:
    """Short description of the service."""

    def __init__(self, hal):
        self.hal = hal

    def do_work(self, value):
        self.hal.set_p("plasmac.my-pin", str(value))
```

## Adding a Quickshape

1. Add the G-code generator function to `src/monokrom/plasma/quickshapes.py`.
2. Add a `_my_shape()` method to `ShapeGeneratorService` and map its index in
   `generate()`.
3. Add the corresponding UI widgets/button in `src/monokrom/plasma/mainwindow.ui` and wire the
   button in `MainWindow`.
4. Add tests in `tests/plasma/test_quickshapes_shapes.py` and
   `tests/plasma/test_shape_generator.py`.
5. Update `docs/reference/quickshape-reference.md`.

## Adding a widget or tab

- Plasma-specific widgets live in `src/monokrom/plasma/widgets/`; shared widgets live in
  `src/monokrom/common/widgets/`.
- Use `qtpy` imports for compatibility, or `PySide6` when the feature is Qt 6-specific.
- Add new tabs to `mainwindow.ui`, not to a separate toctree page.
- Regenerate any `.ui`/`.qrc` outputs needed by your tooling.

## Contributing

1. Branch from `pyside6` (not `main`, which is legacy).
2. Keep changes consistent with the existing style.
3. Run `python3 -m pytest -q`.
4. Keep the Sphinx build warning-free:

   ```bash
   cd docs && make html SPHINXOPTS="-W --keep-going"
   ```

5. Update the relevant docs and `docs/changelog.md`.

## See Also

- [Overview](overview.md) — architecture and feature comparison
- [Integrator Guide](integrator-guide/index.md) — hardware setup and configuration
- [Quickshape Reference](reference/quickshape-reference.md)
- [G-Code Syntax](reference/gcode-syntax.md)
- [Config Migration](integrator-guide/config-migration.md)
