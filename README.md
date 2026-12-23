# MonoKrom Virtual Control Panel

Monochrome-style VCPs (Virtual Control Panels) for LinuxCNC-controlled mills and plasma cutters.

## Projects

| Project    | Description                                       | Status             |
| ---------- | ------------------------------------------------- | ------------------ |
| **Mill**   | Milling machine VCP                               | Stable             |
| **Plasma** | Plasma cutting VCP with THC, probing, Quickshapes | Active development |

## Plasma VCP

A feature-rich plasma cutting interface built on [QtPyVCP](https://www.qtpyvcp.com/) with:

- **Process Filter Database** — SQLite-backed cut parameter management with multi-field filtering (gas, machine, material, thickness, consumable)
- **14 Quickshape Primitives** — Circle, rectangle, donut, flanges, gussets, truss supports, and more
- **Cut Recovery** — 8-directional jog pad for recovering from interrupted cuts
- **Consumable Change** — Automated X/Y offset management for tip/wheel changes
- **Sheet Alignment** — Two-point coordinate system rotation with laser offset compensation
- **VTK Backplot** — 3D visualization of G-code programs with breadcrumbs and WCS support
- **Process Logging** — Cut length, time, and arc OK statistics
- **THC** — Thermal Height Control with PID tuning, VAD, void sensing, mesh mode
- **Probing** — Ohmic probe and float switch support
- **MDI Assistance** — G-code word parameter lookup with suggestion buttons

### Screenshots

![Plasma Main Tab](docs/images/plasma/main.png)
![Plasma Parameters](docs/images/plasma/cut_material.png)

## Installation

### Prerequisites

- Linux (Debian 13/Trixie recommended for the `pyside6` branch; Debian 12/Bookworm is legacy)
- Python 3.10+
- PySide6
- LinuxCNC 2.9.8 or newer (verify against the LinuxCNC version for your branch)

### Step 1: Install QtPyVCP

MonoKrom Plasma requires a forked branch of qtpyvcp that adds the SQLite-backed plasma
processes plugin. Choose the branch that matches your Debian version:

| Debian Version       | Branch    | Status  |
| -------------------- | --------- | ------- |
| Debian 12 (Bookworm) | `main`    | Legacy  |
| Debian 13 (Trixie)   | `pyside6` | Current |

```bash
git clone https://github.com/kcjengr/qtpyvcp
cd qtpyvcp
git checkout pyside6  # Debian 13 (current)
# git checkout main   # Debian 12 (legacy)
python3 -m pip install -e .
```

If you already have a developer install of qtpyvcp, switch to the appropriate branch and
install SQLAlchemy:

```bash
cd <your-qtpyvcp-directory>
git checkout pyside6  # Debian 13 (current)
# git checkout main   # Debian 12 (legacy)
python3 -m pip install sqlalchemy
```

### Step 2: Install MonoKrom

```bash
cd <directory where you want the repo>
git clone https://github.com/kcjengr/monokrom
cd monokrom
python3 -m pip install -e .
```

The compiled Qt resources are not committed. Generate them once before the first launch:

```bash
pyside6-rcc src/monokrom/common.qrc -o src/monokrom/common_rc.py
pyside6-rcc src/monokrom/plasma/monokrom.qrc -o src/monokrom/plasma/monokrom_rc.py
```

`_ui.py` files are generated for Designer/tooling; the runtime loads the `.ui` files directly.
Regenerate the relevant `_ui.py` after editing a `.ui` file if your tooling needs it.

This creates an editable install. To update to the latest development version:

```bash
cd monokrom
git pull
python3 -m pip install -e .
# Re-run the pyside6-rcc commands above if any .qrc file changed.
```

### Step 3: Install Simulation Config

For a source install:

```bash
monokrom_plasma --install-sim
```

This copies the simulation configuration files to `~/linuxcnc/configs/sim.monokrom/`.

For an APT install, the package post-install script already copies the simulation configs to
`~/linuxcnc`; skip this step unless you are running from a source checkout.

### Migrating an Existing qtplasmac Configuration

The `setup` subcommand can convert a working qtplasmac configuration:

```bash
monokrom_plasma setup --wizard --from-config ~/linuxcnc/configs/my_qtplasmac_config
```

See the [Config Migration](docs/integrator-guide/config-migration.md) guide for the
non-interactive options and output layout.

### Step 4: Start LinuxCNC Simulator

```bash
linuxcnc ~/linuxcnc/configs/sim.monokrom/plasmac/plasmac_sim.ini
```

## Documentation

Full documentation is available in the `docs/` directory, built with Sphinx:

- [Overview](docs/overview.md) — Architecture and feature comparison
- [Quick Start](docs/quick-start.md) — Installation and first run
- [User Guide](docs/user-guide/index.md) — Operating the VCP
- [Integrator Guide](docs/integrator-guide/index.md) — Hardware setup and configuration
- [Reference](docs/reference/index.md) — HAL pins, settings, G-code syntax
- [Developer Guide](docs/developer-guide.md) — Extending the VCP
- [Changelog](docs/changelog.md) — Release notes

### Building Documentation Locally

```bash
python3 -m pip install sphinx myst-parser sphinx-rtd-theme linkify-it-py
cd docs
make html
```

Open `docs/_build/html/index.html` in a browser. For a CI-style build that treats warnings as
errors, run `make html SPHINXOPTS="-W --keep-going"`.

## Final Adjustments

### Write Access to /tmp

Ensure there is write access to `/tmp`:

```bash
# Check permissions (should be drwxrwxrwt)
ls -ld /tmp

# If needed, fix permissions:
sudo chmod o+rw /tmp
```

## Acknowledgements

Designed by: [@pinder](https://forum.linuxcnc.org/cb-profile/pinder)  
Forum Thread: [forum.linuxcnc.org/qtpyvcp/40082](https://forum.linuxcnc.org/qtpyvcp/40082)

MonoKrom Plasma draws functional inspiration from [QTPlasmaC](https://linuxcnc.org/docs/html/customizing/qtplasmac.html),
the stock LinuxCNC plasma cutting screen. QTPlasmaC served as the reference point for core
plasma cutting functionality including THC, probing, arc start, and cut management.

## Links

- [LinuxCNC](https://linuxcnc.org)
- [QtPyVCP](https://www.qtpyvcp.com)
- [QTPlasmaC](https://linuxcnc.org/docs/html/customizing/qtplasmac.html)
- [MonoKrom GitHub](https://github.com/kcjengr/monokrom)
- [MonoKrom Documentation](https://kcjengr.github.io/monokrom/index.html)
