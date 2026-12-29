# G-code Verification & Preprocessor Plan

**Date:** 2026-12-29
**Status:** Phase 2 complete (2026-12-29)
**Decision (2026-12-29):** QtPyVCP branch `monokrom-testing` is the version MonoKrom builds on.
The five plasma filter commits stay on `monokrom-testing`; do not require a merge to `pyside6`
for this work. Documentation/packaging references should point at `monokrom-testing`.
**Scope:** MonoKrom Plasma G-code generation (`quickshapes.py`, `shape_generator.py`), the
QtPyVCP `plasma_gcode_preprocessor` filter, and how both are tested and verified.

Related working docs: `known-issues.md`, `testing_plan.md`, `doc_plan.md`,
`docs/_dev/review.md`.

---

## Environment Snapshot

| Item | Value |
| --- | --- |
| MonoKrom branch | `qt3d0-fixes-testing` (HEAD `9cfbd46`) |
| QtPyVCP checkout | `/home/james/dev/qtpyvcp_pyside6`, branch `monokrom-testing` |
| QtPyVCP relation | `monokrom-testing` is **5 commits ahead of `origin/pyside6`** (the 5 Plasma filter commits `c66ce556`..`4f168f13`) |
| QtPyVCP target branch | **`monokrom-testing`** — confirmed 2026-12-29 as the version MonoKrom builds on; no merge to `pyside6` required for this work |
| Installed package | editable install pointing at `/home/james/dev/qtpyvcp_pyside6` |
| Unit tests | 465 passing (`python3 -m pytest -q tests/plasma`) |
| Total collected | 534 = 465 unit + 69 e2e (skipped unless `--run-e2e`) |
| CI | Docs and release workflows only; **no test workflow** |
| Local dirt | MonoKrom: modified `.gitignore`, staged deletion of `Supporting-Collateral/hw-configs/monokrom_plasma/.vcp_persistent_data.pickle`; QtPyVCP: untracked `opencode.json` |

---

## Runtime G-code Pipeline

```text
MainWindow.clicked_qs_refresh / ShapeGeneratorService
  -> quickshapes.py builds raw line list
  -> temp .ngc written with writelines()
  -> qtpyvcp loadProgram(temp)
  -> LinuxCNC [FILTER] plasma_gcode_preprocessor  (every load in the sim too)
  -> preprocessed temp G-code
  -> rs274 interpreter + backplot + editor (STATUS.file)
```

The sim INI registers the filter (`linuxcnc/configs/sim.monokrom/plasmac/plasmac_sim.ini:62-66`),
so e2e tests that load a program already exercise the filter indirectly, even when the test
does not assert on its output.

### What the preprocessor does that MonoKrom depends on

- Requires `INI_FILE_NAME`, `CONFIG_DIR` env vars; imports `hal`/`linuxcnc`; creates a HAL
  component and log file at import time.
- Wraps the program in an `o<loop>` array/tiling loop; sets WCS via
  `G10 L2 P#<ucs_index> ... R#<blk_angle>` and restores it at the end of the loop.
- Rewrites parsed moves (X/Y/I/J/R) into named-variable expressions:
  `X[value*#<blk_scale>*#<shape_mirror>]`, etc.; flips G2/G3 when mirrored/flipped.
- Recognises magic material comments `(o=...)` and tool numbers `Txxxx`; updates the plasma
  DB and sets the `qtpyvcp.cutchart-id` HAL pin.
- Smart-hole detection: G3 full circles between M3/M5 on the torch spindle (`$0`) are replaced
  by generated multi-segment holes using HAL feed/kerf parameters (enabled by default).
- Splits remaining full circles into two half-circles.
- Uses the literal comment `;end post-amble` to place the loop trailer; other programs fall
  back to scanning for M2/M30.
- Leaves `M3 $0 S1`, `M5 $0`, `M5 $-1`, `M67 E3 Q...`, `M65/M68/M52/G64`, `M159 P601 Q0`
  mostly as pass-through, but parses M3/M5 into `command`/`params` for cut detection.

MonoKrom quickshape output therefore carries several implicit contracts with this filter:
pre/post-amble markers, `(o=...)` magic material field names, spindle selectors, numeric
I/J full circles, and reliance on the filter to split/rewrite/scale them.

---

## Verification Inventory (Current)

### Unit tests (`tests/plasma/`, 365 tests)

