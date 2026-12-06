# MonoKrom Plasma — Documentation Issue Triage

**Status:** open, working document
**Created:** 2026-09-29
**Method:** cross-reference of all `docs/**/*.md` against `src/monokrom/plasma/`, `config.yml`,
`mainwindow.ui`, `linuxcnc/configs/sim.monokrom/`, `pyproject.toml`

This is a **working triage sheet**, not documentation. It is untracked scratch and should be
deleted or gitignored once the work is done (see N22). It is *not* a replacement for
`docs/review.md` (2026-09-01 review, per-doc prose format) — that file is retained as-is.

## How to use

Fill in the **Response** column. Suggested values, kept short:

| Value        | Meaning                                                   |
| ------------ | --------------------------------------------------------- |
| `FIX DOC`    | Rewrite the doc to match the code                         |
| `FIX CODE`   | Code is wrong — implement or remove the control           |
| `REMOVE DOC` | Delete the passage until the feature is built             |
| `VERIFY`     | Needs checking before deciding                            |
| `WONT FIX`   | Known-wrong, accepted (please note why)                   |
| `SPEC`       | Doc is the spec; code is behind. Keep doc, fix code later |
| *(blank)*    | Not yet triaged                                           |

If a row needs splitting, doing, or deferring, add a note in the Response cell.
Reply text can be terse — the Ref column is the join key.

## Confidence legend

- **✓** — verified directly during this review (file:line quoted is authoritative)
- **○** — from a single audit pass, not independently re-verified. Re-check before editing.

## Standing decisions

1. **Scope is Plasma-only.** The Mill VCP is intentionally undocumented. Not an issue.
2. **MDI panel is functional.** It starts hidden and is shown by the MDI button, hidden again by
   MANUAL or AUTO (`mainwindow.ui:11060,11076,11092`; `mainwindow.py:200`). An earlier finding
   claiming it was unreachable was **wrong** and has been withdrawn — it came from checking only
   the `.py` files and missing the `.ui` `<connections>` block. `docs/user-guide/mdi.md` needs a
   visibility note (C01), not a retraction.
3. **Unwired controls come out of the docs** until they are built (see section 4).
4. **Canonical repo is `kcjengr/monokrom`.** References to `joco-nz/monokrom-vcp` are stale.
5. **`pyside6` is the go-forward branch; Debian 12/`main`/PyQt5 is legacy.**
   New work targets `pyside6`/Trixie. Debian 12 pages get a legacy banner.
6. **Document current packaging limitations; do not paper over them.**
   Deferred code/packaging fixes are tracked as M64–M71 and N20–N22.
7. **Phase 1 is accuracy and infrastructure only.**
   Content accuracy work follows after `AGENTS.md`, `developer-guide.md`, `README.md`,
   and the docs build are trustworthy.

## Phase 1 progress (2026-12-07)

- `AGENTS.md` rewritten: current branch policy, tests/CI, generated assets, docs workflow,
  packaging caveats, and deferred-fix IDs.
- `docs/developer-guide.md` replaced with the real modules/services/APIs, PySide6 usage,
  generated-resource workflow, tests, and `setup` migration flow.
- `README.md` corrected: canonical repo, pyside6/legacy D12 split, Python 3.10+, resource
  generation, `monokrom_plasma --install-sim`, quick-start link, docs dependencies.
- Docs build cleaned: `_build`/`_dev` excluded, stale build removed, orphan pages resolved,
  `statistics.png` reference removed, `probe.md` link fixed, unsupported lexers replaced.
- Docs CI now uses `docs/**` and `-W --keep-going`.
- `docs/_dev/` holds the internal review/image-table material; `docs/quick-start.md` added.
- New rows M64–M71 and N20–N22 record the deferred packaging/code fixes. M67–M71 and N20 are
  fixed on the docs side; M64–M66 and N21 remain code/packaging work.

> **Methodology note:** any "is this wired?" question must be answered from
> `src/monokrom/plasma/mainwindow.ui`'s `<connections>` block. The compiled `mainwindow_ui.py`
> is gitignored *and* stale (Sep 1 vs the `.ui` at Sep 4).

---

## 1. Blockers — fabricated or unreachable content

Content that was invented, describes UI that does not exist, or documents a
G-code/program that is never emitted. These are the highest-risk items: an integrator
following them will write a net that silently does nothing.

NOTE TO AGENT:  Anything that is not marked as "verfied" through a tick mark needs to be re-reviewed/verified before taking action.  If the Issue listed in the table changes then the Response needs to be seen as invalid and marked for rereview due to the changed Issue.  This IMPORTANT, so that you do not take action on a response that has become invalidated due to a changed issue.

