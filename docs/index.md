# MonoKrom Plasma Documentation

Welcome to the MonoKrom Plasma documentation. This is a custom PySide6-based Virtual Control Panel
(VCP) for LinuxCNC plasma cutting machines, built on the [QtPyVCP](https://www.qtpyvcp.com/)
framework ([source](https://github.com/kcjengr/qtpyvcp)).

This documentation covers the Plasma VCP. The Mill VCP is minimal and is intentionally out of
scope.

## What is MonoKrom Plasma?

MonoKrom Plasma is a feature-rich plasma cutting interface that leverages the concepts introduced
by [QTPlasmaC](https://linuxcnc.org/docs/html/customizing/qtplasmac.html) with additional
capabilities including:

- **Process Filter Database** — SQLite-backed cut parameter management with multi-field filtering
- **14 Quickshape Primitives** — Circle, rectangle, donut, flanges, gussets, and more
- **Cut Recovery** — 8-directional jog pad for recovering from interrupted cuts
- **Consumable Change** — Automated X/Y offset management for tip/wheel changes
- **Sheet Alignment** — Two-point coordinate system rotation with laser offset compensation
- **VTK Backplot** — 3D visualization of G-code programs
- **Process Logging** — Cut length, time, and arc OK statistics

## Documentation Sections

```{toctree}
:maxdepth: 2
:caption: Getting Started

overview
quick-start
debian_13_trixie/index
debian_12_bookworm/index
```

```{toctree}
:maxdepth: 2
:caption: User Guide

user-guide/index
```

```{toctree}
:maxdepth: 2
:caption: Integrator Guide

integrator-guide/index
```

```{toctree}
:maxdepth: 2
:caption: Reference

reference/index
```

```{toctree}
:maxdepth: 2
:caption: Other

troubleshooting
developer-guide
changelog
```

```{toctree}
:maxdepth: 1
:caption: Links

GitHub <https://github.com/kcjengr/monokrom>
LinuxCNC <https://linuxcnc.org>
QtPyVCP <https://www.qtpyvcp.com>
QTPlasmaC <https://linuxcnc.org/docs/html/customizing/qtplasmac.html>
```
