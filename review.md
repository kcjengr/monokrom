# Plasma UI Code Review — September 2025

## Status as of September 2026

**3 issues fixed, 18 still open, 2 items partially resolved.**

### Changes since initial review

| Change | Detail |
|--------|--------|
| `sheet_alignment.py` | MDI error checking added to `align()` — uses `hal.check_error()` after each command |
| `plasma_hal_double_spinbox.py` | `resetToOriginal()` fixed to call `.getValue()` |
| `file_ops.py` | `_parsed` suffix logic removed entirely; file shrunk from ~100+ to 66 lines |
| `hal_bridge.py` | Added `check_error()` method; type annotations on 3 methods |
| Widget files | Moved from `plasma/` to `plasma/widgets/` subdirectory |
| `setup.py` | Grew from ~1088 to 1621 lines (new `IniTransformer`, `ConfigGenerator`, `Wizard` classes) |
| `mainwindow.py` | Grew from 798 to 801 lines |
| `__init__.py` | New commented-out `pydevd.settrace()` line at line 11 (not in original review) |

### Follow-up branch `fix/sheet-alignment-safety` (2026-12-07)

- `SheetAlignmentService` now rejects commands that QtPyVCP could not queue, checks each
  command once, and applies the same validation when capturing reference points.
- `HALBridge.wait_complete()` now waits on QtPyVCP's own command channel; `MainWindow`
  injects that channel into the bridge.
- `HALBridge` uses explicit `is not None` dependency checks so falsy test doubles are not
  silently ignored.
- The alignment dialog distinguishes missing reference points from a command failure.

## Overall Impression

**"A functional monolith with surprisingly clean service layers buried under an 801-line god object."**

The architecture isn't terrible — the service classes (`HALBridge`, `CutRecoveryService`, `SheetAlignmentService`, `ConsumableChangeService`) are well-structured, dependency-injected, and testable. That's the good news. The bad news is that `mainwindow.py` is doing the job of three classes, and `quickshapes.py` is a 1,191-line file full of geometry math.

---

## Bugs & Edge Cases

### 1. ~~`sheet_alignment.py` — MDI commands without error checking (SAFETY-CRITICAL)~~ ~~FIXED~~

**FIXED** — The `align()` method (now lines 148-187) now checks `hal.check_error()` after each MDI command and aborts on failure with error logging. This was the most significant safety fix since the review.

`set_point_1()` and `set_point_2()` (lines 124-146) still send `G10 L2 P0 R0` with no error check — a remaining gap, but lower risk than the main `align()` path.

### 2. `mainwindow.py` — INI parsing can crash without validation (lines 139-146)

```python
self.min_x = float(INI.find("AXIS_X", "MIN_LIMIT"))
self.min_y = float(INI.find("AXIS_Y", "MIN_LIMIT"))
self.max_x = float(INI.find("AXIS_X", "MAX_LIMIT"))
self.max_y = float(INI.find("AXIS_Y", "MAX_LIMIT"))
self.min_z = INFO.getAxisMinMax("Z")[0]
self.slat_top = float(INI.find("PLASMAC", "SLAT_TOP"))
z_max_vel = float(INI.find("AXIS_Z", "MAX_VELOCITY")) * 60 / 2
```

If any INI entry is missing, `INI.find()` returns `None`, and `float(None)` raises `TypeError`. No try/except, no fallback. **Impact: Application crash on misconfigured machines.**

### 3. `cut_recovery.py` — `o_scale` can be `None` on `_enter_recovery` (line 158)

```python
self.o_scale = float(self.hal.get_value('plasmac.offset-scale'))
```

If `plasmac.offset-scale` is missing, `self.o_scale` becomes `None`. Later, `move()` checks for this and returns `False`, but `_enter_recovery` doesn't validate the read succeeded. The user enters recovery mode with broken offsets.

### 4. `process_filter.py` — `get_current_cut()` returns a list, not a cut (lines 52-62)

```python
def get_current_cut(self):
    ...
    cutlist = parent._plasma_plugin.tool_id(tool_id)
    if len(cutlist) > 0:
        return cutlist  # returns a LIST
    return None
```