| #    | Ref   | Location                                             | Issue                                                                                                                                                          | Response                                                                                                                                         |
| ---- | ----- | ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| B1   | B01 ○ | `user-guide/conversational.md:52-70`                 | Quickshape G-code output invented — real output has **no** Z moves, `G4` dwells or comment headers                                                             | FIX DOC                                                                                                                                          |
| B2   | B02 ○ | `conversational.md:13`                               | "appears in the editor" — file is written to a temp file and `loadProgram`'d immediately; editor never populated                                               | Editor is populated but there is no need to review and load as the code is immediately loaded on REFRESH                                         |
| B3   | B03 ○ | `conversational.md:42-43`                            | Lead-in "from material settings" — hard-coded `leadin=4` in all 14 generators                                                                                  | SPEC                                                                                                                                             |
| B4   | B04 ○ | `sheet-alignment.md:25`                              | Laser said to be on WORK tab — it is on JOG                                                                                                                    | FIX DOC                                                                                                                                          |
| B5   | B05 ○ | `sheet-alignment.md:28-30,60,65,69`                  | 4 wrong button names — actual are `LASER`, `REF ON EDGE`, `WCS 0,0 POINT`, `SHEET ALIGNMENT`                                                                   | FIX DOC                                                                                                                                          |
| B6   | B06 ○ | `sheet-alignment.md:72`                              | Angle formula invented — no expected-reference subtraction; code is plain `atan2`                                                                              | VERIFY                                                                                                                                           |
| B7   | B07 ○ | `sheet-alignment.md:85-91`                           | State machine invented (IDLE/WAIT_POINT_1/…) — no such states exist                                                                                            | VERIFY. Is the DOC representing a human statement machine not a technical/code one.  i.e. these are the process steps a perons is going through. |
| B8   | B08 ○ | `sheet-alignment.md:99`                              | "offset-corrected before angle calc" — raw positions are stored                                                                                                | The intent here is to show that effectively the laser's offset from the plasma torch is not an impact.  Perhaps redundant?                       |
| B9   | B09 ○ | `sheet-alignment.md:101`                             | Consumable change laser-offset claim — no laser offset is read                                                                                                 | FIX DOC                                                                                                                                          |
| B10  | B10 ○ | `sheet-alignment.md:74,128`                          | Single `G10 L2 P0 R` claimed; code sends 5 commands. "Fails silently" false — modal error box                                                                  | VERIFY                                                                                                                                           |
| B11  | B11 ○ | `sheet-alignment.md:107-108`                         | "Sheet Align" toggle button does not exist; chain resets by unchecking LASER                                                                                   | FIX DOC                                                                                                                                          |
| B12  | B12 ✓ | `main-tab.md:246`                                    | "Long press MACHINE POWER to exit" — no long-press handler. Exit is `EXIT MONOKROM` on DIAGNOSTICS                                                             | FIX DOC                                                                                                                                          |
| B13  | B13 ○ | `main-tab.md:248`                                    | "Exit Warning checkbox" does not exist — it is the `confirm_exit` config key                                                                                   | FIX DOC                                                                                                                                          |
| B14  | B14 ○ | `reference/hal-pin-map.md` (whole)                   | **~48 non-existent pins** (`thc-p/i/d`, `cut-chart`, `corner-lock`, `vad-threshold`, `arc-retry-delay`, `probe-height`…)                                       | VERIFY - how do you know they are non existent? Have you reviewed the HAL files or the relevant linuxcnc HAL component?                          |
| B15  | B15 ○ | `hal-pin-map.md:42-163`                              | ~40 parameter pins marked `IN/OUT`; nearly all are single-direction                                                                                            | VERIFY - how do you know they are single direction? Have you looked at the actual linuxcnc HAL component?                                        |
| B16  | B16 ○ | `hal-pin-map.md:72,87,68,211-220`                    | 6 wrong types — incl. a `string` type (HAL has no string type)                                                                                                 | This needs to be re read as I can not find a "string" type. I don't have confidence in the agents analysis.                                      |
| B17  | B17 ○ | `hal-pin-map.md`                                     | Missing real pins: `axis.{x,y,z}.eoffset`, `plasmac.state-out`, `pierce-count`, `z-height`, `thc-active`, `feed-upm`, `current-velocity`, `xy/z-offset-enable` |                                                                                                                                                  |
| B18  | B18 ○ | `hal-pin-map.md:237-246`                             | `qtplasmac_hal_map.txt` labelled "full pin map" — legacy dump, **0** `qtpyvcp` pins                                                                            |                                                                                                                                                  |
| B19  | B19 ○ | `reference/gcode-syntax.md:53-82`                    | Quickshape G-code structure invented                                                                                                                           | FIX DOC                                                                                                                                          |
| B20  | B20 ○ | `gcode-syntax.md:88-123`                             | Arc start sequence invented — it is LinuxCNC's preprocessor, not MonoKrom                                                                                      | FIX DOC                                                                                                                                          |
| B21  | B21 ○ | `gcode-syntax.md:129-160`                            | Hole-cutting examples invented; `I`/`J` used as separate centres, doc treats as one offset                                                                     | FIX DOC                                                                                                                                          |
| B22  | B22 ○ | `gcode-syntax.md:277-289`                            | "G-Code Validation" section — no validation code exists                                                                                                        | REMOVE DOC                                                                                                                                       |
| B23  | B23 ○ | `gcode-syntax.md:254-275`                            | `MONOKROM_MATERIAL` / `MONOKROM_CUSTOM_PARAM` — zero occurrences in codebase                                                                                   | It is referring to the magic comment that starts with "(o=". Do a code search for that under qtpyvcp in the plasma gcode processor.              |
| B24  | B24 ○ | `reference/state-machine.md:3-5`                     | Attributed to MonoKrom; it is the LinuxCNC `plasmac` component. Graphviz is a copy of `plasmac_state_mapping.dot`                                              | FIX DOC                                                                                                                                          |
| B25e | B25 ○ | `state-machine.md:149-159`                           | `plasmac.state` does not exist (it is `state-out`); `state-name` string pin impossible                                                                         | FIX DOC                                                                                                                                          |
| B26  | B26 ○ | `developer-guide.md:53,69,90,184,209,222,336`        | Wrong module paths — no `services/` package; `main_window.py` should be `mainwindow.py`                                                                        | FIX DOC                                                                                                                                          |
| B27  | B27 ○ | `developer-guide.md:185,324,349`                     | `PyQt6` imports; project hard-forces `QT_API=pyside6` (`__init__.py:4`)                                                                                        | FIX DOC                                                                                                                                          |
| B28  | B28 ○ | `developer-guide.md:44-58,248-267`                   | `HALBridge` API invented — no `get_pin()`, no signals, no pin-type arg, no YAML config                                                                         | FIX DOC                                                                                                                                          |
| B29  | B29 ○ | `developer-guide.md:60-77`                           | `ProcessFilterService` invented — no `get_cuts()`, `add_cut()` or signals                                                                                      | FIX DOC                                                                                                                                          |
| B30  | B30 ○ | `developer-guide.md:79-97`                           | `ShapeGeneratorService` invented — no `generate_circle()`, `save_gcode()` or `material` arg                                                                    | FIX DOC                                                                                                                                          |
| B31  | B31 ○ | `developer-guide.md:99-105`                          | Consumable change described as a "state machine" — it is 3 button handlers                                                                                     | FIX DOC                                                                                                                                          |
| B32  | B32 ○ | `developer-guide.md:123-129`                         | `FileOpsService` "program validation" — not implemented                                                                                                        | FIX DOC                                                                                                                                          |
| B33  | B33 ○ | `developer-guide.md:286-290`                         | `MONOKROM_DEBUG=1` — no code reads it. Real knobs are `--log-level` / `--log-file`                                                                             | FIX DOC                                                                                                                                          |
| B34  | B34 ○ | `troubleshooting.md:226-244`                         | 8 quoted error strings exist **only** in that file                                                                                                             |                                                                                                                                                  |
| B35  | B35 ✓ | `integrator-guide/process-db.md:19-36,86-90`         | DB/CSV schema wrong — no `gas` column; `cut_feed_rate`→`cut_speed`, `kerf`→`kerf_width`, `cut_amperage`→`amps`                                                 | NOTE: that the CSV schema is NOT the same as the DB.  The CSV gets converted into the DB schema on loading by the code that reads it.            |
| B36  | B36 ✓ | `process-db.md:136,184`                              | Buttons `ADD NEW CUT` / `UPDATE CUT` — actual `ADD` / `SAVE`                                                                                                   | FIX DOC                                                                                                                                          |
| B37  | B37 ✓ | `process-db.md:204-212`                              | "auto-generated `<machine_name>_material.cfg`" is fiction; `example_material.cfg` is a hand-written PlasmaC file                                               | REMOVE DOC                                                                                                                                       |
| B38  | B38 ✓ | `postgui-hal.md:36-40`                               | `plasmac.x-min-limit` → real `plasmac.axis-x-min-limit`; values `-2.0`→`-2.001`; uses `setp` where the shipped file uses INI nets                              |                                                                                                                                                  |
| B39  | B39 ○ | `postgui-hal.md:52,53,84-86,112,134,137,140,143`     | 8 non-existent pins (`cut-chart`, `cut-amperage`, `thc-p/i/d`, `arc-retry-delay`, `cornerlock`, `thc-up/down`, `arc-ok`)                                       |                                                                                                                                                  |
| B40  | B40 ✓ | `postgui-hal.md:162`                                 | `machine-is-homed` undefined — nothing drives it                                                                                                               |                                                                                                                                                  |
| B41  | B41 ✓ | `postgui-hal.md:171-174`                             | `pendant.macro0` — component is `pdnt`; and `MDI_COMMAND` is wired to `debug`, not `halui.mdi-command`                                                         |                                                                                                                                                  |
| B42  | B42 ✓ | `config-yml.md:65`                                   | Path doubled: `src/monokrom/src/monokrom/plasma/config.yml`                                                                                                    |                                                                                                                                                  |
| B43  | B43 ✓ | `config-yml.md:175`                                  | `new_process.ui` is in `widgets/`, not the plasma root                                                                                                         |                                                                                                                                                  |
| B44  | B44 ✓ | `config-yml.md:180-191` + `customization.md:272-280` | `gcode_editor` schema invented — real keys are `gcode_editor_style_defaults` (`font_point_size`, `line_number_area_color`…)                                    |                                                                                                                                                  |
| B45  | B45 ✓ | `config-yml.md:195-214` + `customization.md:286-297` | `gcode_syntax` schema invented — real is `gcode_syntax_profile` (`model`, `syntax_styles`, `setting`)                                                          |                                                                                                                                                  |
| B46  | B46 ✓ | `config-yml.md:218`                                  | "over 110 persistent settings" — actually **68**                                                                                                               |                                                                                                                                                  |