| Module | Tests | Notes |
| --- | --- | --- |
| `quickshapes_helpers` | 38 | Helper math (reflection, midpoint, slope) + preamble/postamble string presence |
| `quickshapes_shapes` | 63 | Mostly `"G2" in gcode`, line counts; no geometry validation |
| `shape_generator` | 33 | Dispatch + `len(lines) > 0`; no G-code contract checks |
| `process_filter` | 30 | Mocked plugin/HAL; CRUD against mocks only |
| `sheet_alignment` | 39 | Angle math + HAL command sequence |
| `cut_recovery` | 26 | HAL pin state machine |
| `hal_bridge` | 23 | Injection/fallback |
| `mdi_panel` | 15 | Text editing + param lookup |
| `file_ops` | 13 | Load/save/reload with injected loader |
| `consumable_change` | 7 | Offset state machine |
| `setup` | 78 | Migration tool, uses `Supporting-Collateral/hw-configs/` fixtures |

Gaps:

- No direct unit tests for `mainwindow.py` (838 lines): `frame_work`, `single_cut_limits`,
  `zero_wcs_xy`, `probe_test`, `force_cutchart_reload`, `_create_hal_pins`,
  `cutchart_pin_update` (only via e2e), `save_file`.
- No tests for `quickshapes.py` geometry (arc endpoints, radius consistency, contour closure,
  kerf/lead-in offsets) or for the generated program as a whole.
- No tests for the shared magic-material contract with the preprocessor.

### E2E suite (`tests/e2e/`, 65 collected)

- Harness copies the sim config to a temp dir, starts LinuxCNC headless (`DISPLAY = dummy`),
  launches the VCP in-process, runs one pytest process per file with timeout+retry
  (`scripts/run-e2e.sh`) to work around the HAL poller deadlock (`KI-02`).
- Covers startup/tabs, HAL contract, jog, power/estop/homing, MDI queue/motion, process
  filters and cutchart pin, all 14 shapes generating files, program load/run/pause/abort,
  sheet alignment, user buttons, load/reload, transform panel, DRO/homed state, exit.
- Because the sim configures `[FILTER]`, program loads run the real preprocessor.
- Weak points:
  - `test_quickshapes.py` only checks post-amble presence and final `M30`; generated files are
    never loaded/run through the filter.
  - `test_transform_values_reach_preprocessor` only checks header variables
    (`#<shape_mirror>`, `#<blk_scale>`, ...), not transformed move coordinates.
  - `test_run.py` uses a trivial `G21 G90 / G0 X5 Y5 / M2` program, not MonoKrom output.
  - Save test is skipped (`KI-04`, `GCodeEditor.saveFile()` not exposed).
  - No e2e for Frame Job, cut recovery, consumable change, or smart holes/pierce mode.
- Local-only; not in CI.

### Preprocessor tests

- **None committed.** `qtpyvcp_pyside6/tests/tools/` contains only a stale
  `test_plasma_gcode_preprocessor.cpython-313-pytest-8.4.2.pyc`; the source file is gone.
  The pyc exposes 7 test function names (spindle selector/speed parsing, M3 default spindle,
  loop trailer placement with/without post-amble, M2 end). Nothing in git history.
- The 5 recent filter commits have no tests.

---

## Findings

Severity: **High** = wrong cut output or unverifiable core dependency; **Medium** = correctness
risk / test blind spot; **Low** = hygiene.