But `update_cut()` uses it as a single object:

```python
q = self.get_current_cut()
...
parent._plasma_plugin.updateCut(q, **arglst)  # q is a list, not a cut object
```

`get_filter_query()` does it right — returns a list, and callers index into it. `get_current_cut()` should return `cutlist[0]`.

### 5. ~~`plasma/widgets/plasma_hal_double_spinbox.py` — `resetToOriginal` is broken~~ ~~FIXED~~

**FIXED** — Line 67 now correctly calls `self._setting.getValue()` before passing to `setDisplayValue`. File moved to `plasma/widgets/` subdirectory.

### 6. `mainwindow.py` — `zero_wcs_xy()` turns off laser unexpectedly (lines 425-432)

```python
if self.btn_laser.isChecked():
    laser_x = self.laser_offset_x.value()
    laser_y = self.laser_offset_y.value()
else:
    laser_x = 0
    laser_y = 0
self.hal.send_mdi(f"G10L20P0X{laser_x}Y{laser_y};G0X0Y0")
self.btn_laser.setChecked(False)  # <-- user's laser toggle is turned off
```

If the user toggles laser on and clicks zero, the laser offsets are applied once and then the laser button is turned off. Confusing UX.

### 7. `mainwindow.py` — Lambda capture pattern duplicated (lines 293-307)

```python
# Cut recovery buttons
for btn_name in ("btn_feed_hold", "btn_cycle_start", "btn_stop_abort"):
    getattr(self, btn_name).clicked.connect(
        lambda x, b=btn_name: self.on_cut_recovery_button(b)
    )

# Consumable change buttons (nearly identical)
for btn_name, action in [
    ("btn_feed_hold", "feed_hold"),
    ("btn_cycle_start", "cycle_start"),
    ("btn_stop_abort", "stop_abort"),
]:
    getattr(self, btn_name).clicked.connect(
        lambda x, a=action: self.on_consumable_button(a)
    )
```

The capture `b=btn_name` and `a=action` is correct, but the pattern is duplicated across two nearly-identical loops. If one loop gets fixed and the other doesn't, asymmetrical bugs appear. Consider a single helper method.

### 8. `mainwindow.py` — `single_cut_limits()` modifies widget properties on the fly (lines 586-604)

```python
sender.setMaximum(max)
sender.setMinimum(min)
```

This modifies the widget's min/max during focus, which could cause unexpected behavior if the widget's internal state is being updated by other signals simultaneously.

---

## Performance

### 9. `mdi_text.py` — `gcode_words()` and `gcode_titles()` return new dicts on every call

These functions are called each time the MDI panel looks up parameters. They should be module-level constants.

---

## Security

### 10. `mainwindow.py` — MDI command injection via `frame_work()` (lines 703-715)

```python
move_cmd = (
    f"F{feed_rate};"
    f"G53 G0 Z{min_max_z[1]};"
    f"G0 X{x_laser_offset} Y{y_laser_offset};"
    ...
)
self.hal.send_mdi(move_cmd)
```

`feed_rate` comes from a UI slider (bounded), but `min_max_z[1]` comes from `INFO.getAxisMinMax("Z")` which reads the INI file. If INI values are corrupted, they're formatted directly into an MDI command. Not a high-risk concern in practice, but worth noting.

### 11. `mainwindow.py` — `seed_database()` file path validation (lines 606-618)

```python
src = os.path.expanduser(self.lne_seed_source.text())
if not os.path.isfile(src):
    ...
self._plasma_plugin.seed_data_base(src)
```

The file path comes from a UI text field. No validation that the file is in an expected directory or that it's a legitimate database seed file.

### 12. `setup.py` — User button names used in NGC file paths without sanitization (line 1044, file grew from ~1088 to 1621 lines)

```python
sub_name = name.replace('\\', '_').replace(' ', '_').lower()
```

Only backslashes and spaces are sanitized. Other special characters could cause issues with file systems or NGC parsers.

---

## Quality & Style

### 13. `mainwindow.py` — 801-line god object (grew 3 lines since review)

This class:

- Instantiates 7 services
- Reads INI config
- Sets up 50+ UI signal/slot connections
- Implements framing, sheet alignment, consumable change, cut recovery, MDI panel, VTK display management, database seeding
- Has 30+ methods

It's the architectural equivalent of a Tupperware container that holds everything in the kitchen. **Extract the UI setup logic** into a dedicated class, and **extract the business logic** (framing, alignment, etc.) into their own modules. The service classes are already clean — the main window should be a thin coordinator.

### 14. `mainwindow.py` — Repeated UI state update pattern (lines 726-797)

Three handler methods (`on_sheet_align_laser`, `on_sheet_align_pt1`, `on_sheet_align_doalign`) all contain the same pattern:

```python
if "btn_sheet_align_pt2" in changes:
    self.btn_sheet_align_pt2.setEnabled(
        changes["btn_sheet_align_pt2"].get("enabled", False)
    )
    if "checked" in changes["btn_sheet_align_pt2"]:
        self.btn_sheet_align_pt2.setChecked(
            changes["btn_sheet_align_pt2"]["checked"]
        )
```

This pattern repeats 6+ times across the three methods. Should be extracted to `_apply_changes(changes, widget_map)`.

### 15. `process_filter.py` — Duplicate param update logic (lines 91-101 vs 130-140)

`param_update_from_filters()` and `filter_sub_list_select()` contain identical loops for iterating `param_fld_map` and updating UI fields. Should be a shared helper.

### 16. No type annotations

Except for a few hints in `hal_bridge.py`, the codebase has virtually no type annotations. The code relies heavily on `getattr(self, widget_name)` and `getattr(data, k)` patterns (found at `mainwindow.py:218, 240, 470`, `process_filter.py:35, 93`). These are inherently untyped and prone to runtime errors if widget names change.

### 17. Dead debug code scattered across widgets

`pydevd.settrace()` commented-out debug code in:

- `src/monokrom/__init__.py:11`
- `plasma/widgets/plasma_hal_double_spinbox.py:9`
- `plasma/widgets/plasma_hal_spinbox.py:9`
- `plasma/widgets/cyclestart_action_button.py:9`
- `mainwindow.py:34`

Widget files moved from `plasma/` to `plasma/widgets/` subdirectory.

### 18. Magic numbers with no documentation

| Location             | Value        | Context                                          |
| -------------------- | ------------ | ------------------------------------------------ |
| `cut_recovery.py:96` | `0.4` / `10` | Max jog distance (inch/mm) — undocumented origin |
| `cut_recovery.py:66` | `0.01`       | Slider-to-speed conversion — undocumented        |
| `mainwindow.py:146`  | `60 / 2`     | Velocity conversion — undocumented               |
| `mainwindow.py:205`  | `10`         | Consumable offset margin in units — undocumented |
| `mainwindow.py:493`  | `3`          | Probe height buffer — undocumented               |
| `quickshapes.py:115` | `-135`       | Lead-in start angle — undocumented               |

### 19. `plasma/widgets/cyclestart_action_button.py` — `flashButton()` UX confusion

The pulse timer toggles style classes but `setIsPaused`/`setIsIdle` fight over button text. `flashButton` never sets text, only style class, while `setIsPaused` sets text to "CYCLE PAUSED". The pulse animation flashes the style but the text stays. Confusing UX. (File moved to `plasma/widgets/` subdirectory.)

### 20. ~~`file_ops.py` — `_parsed` suffix handling is fragile~~ ~~FIXED~~

**FIXED** — The `_parsed` suffix logic has been completely removed. The file shrunk from ~100+ lines to 66 lines. The `save_file()` method is now much simpler and no longer manipulates file suffixes.

### 21. `consumable_change.py` — `handle_button` returns a dict that's rarely used

The pattern of returning mutation instructions from the service and applying them in the view is repeated across 3 services. It's workable but consider whether services should directly manipulate UI state via callbacks or events instead.

---

## What's Actually Good