---

## 2. Major — wrong facts; following the doc will fail

| #   | Ref   | Location                                               | Issue                                                                                                                                                 | Response |
| --- | ----- | ------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- | -------- |
| M1  | M01 ○ | `thc.md:36,229,257,343` + `settings.md:131`            | THC/Torch/Ohmic panel said to be on **Settings** — it is CUT & MATERIAL → CUT & PROCESS                                                               |          |
| M2  | M02 ○ | `thc.md:273,365`                                       | `plasmac.corner-lock` → `plasmac.cornerlock-enable`; "not a UI checkbox" is false — driven by VELOCITY ANTI DIVE                                      |          |
| M3  | M03 ○ | `thc.md:202-210`                                       | VAD Threshold net goes to **corner lock**, not VAD                                                                                                    |          |
| M4  | M04 ○ | `thc.md:212-217`                                       | Label is `VOID OVERRIDE`, not "VAD Override"; and it has no active HAL net                                                                            |          |
| M5  | M05 ○ | `thc.md:229-237`                                       | Void Anti Dive checkbox has no active HAL connection (commented out)                                                                                  |          |
| M6  | M06 ○ | `thc.md:327-337`                                       | `plasmac.mode` has no UI control — operator cannot select a mode from the panel                                                                       |          |
| M7  | M07 ○ | `probe.md:18`                                          | "Ohmic Probe Enable" → actual `OHMIC SENSE`                                                                                                           |          |
| M8  | M08 ○ | `probe.md:62`                                          | "Probe tab" does not exist — PROBE TEST is on SETTINGS → PROBING & MOTION                                                                             |          |
| M9  | M09 ○ | `probe.md:57-58`                                       | Probe Speed 300→**200**; Probe Height 14.0→**15.0**                                                                                                   |          |
| M10 | M10 ○ | `probe.md:134`                                         | DRO touch-off button is labelled `X`/`Y`/`Z`, not `0`                                                                                                 |          |
| M11 | M11 ○ | `probe.md:140-141`                                     | **Safety**: the button sends `G10L20P0Z0` — it redefines the WCS origin, not "display only"                                                           |          |
| M12 | M12 ✓ | `parameters.md:3`                                      | No "Parameters" tab — the first tab is `CUT & PROCESS`                                                                                                |          |
| M13 | M13 ○ | `parameters.md:31,154,159`                             | "SUB-LIST" → actual group title `CUT LIST CHOICE`; also hidden unless >1 match                                                                        |          |
| M14 | M14 ○ | `parameters.md:9-14`                                   | `PROCESS EDITOR` and `STATISTICS` tabs undocumented                                                                                                   |          |
| M15 | M15 ✓ | `settings.md:209-210`                                  | Consumable offsets `7.99900` → **0.0**                                                                                                                |          |
| M16 | M16 ✓ | `settings.md:124`                                      | Spot Threshold `0` → **0.1** (widget `decimals=0` renders "0")                                                                                        |          |
| M17 | M17 ○ | `settings.md:66,116`                                   | "minus button muted" is false for Height Per Volt and Spot Threshold                                                                                  |          |
| M18 | M18 ○ | `settings.md:73-74`                                    | OK Low has `maximum=60.0` equal to its default — can never be raised                                                                                  |          |
| M19 | M19 ○ | `settings.md:37,42`                                    | `thc_feed_rate` is INI-derived (`MAX_VELOCITY*60/2` = 7200), not a stored default; it is a read-only label                                            |          |
| M20 | M20 ○ | `recovery.md:11-12,20`                                 | JOG tab said to be the right column — it is the **middle** column                                                                                     |          |
| M21 | M21 ○ | `recovery.md:50`                                       | "Lower Z" step is impossible — there is no Z jog in recovery, and entering recovery *hides* the Z jog buttons                                         |          |
| M22 | M22 ○ | `recovery.md:57-58`                                    | Cancel Movement does not exit recovery or clear offsets                                                                                               |          |
| M23 | M23 ✓ | `arc-start.md:195`                                     | Arc Retry Delay `5.0` → **60.0** s                                                                                                                    |          |
| M24 | M24 ✓ | `arc-start.md:215`                                     | Torch Pulse `1.0` → **0.3** s                                                                                                                         |          |
| M25 | M25 ✓ | `arc-start.md:207`                                     | Hysteresis "20 V" → **190 V** (250 − 60)                                                                                                              |          |
| M26 | M26 ✓ | `arc-start.md:148`                                     | Puddle Jump Height is a **percentage**, not mm                                                                                                        |          |
| M27 | M27 ✓ | `arc-start.md:8-21`                                    | Arc start sequence attributed to MonoKrom; it is LinuxCNC's preprocessor. Quickshapes pass `gp/jh/jd = 0`, so puddle jump never occurs for shapes     |          |
| M28 | M28 ○ | `statistics.md:3-4`                                    | Statistics is a sub-tab of CUT & MATERIAL, not a right-column panel                                                                                   |          |
| M29 | M29 ○ | `statistics.md:22-30`                                  | Arc OK indicator is not in Statistics — it is a RUN & MONITOR LED                                                                                     |          |
| M30 | M30 ○ | `statistics.md:34-41`                                  | Session Information fields (Session Start, Current Program, Total Cuts, Machine State) — **none exist**                                               |          |
| M31 | M31 ○ | `main-tab.md:103-105`                                  | Bottom-left interlock status message — no such widget or string                                                                                       |          |
| M32 | M32 ○ | `main-tab.md:181`                                      | "LASER OFF" button does not exist; the actual control is `LASER` on the JOG tab                                                                       |          |
| M33 | M33 ○ | `main-tab.md:64`                                       | `ACTIVE CUT PROCESS` is a plain QLabel, not clickable                                                                                                 |          |
| M34 | M34 ✓ | `main-tab.md:179-183`                                  | Only 2 of **10** user buttons documented                                                                                                              |          |
| M35 | M35 ○ | `mdi.md:101-104`                                       | ROW UP/DOWN reorder the **MDI command queue**, not the keypad layout (`→ mdihistory.moveRowItemUp/Down`)                                              |          |
| M36 | M36 ○ | `quickshape-reference.md` (13 entries)                 | 9 of 14 shapes have wrong parameter lists — Convex Rect has no Corner Radius; Lifting Lug, Exhaust Flange, N-Square, Angle Gusset substantially wrong |          |
| M37 | M37 ○ | `quickshape-reference.md:37-51,64-81`                  | Generated G-code blocks invented                                                                                                                      |          |
| M38 | M38 ○ | `quickshape-reference.md:276-291`                      | "All quickshapes apply kerf compensation" is false — `n_square` has a `TODO` and skips it; smart-hole setting names are wrong                         |          |
| M39 | M39 ○ | `quickshape-reference.md:300-309`                      | Plasma start/stop sequence invented                                                                                                                   |          |
| M40 | M40 ✓ | `developer-guide.md:166,271`                           | "no linter/typecheck" and "no test framework" — `.mypy.ini` + 12 test modules + pytest config all exist                                               |          |
| M41 | M41 ✓ | `developer-guide.md:151`                               | `requirements-dev.txt` does not exist; dev deps are in `pyproject.toml`                                                                               |          |
| M42 | M42 ✓ | `troubleshooting.md:82-86`                             | `ESTOP_TYPE` `1` = **hidden**, `2` = button — not "software controllable"                                                                             |          |
| M43 | M43 ✓ | `troubleshooting.md:88`                                | "verify `estop-out` is connected" — there is no `estop-out` net in the shipped HAL                                                                    |          |
| M44 | M44 ✓ | `troubleshooting.md:174`                               | Broken link `probe.md` → should be `user-guide/probe.md`                                                                                              |          |
| M45 | M45 ✓ | `process-db.md:144-150`                                | 5 filter fields documented; **9** exist (missing linearsystem, pressuresystem, operation, quality)                                                    |          |
| M46 | M46 ✓ | `customization.md:47`                                  | `_variables.scss` does not exist → `_defaults.scss`; the `@import 'variables'` example will not compile                                               |          |
| M47 | M47 ✓ | `overview.md:53`                                       | "HALBridge … lazy factories" — no such pattern exists                                                                                                 |          |
| M48 | M48 ✓ | `overview.md:29-30,47`                                 | Consumable change and cut recovery called "state machines" — neither is                                                                               |          |
| M49 | M49 ○ | `overview.md:119`                                      | "Cut Recovery tab" — no such tab; it is a panel in JOG                                                                                                |          |
| M50 | M50 ○ | `overview.md:91`                                       | THC described as "on the Settings tab" — same error as M01                                                                                            |          |
| M51 | M51 ✓ | `README.md:90`                                         | `monokrom --install-sim` — that script is commented out (`pyproject.toml:44`)                                                                         |          |
| M52 | M52 ✓ | `README.md:74,151`                                     | Wrong repo URL `joco-nz/monokrom-vcp`; the remote is **`kcjengr/monokrom`**                                                                           |          |
| M53 | M53 ✓ | `README.md:74,83-84,157`                               | `cd monokrom-vcp` — the directory is `monokrom`                                                                                                       |          |
| M54 | M54 ✓ | `README.md:106`                                        | Dead link to `docs/quick-start.md` (does not exist)                                                                                                   |          |
| M55 | M55 ✓ | `README.md:31`                                         | References the removed screenshot `cut_material_config.png`                                                                                           |          |
| M56 | M56 ○ | `README.md:49,55` + `config-yml.md:111` + `AGENTS.md`  | **3-way conflict** on the qtpyvcp branch: `main`/`pyside6` vs `plasma_db`                                                                             |          |
| M57 | M57 ○ | `AGENTS.md`                                            | "No test framework, no typecheck" — both exist                                                                                                        |          |
| M58 | M58 ✓ | `AGENTS.md:38`                                         | Lists `mill/plasma.qss` (mill has no QSS) and `plasma/monokrom.qss` (actual is `plasma/plasma.qss`)                                                   |          |
| M59 | M59 ✓ | `config-yml.md:53-59,371-393` + `customization.md:265` | `.prefs` persistence error in 4 places — it is pickle                                                                                                 |          |
| M60 | M60 ○ | `persistent-settings.md:3,152-168`                     | Same `.prefs` error, plus `sim.pref` reset instructions target the wrong file                                                                         |          |
| M61 | M61 ✓ | `persistent-settings.md` + `config-yml.md` tables      | 16 wrong defaults; 14 names that are not settings; 2 settings missing (`plasma_overburn_adjustment`, `probe_test_time`)                               |          |
| M62 | M62 ○ | `config-yml.md:99`                                     | "stored in the machine configuration directory" — likely wrong (qtpyvcp default applies)                                                              |          |
| M63 | M63 ✓ | `config-yml.md:53-59,371-377,383-393`                  | `custom_config.yml` override examples omit the `data_plugins:` wrapper that the generated example uses — internally inconsistent                      |          |
| M64 | M64 ✓ | `debian/control:5,8-9`                                 | On the `pyside6` branch, Build-Depends/Depends still declare PyQt5 packages, `X-Python3-Version: >= 3.7`, and `Vcs-Git: .../monokrom-vcp.git` — contradicts PySide6, Python 3.10+, and the canonical repo | `FIX CODE` — deferred; document APT caveat |
| M65 | M65 ✓ | `docs/debian_13_trixie/installation.md:38-44` + `debian/postinst:5-21` + `src/monokrom/__init__.py:118-123` | APT install already copies `/usr/share/monokrom/linuxcnc` to `~/linuxcnc`; the docs then ask for `monokrom_plasma --install-sim`. The installed-package fallback checks repo-relative and `~/.local/share/monokrom/linuxcnc`, not `/usr/share/monokrom/linuxcnc`, so the step is redundant and can fail | `FIX CODE` + `FIX DOC` |
| M66 | M66 ✓ | `README.md:38`, `pyproject.toml:23`, `debian/control:9` | Python 3.7 claim is false. `hal_bridge.py:70` uses `str \| int` (PEP 604), and PySide6 6.11 requires Python >= 3.10 | `FIX CODE` + docs to 3.10+ |
| M67 | M67 ✓ | `docs/conf.py`, `docs/_build`, `docs/user-guide/statistics.md:6`, `docs/troubleshooting.md:174` | Sphinx ingests stale `_build` sources because `exclude_patterns` is unset. Build had 56 warnings: orphan pages, missing `statistics.png`, broken `probe.md` xref, and unsupported `hal`/`ngc`/`csv` lexers. This blocks a `-W` gate | `FIX DOC` / docs infrastructure |
| M68 | M68 ✓ | `.github/workflows/docs.yml:7-10`                      | Path filter is `docs/`, not `docs/**`; doc-only pushes may not trigger. No `-W` warning gate | `FIX CODE` after M67 |
| M69 | M69 ✓ | `README.md:117`, `pyproject.toml:38-41`                | `pip install -e .[docs]` is not backed by a Poetry extra; the docs group also omits `linkify-it-py` | `FIX DOC` or add `[tool.poetry.extras]` |
| M70 | M70 ✓ | `README.md:76-84`, `docs/debian_13_trixie/installation.md:145-158`, `docs/debian_12_bookworm/installation.md:152-165` | Source installs do not generate `_rc.py` files. `mainwindow.py:19-20` imports `monokrom_rc`/`common_rc`, so a fresh clone can fail before launch. Require `pyside6-rcc` generation | `FIX DOC` |
| M71 | M71 ✓ | `README.md:37-40,49-50`, `docs/debian_12_bookworm/index.md:1-3` | Debian 12 is legacy per decision, but README and docs present Debian 12 and 13 equally. Add a legacy banner and point users to `pyside6`/Trixie | `FIX DOC` |