| ID | Severity | Finding | Evidence |
| --- | --- | --- | --- |
| G-01 | High | **Magic material field mismatch.** MonoKrom emits `cm=` and omits `mc=`/`na=`. Preprocessor reads `mc` for material code and `na` for process name; `cm` is ignored. `active_materialid` is therefore not set by a quickshape's magic comment, affecting smart-hole/HiDef lookup and tool-99999 DB updates on inch/metric machines. | `quickshapes.py:43-51`; `plasma_gcode_preprocessor.py:579-654` |
| G-02 | High | **Donut duplicates the preamble and forces metric.** `ShapeGeneratorService._common_params()` appends preamble + magic material, then `quickshapes.donut()` appends `preamble(lines)` with default `metric=True`. On an imperial machine the output starts `G20 ... G21 ...`, so the donut runs in metric with inch-valued dimensions. Confirmed by running `ShapeGeneratorService.generate(2)` with metric mocked False: 2 preambles, `G20` then `G21`. | `shape_generator.py:101-109`; `quickshapes.py:166` |
| G-03 | High | **Quickshapes assume mm on inch machines.** All 14 service calls pass `leadin=4` (4 inches on an imperial machine). `preamble()` always emits `G64 P0.025 Q0.025` with an "0.025mm" comment (0.635 mm in inch mode). The `conv` argument is unused throughout `quickshapes.py`. | `shape_generator.py` (14 `leadin=4` calls); `quickshapes.py:28` |
| G-04 | Medium | **Missing newline merges two G-code lines.** In `exhaust_flange` slot-equals-bolt-diameter path, `lines.append(f"G3 I{-(bd/2)-ikh}")` lacks `\n`, concatenating with the following `M67 E3 Q100`. Works only because LinuxCNC/preprocessor tokenise without needing whitespace. | `quickshapes.py:619` |
| G-05 | High | **Filter changes are untested.** Five commits rewriting parser/moves/offsets/holes exist on `monokrom-testing` (now confirmed as the build target). There are still no committed tests for them; documentation still says to install `pyside6`. | `git log origin/pyside6..monokrom-testing`; `tests/tools/` |
| G-06 | Medium | **Smart-hole heuristic is fragile.** Backward search for last X/Y ignores the active modal group despite the comment; only G3, relative arc centre, known floats and start==end qualify. Default-on hole detection replaces MonoKrom quickshape hole cuts (including lead-ins) with preprocessor geometry; no test asserts intended result. | `plasma_gcode_preprocessor.py:1520-1554`, `flag_holes` |
| G-07 | Medium | **Sublist selection does not sync HAL/pins.** `filter_sub_list_select()` updates `_tool_number`/`_material_thickness` but not `qtpyvcp.material-id` or widget pin values, unlike `param_update_from_filters()`. | `process_filter.py:123-140` vs `90-106` |
| G-08 | Medium | **Save path unverified/broken in current build.** `FileOpsService.save_file()` calls `gcode_editor.saveFile()`, which is not exposed (`KI-04`); e2e test is skipped. | `file_ops.py:44-57`; `tests/e2e/test_file_ops.py:69` |
| G-09 | Medium | **E2E does not verify coordinate rewriting or filter output of shape jobs.** Transform test only greps header lines; quickshape test doesn't load/run; run test uses trivial G-code. | `tests/e2e/test_transform.py`, `test_quickshapes.py`, `test_run.py` |
| G-10 | Medium | **Filter is hostile to unit tests.** Import reads `INI_FILE_NAME` directly, creates log file in `CONFIG_DIR`, imports `hal`/`linuxcnc`, creates HAL component; `main()` creates DB and reads HAL pins. Simplest fix is lazy init/injection. | `plasma_gcode_preprocessor.py:30-169`, `2095-2175` |
| G-11 | Medium | **No test CI gate.** `.github/workflows/` has only docs and release builds. Regressions are not caught on push/PR. | `.github/workflows/` |
| G-12 | Low | **MainWindow has no unit tests**; core geometry logic (`frame_work`) is only indirectly touched, if at all, by e2e. | `src/monokrom/plasma/mainwindow.py` |
| G-13 | Low | **E2E retry wrapper can mask flakes** from `KI-02` (HAL poller deadlock); local-only and slow. | `scripts/run-e2e.sh` |
| G-14 | Low | **Stale docs/strings:** developer guide says 365 tests while 430 are collected; preprocessor docstring refers to `plasma_db`; `plasma-overburn-distance.out` / `plasma-overburn-start-distance.out` are referenced only in commented-out code while 35 HAL pins are read overall. | `docs/developer-guide.md:223`; preprocessor docstring; `plasma_gcode_preprocessor.py:1464-1493` |

---

## Preprocessor Contract Checklist (MonoKrom Output)

Use these as assertions in tests:

1. Program starts with at most one `;begin pre-amble`; unit mode is `G20` xor `G21`, matching machine metric setting.
2. Magic material line is `(o=0, ...)` and includes every key the preprocessor reads: `ph`, `pd`, `ch`, `fr`, `kw`, `mt`, `mc`, `na`, `th`, `ca`, `cv`, `pe`, `jh`, `jd` (with sensible defaults where optional).
3. `M3 $0 S1` / `M5 $0` pairs are balanced; `M5 $-1` present in postamble.
4. `;end post-amble` present exactly once, before `M30`.
5. Every generated line is newline-terminated and parseable by the preprocessor's `code_only`/`read_words`.
6. Full circles use either explicit I/J or no X/Y with I/J; both remain valid after scaling/mirroring.
7. No G41/G42 cutter compensation (preprocessor turns it into an error + REMOVE).
8. Unsupported `#<...>` lines do not get double-scaled (preprocessor passes through lines already containing `blk_scale`/`shape_mirror`/`shape_flip`).

---

## Plan

### Phase 1 — Make the preprocessor testable, committed, and on the right branch

- [x] Decide branch strategy for the 5 `monokrom-testing` filter commits: **resolved 2026-12-29 — `monokrom-testing` is the version MonoKrom builds on.** No merge to `pyside6` required; update docs/packaging references that currently point at `pyside6` for QtPyVCP.
- [x] Refactor `plasma_gcode_preprocessor.py` minimally for testability (2026-12-29):
  - moved env/INI/log/HAL init out of module import into `configure_units()`,
    `configure()`, `init_logging()` and `init_hal()`; imports of `hal`/`linuxcnc` are optional;
  - added injectable `configure(db=..., hal_module=...)` and `PreProcessor(out=..., err=...)`
    (defaults keep CLI behaviour; `HoleBuilder`/`PierceBuilder` write to the injected stream);
  - `hal.component('dummy')` creation moved from import into `init_hal()` as before CLI use.
- [x] Add `qtpyvcp_pyside6/tests/tools/test_plasma_gcode_preprocessor.py` (31 tests, 2026-12-29).
  Covered so far:
  - `code_only`, word/formula/named-variable reading, move parsing, Z skipping, own-factor passthrough;
  - spindle `M3`/`M5` selectors and default/backup spindle;
  - magic material parsing, non-zero `o=` passthrough, tool change valid/invalid/M6, tool 99999 update and cutchart pin side effects;
  - cutter compensation removal;
  - coordinate scaling/mirroring and G2/G3 flip, full-circle split and G90.1 negative case;
  - smart holes (replacement, skipped without cut process, G2 ignored, G91 ignored), pierce mode;
  - loop trailer at `;end post-amble`, before M30 without postamble, tiling WCS restore;
  - preparsed detection/dump and mm/inch unit configuration.
  Still to add:
  - `%` first-line handling / skipped-line (`/`) behavior;
  - formulas with `ATAN`, skipped blocks, scribe `$1` and kerf > radius edge cases;
  - golden filtered output for a generated MonoKrom quickshape in metric and inch.
- [x] Acceptance (partial): the 31 new tests pass headless (`pytest -q
  tests/tools/test_plasma_gcode_preprocessor.py` → 31 passed) with no LinuxCNC/HAL/DB/env.
  Full QtPyVCP suite: **169 passed, 2 skipped, 0 failed** after rebuilding the stale native
  backplot extension (`qnative --backplot`), which fixed the pre-existing
  `tests/widgets/test_qtquick3d_properties.py::test_load_program_builds_path_rows` failure.
  Committed on `monokrom-testing` in `/home/james/dev/qtpyvcp_pyside6` as `2e63734f`
  ("Plasma filter: make preprocessor testable and add filter tests"); rebuilt `.so` artifacts
  are gitignored and untracked `opencode.json` was left alone.
- [x] Coverage baseline measured (2026-12-29): 75% line coverage (309/1214 statements missed)
  of `plasma_gcode_preprocessor.py` from the new unit tests; branch coverage not measured.
- [x] Regression found and fixed during headless e2e validation: `init_hal()` discarded the
  `hal.component('dummy')` object, so Python HAL raised `RuntimeError: Cannot call before
  creating component` on every pin read and the filter produced no output. `init_hal()` now
  keeps `_hal_component` alive; unit test `test_init_hal_keeps_component_reference` covers it.

### Phase 2 — Lock down MonoKrom G-code emission

**Status: complete (2026-12-29).** Slice commits on `qt3d0-fixes-testing`:
- `3809051` — G-01 magic material contract (`mc`, `na`, thickness, THC; remove `gp`/`cm`).
- `0f454ac` — G-02 donut duplicate preamble removal.
- `a624ea4` — G-03 unit-aware lead-in and `G64` tolerance.
- `faeb254` — G-04 exhaust-flange G3 newline.
- `0bb1bc7` — shared mocks, 14×2 contract/geometry tests, 28 golden files, and
  `test_vcp_generated_quickshape_runs` headless e2e.

