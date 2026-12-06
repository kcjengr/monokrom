# Quick Start

This is the shortest path to a running MonoKrom Plasma simulator on Debian 13 (Trixie) with
the `pyside6` branch. For full details, see the [Debian 13 installation guide](debian_13_trixie/installation.md).

## 1. Install LinuxCNC

Install LinuxCNC 2.9.8 or newer before MonoKrom. The VCP needs a running LinuxCNC instance.

## 2. Install the QtPyVCP fork

```bash
cd ~/dev
git clone https://github.com/kcjengr/qtpyvcp
cd qtpyvcp
git checkout pyside6
python3 -m pip install -e .
```

## 3. Install MonoKrom

```bash
cd ~/dev
git clone https://github.com/kcjengr/monokrom
cd monokrom
python3 -m pip install -e .
```

Generate the Qt resources before the first launch:

```bash
pyside6-rcc src/monokrom/common.qrc -o src/monokrom/common_rc.py
pyside6-rcc src/monokrom/plasma/monokrom.qrc -o src/monokrom/plasma/monokrom_rc.py
```

## 4. Install the simulation config

```bash
monokrom_plasma --install-sim
```

## 5. Start the simulator

```bash
linuxcnc ~/linuxcnc/configs/sim.monokrom/plasmac/plasmac_sim.ini
```

The LinuxCNC status window and the MonoKrom Plasma VCP should start together.

## Next steps

- [Verify the installation](debian_13_trixie/verify.md)
- [User Guide](user-guide/index.md) — operating the VCP
- [Integrator Guide](integrator-guide/index.md) — hardware and configuration
- [Troubleshooting](troubleshooting.md) — common startup and runtime issues
