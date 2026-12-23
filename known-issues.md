# Known Issues

Issues found while building the end-to-end UI test suite (`tests/e2e/`). Each entry
records where it was observed, what works around it, and who should fix it.

This is a short-lived working list, not a replacement for GitHub Issues on
`kcjengr/monokrom` or `kcjengr/qtpyvcp`. Topic-specific backlogs live in the untracked
working documents `doc-issues.md`, `migrate-tool-issues.md`, `probe-ux-issues.md` and
`ini-review.md`.

| ID    | Area     | Summary                                                        | Status       |
| ----- | -------- | -------------------------------------------------------------- | ------------ |
| KI-01 | QtPyVCP  | Tool table plugin crashes when `DB_PROGRAM` is set              | Open         |
| KI-02 | QtPyVCP  | HAL poller thread can deadlock with the VCP main thread          | Open         |
| KI-03 | MonoKrom | Machine power button cannot turn the machine off                 | Open         |
| KI-04 | QtPyVCP  | `GCodeEditor` is exposed to Python as plain `QPlainTextEdit`     | Open         |
| KI-05 | MonoKrom | Sim postgui files use relative `source` paths                    | Open         |
| KI-06 | MonoKrom | Sim INI had bad increments, tool DB path and Z home offset      | Fixed        |

---

## KI-01 - Tool table plugin crashes when `DB_PROGRAM` is set

- **Area:** QtPyVCP (`qtpyvcp/plugins/tool_table.py`)
- **Status:** Open
- **Observed:** VCP startup aborts with
  `AttributeError: 'DataChannel' object has no attribute 'index'`
  at `tool_table.py:348` when `[EMCIO] DB_PROGRAM` is configured.
- **Cause:** the status plugin stores every LinuxCNC status field as a
  `DataChannel` instance attribute, so `STATUS.tool_table` is a channel, not a list.
  The file-based branch of `loadToolTable()` keeps working because it never touches
  that object; the DB branch iterates it and then calls `.index()`.
- **Workaround:** use a file tool table (`[EMCIO] TOOL_TABLE`) instead of
  `DB_PROGRAM`. The E2E harness does this only in its throwaway config copy; the
  shipped sim keeps `DB_PROGRAM`.
- **Suggested fix:** read the channel value (`STATUS.tool_table.getValue()`) and
  use `enumerate()` for the `P` index.
- **Owner:** `kcjengr/qtpyvcp`

## KI-02 - HAL poller thread can deadlock with the VCP main thread

- **Area:** QtPyVCP (`qtpyvcp/utilities/obj_status.py`, `qtpyvcp/hal/hal_qlib.py`)
- **Status:** Open
- **Observed:** an E2E session intermittently hangs at ~100% CPU. A `SIGABRT`
  stack trace shows the main thread spinning in `hal.set_p` (from
  `MainWindow.force_cutchart_reload`, triggered by a `QPin` timer) while
  `HALPoller.hal_poll_thread` is running `halcmd -s show pin` in a subprocess.
- **Cause:** concurrent HAL access from the poller thread and the main thread.
  Reproduced only in long-lived sessions, never when a single test file runs.
- **Workaround:** `scripts/run-e2e.sh` runs one bounded pytest process per test
  file and retries a timed-out file once.
- **Suggested fix:** throttle the poll loop (it currently re-runs `halcmd`
  back-to-back) and/or serialize HAL writes against the poller.
- **Owner:** `kcjengr/qtpyvcp`

## KI-03 - Machine power button cannot turn the machine off

- **Area:** MonoKrom UI / QtPyVCP action (`machine.power.toggle`)
- **Status:** Open
- **Observed:** `btn_machine_power_toggle` is only enabled when
  `task_state == STATE_ESTOP_RESET` (`machine_actions._power_ok`). Once the
  machine is ON the button is disabled, so the toggle can only power on.
- **Workaround:** power off through LinuxCNC directly. The E2E test covers the
  power-on path from `ESTOP_RESET`.
- **Suggested fix:** keep the button enabled while the machine is on, or provide
  a separate power-off control.
- **Owner:** MonoKrom UI (decision), QtPyVCP action (implementation)

## KI-04 - `GCodeEditor` is exposed to Python as plain `QPlainTextEdit`

- **Area:** QtPyVCP native widget (`qtpyvcp/native/widgets_cpp/gcode_editor`)
- **Status:** Open
- **Observed:** the QUiLoader widget loads, but `type(vcp.gcode_editor)` is
  `PySide6.QtWidgets.QPlainTextEdit`, so C++ slots such as `saveFile()` are not
  callable from Python. `FileOpsService.save_file()` calls `saveFile()`, so the
  save path cannot be exercised by the E2E suite.
- **Workaround:** the save test is skipped; load and reload are covered.
- **Suggested fix:** expose the C++ class through PySide6 bindings, or implement
  the save path in Python against the editor's text.
- **Owner:** `kcjengr/qtpyvcp`

## KI-05 - Sim postgui files use relative `source` paths

- **Area:** MonoKrom sim config (`linuxcnc/configs/sim.monokrom/plasmac/`)
- **Status:** Open
- **Observed:** `postgui_call_list_plasmac_sim.hal` contains
  `source postgui_plasmac_sim.hal` and `source postgui_sim_plasmac_sim.hal`. HAL
  resolves these against the process CWD, so launching from anywhere other than
  the config directory silently loads nothing - and QtPyVCP then raises
  `Failed to load POSTGUI_HALFILE`.
- **Workaround:** the E2E harness launches the VCP with the config directory as
  CWD.
- **Suggested fix:** make the includes absolute, or document the CWD requirement.
- **Owner:** MonoKrom

## KI-06 - Sim INI had bad increments, tool DB path and Z home offset

- **Area:** MonoKrom sim config
- **Status:** Fixed in `c8e5ad7`
- **Items:**
  - `[DISPLAY] INCREMENTS` started with a literal `JOG` token, producing a
    zero-distance increment button.
  - `[EMCIO] DB_PROGRAM` pointed at `/home/g0704/dev/venv/...` in
    `plasmac_sim.ini` and `/home/james/dev/venv/...` in `xyz.ini`. Both now use
    `/usr/bin/env plasma_tooldbpipe`.
  - `[JOINT_2] HOME_OFFSET` was `1.0` while `MAX_LIMIT` is `0.001`; now `0.0`.