Verified: `python3 -m pytest -q tests/plasma` → 465 passed;
`./scripts/run-e2e.sh tests/e2e/test_gcode_filter.py` → 4 passed;
`./scripts/run-e2e.sh tests/e2e/test_quickshapes.py` → 15 passed.

Detailed build specification (source of truth for implementation; status tracked here as slices complete):

#### 1. G-01 — Align `magic_material()` with the preprocessor

Files: `src/monokrom/plasma/quickshapes.py`, `src/monokrom/plasma/shape_generator.py`,
`tests/plasma/test_quickshapes_helpers.py`, `tests/plasma/test_shape_generator.py`.

Preprocessor contract (`CodeLine.parse_material`): mandatory keys `o`, `ph`, `pd`, `ch`, `fr`;
optional `kw`, `mt`, `th` (int, 1=THC on / 0=off), `ca`, `cv`, `pe`, `jh`, `jd`, `na`, `mc`.
Unknown keys are ignored. `mc` is looked up against `PLASMADB.materials().code` to set
`active_materialid`; `na` sets `process_name`. The magic line is wrapped in parentheses, so
`na` must not contain commas, parentheses, or newlines.

Required signature:

```python
def magic_material(kw, ph, pd, ch, fr, mt, th=0, ca=0, cv=0, pe=0,
                   jh=0, jd=0, na=None, mc=None, lines=None):
```

- Remove unused `gp`/`cm`; update all call sites/tests.
- Emit exact key order `o, kw, ph, pd, ch, fr, mt, th, ca, cv, pe, jh, jd, na, mc`; omit
  `na`/`mc` entirely when `None` or empty after cleaning.
- Formatting: `th={th:.0f}`, `ca={ca:.0f}`, `cv={cv:.0f}`, `mt={mt:g}`, other numerics as
  currently (`f"{value}"`).
- Line format:
  ` (o=0, kw=..., ph=..., pd=..., ch=..., fr=..., mt=..., th=..., ca=..., cv=..., pe=..., jh=..., jd=..., na=..., mc=...)\n`
- Helper `_clean_tag_value(value)`: replace `,`, `(`, `)`, `\r`, `\n` with spaces, collapse
  whitespace, strip; omit key if empty.
- Keep the 4-line structure (`;` / `;begin material setup`, comment line,
  ` F#<_hal[plasmac.cut-feed-rate]>`, `;end material setup`).

`ShapeGeneratorService._common_params()` values:
- `metric = INFO.getIsMachineMetric()` (reuse for preamble/lead-in).
- `thickness = getattr(mw, "_material_thickness", 0)`; if falsy use `1` for `mt`.
- `th = 1 if getattr(mw, "thc_enabled").isChecked() else 0`; missing widget -> `0`.
- `na`: `mw.param_name` text if it has `.text()`, else `str(...)` if string; strip; empty or
  `"NONE"` -> `na=None`.
- `mc`: helper `_material_code(mw)`: if `mw` has `process_filter_service` with callable
  `get_current_cut`: non-empty list -> `cuts[0].material.code`; non-empty `str` -> stripped,
  else `None`. Sim DB: Mild Steel -> `ms`; others are `NULL` so `mc` is legitimately omitted.

Tests: magic-comment parser helper; emitted key set/value assertions; assert `cm`/`gp` never
emitted; `na="Mild Steel, 2mm (108V)"` -> `na=Mild Steel 2mm 108V`; None values omitted; line
count 4. Update `test_shape_generator` mock mainwindow with deterministic `param_name`,
`thc_enabled`, `_material_thickness=3.0`, and `process_filter_service.get_current_cut()`
returning material code `"ms"`; assert `na=Test Process`, `mc=ms`, `mt=3`, with a checked-THC
`th=1` case and absent-code `mc` omission.

#### 2. G-02 — Remove duplicate preamble from `donut()`

Files: `src/monokrom/plasma/quickshapes.py`, `tests/plasma/test_shape_generator.py`.

- Delete the `preamble(lines)` call inside `quickshapes.donut()` (around line 166). Do not add
  preamble logic to any other shape; `ShapeGeneratorService._common_params()` is the sole owner.