---

## 3. Minor

| #   | Ref   | Location                                         | Issue                                                                                           | Response |
| --- | ----- | ------------------------------------------------ | ----------------------------------------------------------------------------------------------- | -------- |
| N1  | N01 ○ | `settings.md:166-169`                            | DRO format defaults shown as `%9.4f` — the widget uses `%.4f` (no width)                        |          |
| N2  | N02 ○ | `parameters.md:165`                              | `plasma_table.db` location unverified; conflicts with `~/linuxcnc/nc_files/` in troubleshooting |          |
| N3  | N03 ○ | `statistics.md:8-20`                             | Cut Length/Time are the only HAL-fed values; 6 others are undocumented                          |          |
| N4  | N04 ○ | `probe.md:69`                                    | The 10 s hold is `probe_test_time` in config.yml, not a `.prefs` key                            |          |
| N5  | N05 ○ | `probe.md:145-147,157`                           | "Enable low-pass filter" — no VCP control exists                                                |          |
| N6  | N06 ○ | `sheet-alignment.md:43`                          | Group is `LASER, CAMERA && SCRIBE OFFSETS` on the MACHINE tab                                   |          |
| N7  | N07 ○ | `sheet-alignment.md:50`                          | Undocumented side effect: every handler forces MANUAL mode                                      |          |
| N8  | N08 ○ | `mdi.md:130-134,165-166`                         | PARAMS populates `P1`–`P10` (undocumented); lookup keys are unspaced (`G10L2`)                  |          |
| N9  | N09 ○ | `mdi.md:40`                                      | PROG/MACH EXTENT are `checked=false` by default (visual claim)                                  |          |
| N10 | N10 ○ | `conversational.md:12,22,44`                     | Button is `Refresh`; objectNames are `btn_0`–`btn_13`; `M3 $0 S1` undocumented                  |          |
| N11 | N11 ○ | `main-tab.md:74`                                 | UI text is `STOP\nABORT`, no slash                                                              |          |
| N12 | N12 ○ | `state-machine.md:88-89,141-147,166-179,183-185` | `CUT_MODE_01/02` descriptions identical; text diagrams contradict the graph on the same page    |          |
| N13 | N13 ○ | `gcode-syntax.md:14-28`                          | ~45 accepted G/M-words missing from the motion table                                            |          |
| N14 | N14 ○ | `gcode-syntax.md:45,287`                         | `M30` documented but absent from `mdi_text.py`                                                  |          |
| N15 | N15 ○ | `developer-guide.md:304`                         | `halcmd watch` — unverified subcommand                                                          |          |
| N16 | N16 ○ | `troubleshooting.md:33-39,191`                   | External paths and the `cuts` table name are unverified                                         |          |
| N17 | N17 ✓ | `image-table.md:10,17,19`                        | Stale: `settings.png` row, "REMOVED" screenshot still in README, missing `diagnostics.png`      |          |
| N18 | N18 ✓ | `changelog.md:51`                                | Literal `YYYY-MM-DD` placeholder                                                                |          |
| N19 | N19 ✓ | version spread                                   | `pyproject` 0.0 · `__init__.py` 0.0.1 · `config.yml` v0.0.5 · `conf.py` 0.1                     |          |
| N20 | N20 ✓ | `AGENTS.md:39`, `docs/troubleshooting.md:71`     | "HAL sockets" is inaccurate. The VCP uses the LinuxCNC Python API and `hal` module, not sockets | `FIX DOC` |
| N21 | N21 ✓ | `src/monokrom/mill/config.yml:43`, `AGENTS.md:54` | `mill/plasma.qss` is referenced/claimed but does not exist. Mill is not active and is not documented | `FIX CODE` or `REMOVE DOC` |
| N22 | N22 ✓ | `doc-issues.md:8`                                | Header references "N22" for scratch cleanup, but no N22 row existed. This file is also untracked, so future agents in a fresh clone cannot see the backlog | `FIX DOC` / decide tracking |

