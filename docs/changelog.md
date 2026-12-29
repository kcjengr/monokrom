# Changelog

All notable changes to MonoKrom Plasma will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `monokrom_plasma setup` subcommand — converts qtplasmac configs to MonoKrom
- Interactive 6-step wizard (`--wizard`) for config migration
- Non-interactive mode (`--from-config <path>`) for scripted migrations
- Auto-generated `[VTK]`, `[PLASMAC]`, `TWOPASS`, and `MDI_COMMAND` entries in INI
- Settings persistence via `config.yml` settings section + pickle (replaces `.prefs`)
- Auto-generated `custom_config.yml` with `confirm_exit`, `fullscreen`, `file_locations`
- Auto-generated `postgui.hal` from template (60+ VCP→plasmac nets)
- Auto-generated `user_buttons/` from `.prefs` BUTTONS section
- `setup.log` written to output directory documenting all changes
- Initial documentation structure (Sphinx + MyST + RTD theme)
- User guide (12 pages): Main tab, conversational, parameters, settings, statistics,
  probe, THC, arc start, recovery, sheet alignment, MDI
- Integrator guide (9 pages): Hardware setup, INI config, config migration, HAL connections,
  config.yml, postgui-HAL, user buttons, process database, customization
- Reference materials (5 pages): HAL pin map, persistent settings, G-code syntax,
  state machine, Quickshape reference
- GitHub Actions workflow for automated documentation builds
- Sphinx configuration with MyST Parser and Read the Docs theme

### Changed

- The backplot is QtPyVCP's Qt Quick 3D backplot (`Qt3D0`) instead of the VTK one, on the plasma
  and mill screens. It needs QtPyVCP 6.0.9-42.dev or later. VTK is no longer installed.

### Deprecated

- Nothing yet.

### Removed

- Nothing yet.

### Fixed

- Frame Job traces the part where it is, at its real size, also with a rotated sheet and with G20
  or G21 active. The whole outline is checked against the machine limits before anything moves,
  and G91 is never left active.
- Frame Job says on screen why it did not start: no cuts in the active work offset, a framing
  feed of 0, or an outline past the machine limits.
- The screen selects the cut process that the program asks for with its tool number. When several
  processes shared the same material, thickness and other filters, it selected the first of them.
- The process set with `DEFAULT_CUTCHART` is active after the start, and the machine, distance and
  pressure filters keep the values of the INI file.
- The HyperTherm 45, 65, 85 and 105 processes for inch machines are in inches. Their kerf, heights
  and feed rates were in mm. The same processes are now there for metric machines too. An existing
  config keeps its own `plasma_table.db`.
- The cut and pierce heights have three decimals on inch machines.
- The sample INI files name the HyperTherm 45 as the process database does.
- The sim configs start on LinuxCNC 2.10, which has no `iocontrol.0.lube` pin.
- The mill sim config starts: its display program is `monokrom_mill`.
- The mill screen no longer asks for a stylesheet that does not exist.
- `--install-sim` finds the sim configs of the Debian package.
- `distutils`, which Python 3.12 dropped, is no longer used.
- The Debian package asks for PySide6 and QtPyVCP instead of PyQt5.
- The qtplasmac settings file that the unit tests read is in the repository.

### Security

- Nothing yet.

## [0.0] - YYYY-MM-DD

### Added

- Initial release of MonoKrom Plasma VCP
- PySide6-based plasma cutting interface
- SQLite-backed process filter database
- 14 Quickshape primitives
- Cut recovery with 8-directional jog pad
- Consumable change offset management
- Sheet alignment with two-point rotation
- VTK backplot with breadcrumbs and WCS support
- Process logging (cut length, time, arc OK)
- MDI entry assistance
- YAML configuration with Jinja2 templating
- Persistent settings via pickle
- THC with PID tuning, VAD, void sensing, mesh mode
- Ohmic and float switch probing
- Arc start with puddle jump and torch pulse
- Simulation config for LinuxCNC sim

[Unreleased]: https://github.com/kcjengr/monokrom/compare/v0.0...HEAD
[0.0]: https://github.com/kcjengr/monokrom/releases/tag/v0.0
