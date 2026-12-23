# MonoKrom — Agent Notes

## Scope and branch policy

- **Plasma is the active VCP.** Mill is minimal/legacy and is intentionally undocumented.
- **`pyside6` is the go-forward branch** (Debian 13 / Trixie).
- **`main` is the legacy branch** (Debian 12 / PyQt5). Do not add new features there unless the
  user explicitly asks for a backport.
- Canonical repository: `https://github.com/kcjengr/monokrom`.
- Documentation content backlog: `doc-issues.md` at the repo root. It is currently an
  **untracked local working document**; verify every `○` row before acting on it.

## Project structure

- `src/monokrom/plasma/` — Plasma VCP (main active work):
  - `mainwindow.py` / `mainwindow.ui` — main window and service wiring
  - `hal_bridge.py`, `process_filter.py`, `shape_generator.py`, `consumable_change.py`,
    `cut_recovery.py`, `sheet_alignment.py`, `file_ops.py`, `mdi_panel.py` — service modules
  - `quickshapes.py` — the 14 shape G-code generators
  - `setup.py` — `monokrom_plasma setup` qtplasmac-to-MonoKrom migration tool
  - `widgets/` — Plasma-specific Qt Designer widgets and dialogs
  - `config.yml` — QtPyVCP configuration, data plugins, persistent settings
- `src/monokrom/common/` — shared widgets, `monokrom.qss`, SASS sources, fonts, icons.
- `src/monokrom/mill/` — minimal Mill VCP. Not documented; `mill/config.yml` references a
  missing `mill/plasma.qss` (N21).
- `linuxcnc/configs/sim.monokrom/` — LinuxCNC sim configs (`common/`, `mill/`, `plasmac/`).
- `linuxcnc/configs/templates/` — config templates used by the setup/migration tool.
- `tests/` — pytest suite. `tests/plasma/test_setup.py` uses fixtures from
  `Supporting-Collateral/hw-configs/`; do not move or delete those directories.
- `docs/` — Sphinx/MyST documentation. `docs/_build` is generated and ignored;
  `docs/_dev` is for internal docs and is excluded from the build.

## Environment

- **Python >= 3.10 required.** `hal_bridge.py` uses PEP 604 (`str | int`), and current
  PySide6 releases require Python >= 3.10.
- **PySide6 is required.** `src/monokrom/__init__.py` forces `QT_API=pyside6` before Qt imports.
- **OpenGL RHI is forced** with `QSG_RHI_BACKEND=opengl`; without it Qt 6 may try Vulkan/Metal
  and show a black screen on systems without those backends.
- **QtPyVCP fork:**
  - `pyside6` branch for current work
  - `main` branch for legacy Debian 12 / PyQt5
  - `plasma_db` is **not** a current branch; remove references to it.
- **LinuxCNC 2.9.8+** is the documented baseline in the install guides. Verify against the
  branch you are working on; the README previously claimed master/v2.10+.

## Commands

```bash
# Editable install
python3 -m pip install -e .

# Run the Plasma VCP (LinuxCNC must already be running)
monokrom_plasma --ini ~/linuxcnc/configs/sim.monokrom/plasmac/plasmac_sim.ini

# Run with live QSS reload
monokrom_plasma --ini <config> --develop

# Install the simulation configs from a source checkout
monokrom_plasma --install-sim

# Migrate a qtplasmac config
monokrom_plasma setup --wizard --from-config ~/linuxcnc/configs/my_qtplasmac_config

# Tests
python3 -m pytest -q

# Docs (from repo root)
python3 -m pip install sphinx myst-parser sphinx-rtd-theme linkify-it-py
cd docs && make html

# Docs with warnings as errors (CI mode)
cd docs && make html SPHINXOPTS="-W --keep-going"

# Compile Qt resources (required after a fresh clone)
pyside6-rcc src/monokrom/common.qrc -o src/monokrom/common_rc.py
pyside6-rcc src/monokrom/plasma/monokrom.qrc -o src/monokrom/plasma/monokrom_rc.py

# Compile a UI file (generated for tooling; runtime loads .ui directly)
pyside6-uic src/monokrom/plasma/mainwindow.ui -o src/monokrom/plasma/mainwindow_ui.py

# Compile the common stylesheet
cd src/monokrom/common/sass && qtsass ./yellow.scss -o ../monokrom.qss
```

## Tests and quality gates