---

## 4. Unwired controls — remove from docs until functional

Agreed: these are real controls with no handler, so the documentation should not describe them
as working. All verified against the `.ui` `<connections>` block.

| #   | Ref   | Location               | Issue                                                                                                                     | Response                                       |
| --- | ----- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- |
| R1  | R01 ✓ | `parameters.md:41,159` | **DELETE** (`btn_del_run_process`) — declared, never connected, no handler                                                | `REMOVE DOC` (agreed)                          |
| R2  | R02 ✓ | `settings.md:230-233`  | Job Favorites **ADD** / **NEW** — not `<sender>`s                                                                         | `REMOVE DOC` (agreed)                          |
| R3  | R03 ✓ | `probe.md:145-147,157` | Ohmic X/Y offset settings exist (`config.yml:310-316`) but are never read                                                 | `REMOVE DOC` (agreed)                          |
| R4  | R04 ✓ | `statistics.md`        | **RESET** (`pushButton_11`) — not a `<sender>`. Doc's "restart the VCP" procedure is correct; just never implies a button | `REMOVE DOC` (agreed, verify no change needed) |
| R5  | R05 ○ | `thc.md:229-237`       | Void Anti Dive — checkbox has no active HAL net (see also M05)                                                            |                                                |

---

## 5. Coverage additions