- **`HALBridge`** — Clean dependency injection with lazy loading. Importing this module doesn't crash if LinuxCNC isn't running. Respect. Now also has `check_error()` method and basic type annotations.
- **Service classes** — `CutRecoveryService`, `SheetAlignmentService`, `ConsumableChangeService` are all well-encapsulated, state-machine-driven, and have clear public APIs.
- **Signal/slot separation** — The main window delegates to services rather than implementing business logic inline. The delegation pattern is clean even if the main window is bloated.
- **`ShapeGeneratorService` routing** — The `generators = {0: self._circle, ...}` dict is a clean dispatch mechanism.
- **`quickshapes.py` is pure functions** — No shared state, no side effects, no Qt dependencies. Easy to reason about.
- **`sheet_alignment.py`** — Now properly checks MDI error codes and aborts on failure. The `reset()` and `get_current_points()` methods added since review.

---

## Verdict

### Status: 3 of 5 priority fixes complete

**Since initial review:**

| # | Priority Fix | Status |
|---|--------------|--------|
| 1 | MDI error handling in `sheet_alignment.py` | **DONE** |
| 2 | INI parsing validation in `mainwindow.py` | **OPEN** |
| 3 | `get_current_cut()` returning list vs object in `process_filter.py` | **OPEN** |
| 4 | `resetToOriginal()` in `plasma_hal_double_spinbox.py` | **DONE** |
| 5 | Reduce `MainWindow` complexity | **OPEN** |

**Remaining priority fixes:**

1. Add validation to `mainwindow.py` INI parsing — missing axis limits will crash the application
2. Fix `get_current_cut()` returning list vs single object in `process_filter.py`
3. Reduce `MainWindow` complexity — extract signal/connection logic into a coordinator class

The rest is cleanup. But in a CNC context, clean code isn't cosmetic — it's the difference between a clean cut and a $400 sheet of steel that's now decorative art.

---

## Issue 21: `filter_distance_system` shows "inch" instead of "mm" despite being set to "mm"

### Symptom

`_setup_ui_defaults()` (mainwindow.py:221) calls `filter_distance_system.setCurrentText("mm")` and debug logs confirm this. Yet the UI displays "inch".

### Root Cause

The initialization sequence in `MainWindow.__init__()` creates a race between setting the value and then immediately destroying it:

1. **`_setup_ui_defaults()`** (line 220-222) — Sets locked fields:
   
   ```python
   self.filter_machine.setCurrentText(self._machine)
   self.filter_distance_system.setCurrentText(self._linear_setting)  # "mm"
   self.filter_pressure_system.setCurrentText(self._pressure_setting)
   ```

2. **`_create_hal_pins()`** (line 367) — Calls `load_plasma_ui_filter_data()`

3. **`load_ui_filter_data()`** (process_filter.py:25-38) — Iterates ALL keys in `filter_fld_map`, calling `ui_fld.clear()` then re-adding items from the database:
   
   ```python
   ui_fld.clear()                          # <-- clears "mm" selection
   for data in getattr(parent, '_' + k):   # <-- repopulates from DB
       ui_fld.addItem(data.name, data.id)  # <-- widget resets to index 0
   ```

After `clear()`, the combo box resets to index 0. When items are re-added from the database, if `"inch"` happens to be the first record in the `linearsystems` table, the widget displays `"inch"` instead of the `"mm"` that was set.

### Dead Code: `locked_fld_map` is never consulted

`locked_fld_map` is defined at mainwindow.py:61-65 but **never referenced anywhere** in the codebase:

```python
locked_fld_map = {
    "machines": "filter_machine",
    "linearsystems": "filter_distance_system",
    "pressuresystems": "filter_pressure_system",
}
```

The three "locked" fields exist in both `locked_fld_map` and `filter_fld_map`, but nothing ever checks `locked_fld_map` to protect them from being reset.

### The Fix

Three changes:

| Change                                         | File                   | Location                          |
| ---------------------------------------------- | ---------------------- | --------------------------------- |
| Accept `locked_fld_map` in service constructor | `process_filter.py:17` | `__init__`                        |
| Restore locked fields after repopulation       | `process_filter.py:38` | End of `load_ui_filter_data` loop |
| Pass `locked_fld_map` when creating service    | `mainwindow.py:127`    | Service instantiation             |

**`process_filter.py:17`** — Accept the locked map:

```python
def __init__(self, parent, locked_fld_map=None):
    self.parent = parent
    self.filter_fld_map = type(parent).filter_fld_map
    self.param_fld_map = type(parent).param_fld_map
    self.locked_fld_map = locked_fld_map or {}
```

**`process_filter.py:38`** — Restore locked fields after repopulation:

```python
# After the for loop that adds items, restore locked filter fields
for db_key, ui_name in self.locked_fld_map.items():
    ui_fld = getattr(parent, ui_name)
    if db_key == "machines":
        ui_fld.setCurrentText(parent._machine)
    elif db_key == "linearsystems":
        ui_fld.setCurrentText(parent._linear_setting)
    elif db_key == "pressuresystems":
        ui_fld.setCurrentText(parent._pressure_setting)
```

**`mainwindow.py:127`** — Pass the map when creating the service:

```python
self.process_filter_service = ProcessFilterService(self, self.locked_fld_map)
```

### Note on `cutchart_pin_update()`

There's a separate path: `cutchart_pin_update()` (mainwindow.py:531-537) which sets ALL filter fields (including locked ones) based on a cut chart record loaded via HAL pin. This is likely intentional — when a cut chart is loaded, its machine/linear system/pressure values should match the chart. This path is **not** affected by the fix above.

---

## Test Suite Assessment

### Coverage by Module

| Module                 | Coverage | Quality | Key Gap                              |
| ---------------------- | -------- | ------- | ------------------------------------ |
| mdi_panel.py           | 90-95%   | High    | Minor                                |
| hal_bridge.py          | 95%      | High    | Lazy defaults not exercised          |
| consumable_change.py   | 75-80%   | Medium  | **Missing scale==0 error path**      |
| setup.py               | 85-90%   | High    | Wizard steps partially untested      |
| cut_recovery.py        | 90-95%   | High    | o_scale==0 move rejection not tested |
| file_ops.py            | 80-85%   | Medium  | save_file plugin path **now tested** |
| shape_generator.py     | 85-90%   | Medium  | No inch mode test                    |
| quickshapes_helpers.py | 85-90%   | High    | lines=None default missing           |
| sheet_alignment.py     | 85-90%   | High    | HAL call order **now verified**      |
| process_filter.py      | 75-80%   | Medium  | **QLabel branch untested**           |
| quickshapes_shapes.py  | 75-80%   | Medium  | Fragile line-count assertions        |

**Overall estimated coverage: ~85%**

### Test Infrastructure Issues

1. **Minimal conftest.py (14 lines)** — Only one fixture exists (`lines_list`). Every test file defines its own `MockHal`, `MockWidget`, `MockPos` etc. — ~200 lines of duplicated mock code across files.

2. **No `qt_api = pyside6` in pytest config** — Despite the project forcing PySide6 at runtime, tests don't enforce it. If PyQt5 is also installed, tests could silently use the wrong Qt backend.

3. **Fragile assertions** — Tests like `assert len(lines_list) == 10` or `assert gcode.count("G3") >= 5` will break when implementation changes. Content-based assertions (checking for specific G-code commands) would be more stable.

4. **No `@pytest.mark.parametrize` usage** — 14 nearly identical shape index tests in `test_shape_generator.py` could be 1 parameterized test. Similar duplication exists across other files.

### High-Priority Test Gaps

- `consumable_change.py`: Test `toggle_on` when `offset-scale` is zero/missing
- ~~`file_ops.py`: Test `save_file` with mocked `getPlugin('status')`~~ ~~**Now tested**~~ at lines 163-200
- `process_filter.py`: Test `QLabel` branch in `param_update_from_filters`
- `cut_recovery.py`: Test `move` when `o_scale == 0`
- `shape_generator.py`: Test `Info.getIsMachineMetric() == False` (inch mode)

### Changes Since Review

- `sheet_alignment.py`: HAL call order now verified via `hal.mdi_commands` list
- `file_ops.py`: `save_file` plugin path now exercised in tests (original `_parsed` code removed)
- `hal_bridge.py`: Added `check_error()` method, type annotations on 3 methods
- `consumable_change.py`: scale!=1 path tested at `test_consumable_change.py:69`, but scale==0 still untested