- `grep -n "preamble(" src/monokrom/plasma/quickshapes.py` should show only the definition.
- Tests: `ShapeGeneratorService.generate(2)` in metric/imperial has exactly one
  `;begin pre-amble` and one units line; direct donut tests assert shape content only.

#### 3. G-03 — Unit-aware lead-in and `G64` tolerance

Files: `src/monokrom/plasma/quickshapes.py`, `src/monokrom/plasma/shape_generator.py`,
`tests/plasma/test_quickshapes_helpers.py`, `tests/plasma/test_shape_generator.py`.

Add module constants in `quickshapes.py`:

```python
MM_PER_INCH = 25.4
G64_TOLERANCE_MM = 0.025
DEFAULT_LEADIN_MM = 4.0
```

`preamble(lines, metric=True)`:
- metric stays exactly ` G64 P0.025 Q0.025 (tracking tolerances: 0.025mm)\n`
- inch: ` G64 P0.000984 Q0.000984 (tracking tolerances: 0.000984in)\n`
  (`G64_TOLERANCE_MM / MM_PER_INCH` formatted `:.6f`).

`ShapeGeneratorService._common_params()`:
- `leadin = DEFAULT_LEADIN_MM if metric else DEFAULT_LEADIN_MM / MM_PER_INCH`
- return `(lines, kerf, internal_kerf, smart_hole, leadin)`
- update all 14 methods to unpack and pass `leadin=leadin` instead of `4`; keep `conv=1`
  (documented as unused; do not repurpose).
- Shape function defaults stay `leadin=4` (explicit program-unit values).
- Audit: only hard-coded mm constants are `G64` tolerance and default lead-in; do not alter
  geometry values or `fix()` rounding.

Tests: metric/inch preamble strings; circle lead-in distance 4.0 metric vs `4.0/25.4` inch
(tolerance 1e-4) with no `G21` in inch and `G64 P0.000984`; spy test monkeypatching all 14
`quickshapes` functions records `leadin` kwarg for every shape index and asserts unit-aware value.

#### 4. G-04 — Missing newline and line termination

Files: `src/monokrom/plasma/quickshapes.py`, `tests/plasma/test_quickshapes_shapes.py`.

- In `exhaust_flange`'s `build_slot` (`sw - bd == 0`): append `\n` to
  `lines.append(f"G3 I{-(bd/2)-ikh}\n")`.
- Audit for other append strings lacking `\n` (currently only this one).
- Test: parametrized over all 14 shapes, every line ends with `\n` and has no embedded newline
  except the trailing one; exhaust-flange slot test asserts separate `G3 I` and `M67` lines.

#### 5. Test suite expansion

**5a. Shared shape test fixture:** create `tests/plasma/quickshape_test_utils.py` (non-test) with
`MockValueWidget`, `MockCheckWidget`, `MockComboWidget`, `MockLabel` and
`make_mock_mainwindow(overrides=None, metric=True)` using existing deterministic defaults plus
`param_name=MockLabel("Test Process")`, `thc_enabled=MockCheckWidget(False)`,
`_material_thickness=3.0`, `process_filter_service.get_current_cut()` returning material `ms`.
Update `test_shape_generator.py` to import these helpers.

**5b. Contract tests:** `tests/plasma/test_quickshape_contract.py`, parametrized
`shape_index 0..13` × metric/imperial; patch `Info.getIsMachineMetric`. Assert:
1. non-empty, every line ends `\n`;
2. exactly one `;begin pre-amble` and one `;end post-amble`;
3. metric has ` G21 ` and no ` G20 `; inch has ` G20 ` and no ` G21 `;
4. exactly one magic comment; keys/values match mock widgets, `o=0`, `mt=3`, `th=0`
   (separate checked-THC case gives `th=1`), `na=Test Process`, `mc=ms`, no `cm`/`gp`;
5. `G64` line matches unit expectation;
6. balanced `M3 $0 S1` / `M5 $0` counts >=1; postamble `M5 $-1`, `M159 P601 Q0`, last G-code
   `M30`;
7. geometry validator: strip comments/spaces; parse `G0/G1/G2/G3` words; track XY; for every
   `G2/G3` with numeric I/J center = current + (I,J), assert
   `abs(hypot(start-center) - hypot(end-center)) <= 0.01` and radius > 0; full circles (no X/Y)
   must end at start exactly.