| #   | Ref   | Location                       | Add                                                                                                                            | Response |
| --- | ----- | ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ | -------- |
| C1  | C01 ○ | `user-guide/mdi.md`            | **Visibility note** — panel hidden until MDI is pressed; hidden again on MANUAL/AUTO                                           |          |
| C2  | C02 ○ | `user-guide/recovery.md`       | Kerf-width step size, ±10 mm clamp, laser-offset compensation, and that STOP also exits recovery                               |          |
| C3  | C03 ○ | `user-guide/arc-start.md`      | `PULSE TORCH` momentary button (currently undocumented)                                                                        |          |
| C4  | C04 ○ | `user-guide/mdi.md`            | The 10 `GcodeP1`–`P10` parameter buttons                                                                                       |          |
| C5  | C05 ○ | `user-guide/main-tab.md`       | `USER1`–`USER10` (8 of 10 undocumented)                                                                                        |          |
| C6  | C06 ○ | `user-guide/conversational.md` | Note that quickshapes pass `gp/jh/jd = 0`, so puddle jump never occurs for shapes                                              |          |
| C7  | C07 ○ | `docs/`                        | `monokrom_plasma setup` migration tool — in changelog and `config-migration.md`, but absent from `README.md` and `overview.md` |          |
| C8  | C08 ○ | `docs/`                        | Plasma-only scope is never stated — a reader arriving at `docs/index.md` has no indication the Mill VCP is out of scope        |          |