- `pytest` is configured in `pyproject.toml`; `testpaths = ["tests"]`.
- Current suite: **365 unit tests passing** (Python 3.13, PySide6 6.11), plus an opt-in
  end-to-end suite in `tests/e2e/` (see `docs/developer-guide.md`). The tests mock LinuxCNC/HAL,
  so a running LinuxCNC instance is not required.
- `pytest-qt` and `xvfbwrapper` are declared dev dependencies but are not needed by the current
  headless test suite.
- **There is no test CI workflow.**
- **No enforced lint/format configuration.** `ruff` may be available locally and caches exist,
  but no repo config or CI check. Do not reformat unrelated code.
- `.mypy.ini` exists locally but is **gitignored**, so a fresh clone has no shared mypy config.
  Do not assume type checking is enforced.

## UI and generated assets

- `.ui` and `.qrc` files are committed.
- `*_ui.py` and `*_rc.py` are **not committed** (`.gitignore`).
- The runtime imports `monokrom_rc` and `common_rc` (`mainwindow.py:19-20`,
  `plasma/__init__.py:3`). A fresh clone must run `pyside6-rcc` before launching.
- `_ui.py` files are generated for Designer/tooling; QtPyVCP loads the `.ui` file at runtime.
  They can be stale — never treat them as source of truth.
- `common/monokrom.qss` is tracked and generated from SASS. Regenerate and commit it when the
  theme changes.
- `plasma/plasma.qss` exists but is not referenced by `config.yml`; the runtime uses
  `common/monokrom.qss`. Do not claim `mill/plasma.qss` exists (N21).

## Config and persistence

- VCP config is YAML with Jinja2 templating (`config.yml` per machine).
- `{{ file.dir }}` resolves paths relative to the config file.
- `{% include "default_menubar.yml" %}` is **commented out** in `plasma/config.yml`; it is
  active in `mill/config.yml`.
- `settings:` entries with `persistent: true` are stored by QtPyVCP's persistent data manager
  (pickle by default). Plasma has **68** persistent settings as of this writing.
- `custom_config.yml` is generated by `monokrom_plasma setup` and overrides the base config.
- The SQLite process database is provided by the QtPyVCP `plasma_processes` plugin configured
  under `data_plugins.plasmaprocesses`.

## CI and release workflows

- `.github/workflows/docs.yml` builds Sphinx and deploys to `gh-pages` on `pyside6` pushes
  touching docs. It uses `docs/**` and `-W --keep-going`.
- `.github/workflows/release-dev.yml` builds Debian packages on `pyside6` pushes and publishes
  `trixie-dev` packages to `kcjengr/apt` for amd64/arm64.
- `.github/workflows/release-stable-trixie.yml` builds and publishes a `trixie` stable package
  on `v*` tags.
- There is **no test or lint workflow**.

## Packaging caveats (deferred fixes)

- `debian/control` still declares PyQt5 dependencies, `X-Python3-Version: >= 3.7`, and
  `Vcs-Git: .../monokrom-vcp.git` on the PySide6 branch (M64).
- Debian `postinst` copies sim configs to `~/linuxcnc`, but installed-package
  `monokrom_plasma --install-sim` does not look in `/usr/share/monokrom/linuxcnc` (M65).
- `pyproject.toml` and `debian/control` still say Python 3.7; the code requires 3.10+ (M66).
- The APT path should not be described as fully verified for PySide6 until M64 is fixed.
- Version sources disagree: `pyproject.toml` 0.0, `__init__.py` 0.0.1, `config.yml` v0.0.5,
  `docs/conf.py` 0.1, tags v0.1.2, changelog `[0.0]` (N19).

## Documentation rules

- Docs are **Plasma-only by design**. Do not add Mill docs without an explicit request.
- Canonical GitHub URL in docs and README: `https://github.com/kcjengr/monokrom`.
- Debian 12 pages are **legacy**; new work targets Debian 13 / `pyside6`.
- Keep the Sphinx build warning-free (`sphinx-build -W`).
- `docs/_build` is generated; never add its contents to the source tree.
- `docs/_dev/` is excluded internal material; keep review/triage artifacts there.
- Use supported code-fence languages. Pygments has no `hal`, `ngc`, or `csv` lexers; use
  `text`, `gcode`, and `text` respectively.
- Before editing docs content, check `doc-issues.md`; re-verify `○` rows against source/UI.