**5c. Golden files:** `tests/plasma/golden/quickshapes/{index}_{name}_{mm|inch}.ngc` (28 files:
`0_circle_mm.ngc`, `0_circle_inch.ngc`, ... `13_web_stiffener_inch.ngc`) generated from
`ShapeGeneratorService.generate(index)` with `make_mock_mainwindow()` and `Info` metric True/False,
written as `"".join(lines)`. Exact comparison; regenerate via `UPDATE_GOLDEN=1 python3 -m pytest
tests/plasma/test_quickshape_contract.py`.

**5d. Headless e2e:** add `test_vcp_generated_quickshape_runs` to `tests/e2e/test_gcode_filter.py`:
- `_reset_wcs(vcp)`; set G54 offset to (200, 200) via MDI `G10 L2 P0 X200 Y200 R0` (keeps shape
  around origin inside `-2.001 .. 1200.001` travel limits).
- Select shape 0 (circle), `id0_dbl_diam.setValue(40)`, click `btn_qs_refresh` (reuse `_generate`
  wait pattern from `tests/e2e/test_quickshapes.py` to capture temp path).
- Wait filtered editor text contains `#<blk_scale>` and `o<loop> endwhile`; assert at least two
  `G2 X[` split-circle lines and no VCP dialogs.
- Click `btnAutoState`, `btn_cycle_start`; wait `INTERP_READING`/`INTERP_WAITING` then
  `INTERP_IDLE`; assert `interpreter_errcode == 0`, no dialogs, final XY within 100..300 both axes.
- `finally`: reset WCS via `_reset_wcs(vcp)` (restore hole-detect checkbox only if changed).

#### Verification and acceptance

```bash
python3 -m pytest -q tests/plasma
./scripts/run-e2e.sh tests/e2e/test_gcode_filter.py
```

- Existing 365 unit tests + new unit tests pass.
- `tests/e2e/test_gcode_filter.py`: 4 passed (3 existing + generated quickshape).
- No duplicate preambles; no `G21` in inch output; all lines newline-terminated; magic keys match
  contract; all arc radius checks pass.
- Out of scope: do not modify QtPyVCP preprocessor, shape geometry, `fix()` rounding, `conv`
  behavior, Mill code, or unrelated services.

### Phase 3 — Cross-repo integration and e2e

- [x] Headless LinuxCNC validation test added (2026-12-29):
  `tests/e2e/test_gcode_filter.py` (4 e2e tests, 4 passed) loads and executes programs through
  the real LinuxCNC sim + `[FILTER] plasma_gcode_preprocessor` + VCP:
  - `test_filtered_arcs_and_full_circle_execute`: G2/G3 arcs and a full circle split into two
    halves run cleanly and finish at the expected position; filtered text shows array wrapper,
    loop trailer and split moves.
  - `test_filtered_transform_executes_at_transformed_position`: mirror + flip + scale 2 is
    applied to named-variable moves and the machine reaches the transformed (20, 12).
  - `test_filtered_smart_hole_executes`: MonoKrom-style preamble/magic material/M3/G3/M5 program
    is rewritten to a smart hole and runs cleanly from (50, 50) to the hole around (0, 0).
  - `test_vcp_generated_quickshape_runs`: a VCP-generated circle shape at WCS offset (200, 200)
    passes through the filter, is split into half circles, and executes cleanly in LinuxCNC.
  All assert `interpreter_errcode == 0` and no VCP dialogs.
- [ ] Fast in-process integration test (mock HAL + temp/in-memory DB) feeding generated quickshapes through the real preprocessor with hole detect on/off, mirror/flip/scale/tile on/off; assert output parses and preserves expected geometry/keywords.
- [ ] Extend e2e:
  - ~~load/run a generated quickshape through the real filter~~ (done:
    `test_vcp_generated_quickshape_runs`);
  - numerical assertion of transformed coordinates/arc direction in `test_transform.py`, not just header variables (headless execution now covers coordinates and arc acceptance; transform UI test still only checks header);
  - cover hole detection on/off, Frame Job refusal/success, cut recovery, consumable change;
  - re-enable save test after fixing `KI-04`.
- [ ] Add CI workflow for unit tests in MonoKrom and QtPyVCP (and optional self-hosted LinuxCNC e2e); address or explicitly quarantine `KI-02` instead of relying only on per-file retries.