---

## 6. Structure, cohesion, housekeeping

| #   | Ref   | Location                                          | Issue                                                                                                                                 | Response |
| --- | ----- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- | -------- |
| H1  | H01 ✓ | `docs/index.md`                                   | `reference/index.md`, `image-table.md` and `docs/review.md` are in **no** toctree — will not render, and Sphinx warns                 |          |
| H2  | H02 ✓ | repo root                                         | `review.md` exists twice — root (2025 code review) and `docs/review.md` (2026 doc review), different content                          |          |
| H3  | H03 ✓ | repo root                                         | Untracked scratch files: `refactor.md`, `installer_design.md`, `testing_plan.md`, `probe-ux-issues.md`, `doc_plan.md`, `hal_pins.txt` |          |
| H4  | H04 ✓ | repo root                                         | `monokrom-pickle/vcp_persistent_data.pickle` is untracked scratch — a user's saved state (earlier wording said "committed"; `git ls-files` does not list it) |          |
| H5  | H05 ✓ | repo                                              | `.ruff_cache/` nested inside `src/monokrom/plasma/`; `.mypy.ini` is gitignored so the mypy config is not shared                       |          |
| H6  | H06 ✓ | `config-yml.md` + `persistent-settings.md`        | Settings documented in two places, both wrong. Should be **one** generated page                                                       |          |
| H7  | H07 ✓ | `process-db.md:214-249` + `config-yml.md:379-393` | MySQL switch documented twice; the MySQL schema is unverifiable, and the shipped file uses `connect_string` not `db_host/db_port/…`   |          |
| H8  | H08 ✓ | `config-yml.md:30-47`                             | Docs' `custom_config.yml` example differs from the shipped one: `confirm_exit: false`, `NC Files: ~/Documents`                        |          |
| H9  | H09 ✓ | `config-yml.md:362` + `customization.md:321-328`  | `{% include "default_menubar.yml" %}` shown as active; it is commented out and `menu: null`                                           |          |
| H10 | H10 ○ | `docs/`                                           | No doc CI gate — add Sphinx `-W`, a link/image checker, and a `pyside6-uic` staleness check so this cannot recur                      |          |

---

## 7. Resolved / withdrawn

| Ref | Item                                                                                  | Resolution                                                                                                                                                                     |
| --- | ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| X1  | `mdi.md` — "MDI panel is hidden at startup and never shown; all controls unreachable" | **Withdrawn.** Incorrect. Verified `btnMdiState.clicked → mdiFrame.show()`. Root cause: the `.ui` `<connections>` block was not checked. See C01 for the actual remaining gap. |
| X2  | Mill VCP undocumented                                                                 | **Not an issue.** Plasma-only scope is intentional.                                                                                                                            |
