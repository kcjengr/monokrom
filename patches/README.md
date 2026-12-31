# QtPyVCP prerequisite patches

The MonoKrom DXF emitter writes kerf-compensated geometry and declares it in the
magic material comment with `kcomp=1`. The preprocessor needs a small prerequisite
change to consume that marker and keep smart-hole geometry correct for compensated
input.

Apply `qtpyvcp-smart-hole-compensated.patch` on the QtPyVCP `monokrom-testing`
branch (or a branch based on it):

```bash
cd /path/to/qtpyvcp
git switch -c dxf-smart-hole monokrom-testing
git apply /path/to/monokrom/patches/qtpyvcp-smart-hole-compensated.patch
python3 -m pytest -q tests/tools/test_plasma_gcode_preprocessor.py
```

What the patch changes:

- `kcomp=1`/`kcomp=0` in the magic material comment sets the per-program
  compensated flag, taking precedence over the global `KERF ADJUSTED` checkbox.
- In `flag_holes`, compensated input is normalised back to nominal diameter using
  the process/geometry kerf before threshold checks and HiDef lookups.
- `plasma_hole` always subtracts the target kerf (process, hole kerf, or HiDef
  kerf) once from nominal geometry, and no longer overwrites the kerf-adjusted
  flag with the HiDef kerf value.
- Adds unit tests for the compensated smart-hole path, nominal-diameter
  thresholds, hole kerf, and HiDef kerf.