### Phase 4 — Hygiene

- [ ] Fix `ProcessFilterService.filter_sub_list_select()` HAL/pin sync (G-07).
- [ ] Update stale docs (test counts, `plasma_db` wording); note QtPyVCP branch requirement.
- [ ] Add coverage reporting; decide whether a coverage threshold is realistic.
- [ ] Clean local working-tree state before implementing (`.gitignore`, staged pickle deletion, `opencode.json`).

---

## Further Investigations for Build Mode

Do these before or alongside Phase 1/2 to remove assumptions:

1. **Run the filter on real MonoKrom output in a live sim.**
   Start the sim + VCP, generate each of the 14 shapes, capture the raw temp file and the
   filtered output seen by the editor/backplot, and diff key sections. Inspect
   `gcode_preprocessor.log` in `CONFIG_DIR` for parse issues. Confirm whether the editor/backplot
   show the filtered file and whether smart-hole rewriting triggers on quickshape circles by
   default.
2. **Audit HAL pin contract between VCP and filter.**
   Enumerate all `hal.get_value`/`hal.set_p` pins in the preprocessor (35 found) and verify each
   exists on a running VCP with the expected type/range/default, especially hole/small-hole/
   HiDef/transform pins and `param-kerfwidth`. Note the two overburn pins only referenced in
   commented code. Check what happens if the VCP is not running (filter crashes in `parse()`).
3. **Resolve the QtPyVCP branch/dependency story.**
   Inspect `git log origin/pyside6..monokrom-testing` and decide intended merge path; check
   packaging/debian dependency on qtpyvcp and whether users get these filter fixes. Check why
   local `pyside6` branch is ahead of origin and whether `monokrom-testing` is published.
4. **Recover and review prior test intent.**
   Decompile/inspect the stale test pyc or search shell history/session artifacts for the
   deleted `test_plasma_gcode_preprocessor.py`; use it to seed the new test file rather than
   starting from scratch.
5. **Verify units semantics end-to-end on an inch configuration.**
   Build or copy an imperial sim (or mock `LINEAR_UNITS = inch`) and run a shape through the
   filter. Check `G20/G21`, `G64`, lead-in, magic material `mt`/`kw`/`fr`, DB thickness lookup,
   and `MACHINE_TO_ACTIVE_UNITS` handling in the generated `G10 L2`.
6. **Check magic-tool 99999 DB flow with the real SQLite DB.**
   Inspect the `plasma_table.db` row for tool 99999, run a shape that triggers
   `set_ui_hal_cutchart_pin()`, and confirm `updateCut`/`cutchart-reload` update UI filters and
   material id; verify no field clobbering between shapes.
7. **Validate filter invocation semantics.**
   Confirm how LinuxCNC calls the filter (stdin/argv, stdout/stderr, exit codes), what happens
   on filter exceptions (does LinuxCNC silently fall back to raw file?), whether reload
   re-filters, and whether a preprocessed file can be re-fed (header detection). Look at
   LinuxCNC 2.9.8 vs 2.10 differences if available.
8. **Choose a G-code geometry oracle.**
   Evaluate using LinuxCNC's interpreter/canon (e.g., qtpyvcp backplot canon loader or a small
   rs274 parse) versus a lightweight test parser to validate arcs/contours. Decide whether the
   oracle can run headless in unit tests.
9. **Investigate save-path repair.**
   Check the `.ui` custom widget promotion and QtPyVCP `GCodeEditor` bindings; determine
   whether save can be implemented in Python (editor text -> file) or requires exposing C++
   slots. Then restore the skipped e2e test.
10. **Measure real test coverage and flake rate.**
    Run coverage over `tests/plasma`, and run the e2e suite per file multiple times to quantify
    the `KI-02` failure rate and which tests are actually flaky.

---

## Open Decisions

- ~~Which QtPyVCP branch is the build target?~~ **Resolved 2026-12-29: `monokrom-testing`.**
- Should the preprocessor refactor be minimal (injectable seams) or a larger split into parser/
  hole-builder/CLI modules? Minimal first keeps the five recent fixes reviewable.
- Should MonoKrom carry a compatibility test copy of the preprocessor contract, or rely on a
  QtPyVCP test dependency? Cross-repo tests need one owner.
- Where should CI run LinuxCNC e2e: GitHub self-hosted runner, or remain local-only with a
  documented manual gate?
