# DXF Import & Toolpath Generation — Design and Plan

**Date:** 2027-01-01
**Status:** V1 implemented on `dxf-import`; QtPyVCP prerequisite is in
`patches/qtpyvcp-smart-hole-compensated.patch`.
**Scope:** MonoKrom Plasma VCP (`pyside6` branch), plus prerequisite changes in the
QtPyVCP `monokrom-testing` branch preprocessor.
**Related:** `docs/_dev/gcode-verification-plan.md`, `AGENTS.md`,
`docs/reference/quickshape-reference.md`.

---

## 1. Summary

Add DXF import to MonoKrom Plasma so a user can load a drawing, tag which layers are
cut, let MonoKrom derive closed/open contours and inside/outside cuts, apply kerf
compensation and lead-ins/lead-outs, review and manually tweak the resulting toolpath
in a 2D editor, and emit G-code through the existing load/preprocess/backplot path.

The feature is built as a pure-Python geometry and CAM pipeline with a thin Qt UI on
top. Nothing in the pipeline depends on Qt, so it can be tested headlessly like the
existing service modules.

```text
DXF file
  -> entities (ezdxf)
  -> normalised contours (lines, arcs, circles, flattened splines/ellipses)
  -> layer mapping (cut / ignore)
  -> closed/open classification + containment tree
  -> kerf offset (closed contours only)
  -> cut order
  -> lead-in/lead-out placement + collision check
  -> editable toolpath model
  -> G-code emitter -> temp .ngc or exported file
  -> loadProgram() -> plasma_gcode_preprocessor -> backplot / editor
```

## 2. Settled Decisions

| Topic | Decision |
| --- | --- |
| V1 scope | Many nested parts on a sheet; layers are `cut` or `ignore` only |
| V2 scope | Marking / engraving operations, per-layer processes and kerfs |
| V1 process | One active process for the whole program; one kerf for all offsets; one `magic_material` block |
| DXF parsing | `ezdxf` (`python3-ezdxf` in Debian Trixie, 1.4.1 installed) |
| Geometry math | In-house analytic geometry for lines, arcs, circles, bulged polylines; splines and ellipses flattened to polylines |
| Output lifecycle | QuickShape-style temp `.ngc` loaded via `loadProgram()`, plus an explicit Save/Export to a chosen file |
| UI | Integrated workspace in a tab at the same level as the QuickShape tab; QPainter-based 2D editor (QGraphicsView preferred) |
| Persistence | Global layer-mapping presets plus a per-file sidecar next to the DXF |
| Smart holes | DXF emits kerf-compensated geometry, and still passes through smart-hole processing when active. Requires the QtPyVCP prerequisite work in section 11 |

## 3. Goals and Non-Goals

### V1 goals

- Load common 2D DXF files (metric and inch) including blocks, bulged polylines,
  arcs, circles, lines, and flattened splines/ellipses.
- Let the user tag layers as cut or ignore, with auto-suggested mapping remembered
  globally and per file.
- Classify closed contours and nesting depth automatically, offset closed contours
  by half the active process kerf on the scrap side, and leave open chains as
  centreline cuts.
- Generate lead-ins and lead-outs with automatic collision avoidance, plus manual
  per-contour adjustment in a 2D workspace.
- Emit valid G-code that works with the existing preamble/postamble, magic material
  comment, preprocessor, and backplot; allow Save/Export.

### Non-goals (V1)

- Marking, engraving, scribing, or spotting layers (V2).
- Per-layer processes, per-layer kerf, or multiple `magic_material` blocks (V2).
- Bevel cutting, 3D contours, or non-planar entities.
- General boolean operations between overlapping contours.
- Tabs/bridges, true-shape nesting, or remnant management.
- G41/G42 cutter compensation (MonoKrom convention is baked compensation with `G40`).
- Travel/time optimisation beyond a deterministic cut order.

## 4. Architecture and Module Layout

### 4.1 Pure geometry / CAM package

Suggested location: `src/monokrom/plasma/dxf/` (package name can be adjusted; keep it
Qt-free).

| Module | Responsibility |
| --- | --- |
| `model.py` | Geometry primitives, `Contour`, `Part`, `Lead`, `Toolpath`; stable contour IDs; operation tags |
| `importer.py` | `ezdxf` loading, units resolution, block explosion, entity conversion/flattening, warnings |
| `chain.py` | Endpoint chaining into closed/open contours, tolerance handling, gap detection |
| `topology.py` | Containment tree, inside/outside classification, part grouping, offset side |
| `offset.py` | Analytic kerf offset of line/arc contours, corner joins, self-intersection trimming |
| `order.py` | Deterministic cut ordering |
| `leads.py` | Lead-in/lead-out geometry generation, candidate placement, collision checks |
| `gcode.py` | G-code emission using existing MonoKrom conventions |
| `project.py` | Sidecar read/write, contour override keys, layer-preset data |

### 4.2 Qt integration

| Module | Responsibility |
| --- | --- |
| `dxf_service.py` | Main-window glue: current process/kerf lookup, generating temp `.ngc`, calling `loadProgram`, export/save |
| `widgets/dxf_workspace.py` | The workspace tab: layer list, settings, warnings, actions, editor container |
| `widgets/toolpath_view.py` | QGraphicsView-based 2D editor and renderer for the toolpath model |
| `widgets/...` | Per-contour edit panel, layer table, warning list (as needed) |

The workspace should follow the existing service pattern: the main window owns the
service, the service holds no UI state that cannot be separated from widgets, and the
geometry core can be exercised without a running LinuxCNC/HAL.

### 4.3 Runtime integration

Generation reuses the QuickShape flow (`clicked_qs_refresh` in `mainwindow.py`):
write a temporary `.ngc`, call `set_openfile`, `loadProgram(temp, add_to_recents=False)`,
then refresh the plot view. The LinuxCNC `[FILTER] plasma_gcode_preprocessor` runs on
every load, so smart holes, transforms, tiling, and the backplot all apply exactly as
they do for quickshapes.

## 5. Geometry Model

All geometry is stored in the machine's active units (converted once at import) with
a metadata flag recording the DXF source units.

### 5.1 Primitives and contours

- `Line(start, end)`
- `Arc(center, radius, start_angle, end_angle, ccw)` — analytic, direction preserved
- `Circle(center, radius)` — analytic; represented as a closed contour when chained
- `Polyline` — used only for flattened splines/ellipses; segments remain lines
- `Contour`:
  - ordered list of primitives
  - `closed` flag
  - `layer`, source entity handles
  - `operation`: `cut` (V1) or `ignore`; model also knows `mark` for V2
  - `depth` in containment tree
  - `offset_side` (inside/outside/centreline)
  - stable `id`
  - optional manual overrides (classification, direction, lead, ignore)

Bulged `LWPOLYLINE` segments are converted to analytic arcs at import so the model
never carries bulges. Arcs stay analytic through offsetting and emission; only
splines/ellipses become polylines using a configurable chord tolerance (default to
be chosen, e.g. 0.05 mm / 0.002 in).

### 5.2 Stable IDs

Contour IDs must survive reloads so sidecar overrides reattach:

`id = hash(layer + sorted(entity handles) + chain ordinal / normalised geometry)`.

Prefer DXF handles (available via `ezdxf`) plus layer and chain index; fall back to a
rounded-geometry hash for entities without handles or after flattening. If a sidecar
entry no longer matches a contour, drop it and report an orphaned override warning.

## 6. DXF Import and Normalisation

### 6.1 Entity support

| Entity | Handling |
| --- | --- |
| `LINE`, `ARC`, `CIRCLE` | Native conversion |
| `LWPOLYLINE` (including bulges) | Convert to lines/arcs |
| `POLYLINE` (2D) | Convert; reject/handle 3D polyline with a warning |
| `INSERT` (blocks) | Recursively explode; handle nesting; warn on non-uniform scaling |
| `SPLINE`, `ELLIPSE` | Flatten to polyline at chord tolerance |
| `TEXT`, `MTEXT`, `DIMENSION`, `HATCH`, `POINT`, `SOLID` | Ignore and record a warning |
| Non-default extrusion / Z / OCS | Reject with a warning unless planar at Z=0 (decision in section 15) |

Model space is imported; paper space is ignored. Duplicate or overlapping entities,
zero-length segments, and self-intersections produce warnings and, where safe,
automatic cleanup (zero-length removed, exact duplicates deduplicated).

### 6.2 Units and coordinates

- Read `$INSUNITS`; fall back to `$MEASUREMENT`; if absent or ambiguous, prompt the
  user to choose mm or inch. Never silently assume millimetres.
- Convert all model coordinates and settings into the active machine units at import.
- Preserve DXF coordinates relative to the drawing origin by default (see open
  question on placement/part zero). Do not silently recentre.
- Coordinate orientation is DXF Y-up, matching LinuxCNC Y-up; no Y flip.

### 6.3 Layers

- Collect all layers from the DXF and present them in the workspace with entity
  counts and suggested action.
- Auto-suggest `cut` for names indicating cut/outline/part/profile, `ignore` for
  obvious annotation/construction layers (`dim`, `text`, `construction`, `hidden`,
  and V2 `mark`/`engrave` names flagged as unsupported in V1). Suggestions are
  always confirmed by the user; never silently discard geometry.
- Global layer-name presets are remembered across files. Per-file sidecar overrides
  the global preset.
- V1 exposes only `cut` / `ignore`; the model carries `mark` so V2 can add it without
  a data migration.

### 6.4 Chaining

- Chain cut-layer primitives endpoint-to-endpoint within a chaining tolerance
  (default configurable, e.g. 0.01 mm).
- Closed when the start and end are within tolerance; open otherwise.
- Gaps larger than tolerance are reported; V1 default treats the chain as open
  unless the user manually closes it or the gap is within tolerance (auto-snap).
- Junction ambiguity (multiple candidates at an endpoint) is reported as a warning
  and split into separate chains rather than guessing.

## 7. Classification, Containment, and Parts

- Construct a faceted polygon from each closed contour (arcs discretised only for
  containment tests, not for output) and build a containment tree with a spatial
  index and point-in-polygon tests.
- Depth parity defines the cut:
  - depth 0, 2, 4... (outer boundaries/islands): material is inside; offset outward
    into scrap; cut direction clockwise (`G2`) for circular outputs.
  - depth 1, 3, 5... (holes): material is outside; offset inward into the hole;
    cut direction counter-clockwise (`G3`) for circular outputs.
- Open chains get centreline operation (no offset) and keep author orientation.
- Parts are outermost closed contours plus their descendants. Open chains have no
  containment depth and are scheduled with their layer.
- Users can override classification per contour: ignore contour, flip
  inside/outside, or force open/closed. Overrides are stored in the sidecar.

Self-intersecting or overlapping contours are reported; V1 does not perform boolean
unions.

## 8. Kerf Compensation

- Offset closed contours by `kerf / 2` to the scrap side: outward for outer profiles,
  inward for holes and islands by parity.
- Kerf comes from the single active process (`param_kerfwidth`/active process `kw`),
  converted to active units. Open contours are not offset.
- Use the existing convention: baked compensation in the G-code coordinates, `G40`
  in the preamble, and the same kerf in the `magic_material` comment.
- Analytic offset:
  - Lines shift perpendicular by `d`.
  - Circles become concentric circles with radius +/- `d`; arcs become concentric
    arcs. An arc/circle whose radius would collapse (`r <= d`) is skipped with a
    warning.
  - Convex/outside corners (offset lines diverging) get a round arc join of radius
    `d`. Concave/inside corners (offset lines converging) are trimmed to the
    intersection. This matches the true torch-centre clearance around a part corner.
  - Line-arc and arc-arc joins are recomputed analytically; tangent joins stay
    tangent.
  - Inward offsets that self-intersect are trimmed to the surviving loop; if the
    contour collapses, warn and mark it skipped rather than emit a negative feature.
- Splines/ellipses have already been flattened, so offsetting never needs analytic
  curve offsets.
- Circular holes remain full circles and are emitted as a single `G3` (see section 11).

## 9. Cut Order

Layer order is the primary key: layers are cut top-to-bottom in the Layers table.
Within each layer, V1 uses this deterministic order (no travel optimisation):

1. Closed internal contours (containment depth > 0), deepest-first, so inner
   islands are cut before their enclosing holes and before the outer profile.
   Ties preserve DXF import order.
2. Unclosed geometry, in DXF import order.
3. Closed external profiles (containment depth 0), in DXF import order.

Ignored layers and non-cut contours are excluded before ordering. Layer order can be
changed with the Layers-tab Move Up/Move Down controls and is stored per file in the
sidecar; it participates in undo/redo.

If a closed contour on an earlier layer encloses a contour that will be cut later
(for example an outer profile on `OUTER` above holes on `HOLES`), the workspace emits
a prominent `layer_order_containment` warning banner and warnings-tab entry, and
requires confirmation before Generate/Export. Within a layer, deepest-first avoids
this hazard automatically.

This order defines "already cut" for lead collision checking (section 10). A future
pass can add nearest-neighbour travel without changing the model.

## 10. Lead-ins and Lead-outs

### 10.1 Settings and types

Workspace defaults (persisted as global defaults):

- Separate toggles for lead-ins and lead-outs (proposed default: lead-ins on,
  lead-outs off).
- Proposed V1 lead-in types:
  - `none`
  - `line-tangent` (straight, continues the cut direction)
  - `line-perpendicular` / angled
  - `arc-tangent-cw`, `arc-tangent-ccw`
- Proposed V1 lead-out types:
  - `none`
  - `line-tangent-away` / `arc-tangent-away` into scrap
  - `overburn` along the contour (length-based, closed contours)
- Parameters: lead-in length or radius, angle where applicable, lead-out length or
  radius, overburn length. Default lead-in follows existing `DEFAULT_LEADIN_MM` (4.0
  mm, converted for inch machines) unless the user changes it.
- Defaults are per program/workspace; per-contour overrides live in the sidecar.

### 10.2 Scrap side and validity

A lead must not cut the finished part:

- For an outer contour, the scrap side is outside the part; the lead must stay in
  that outside region (between the contour and any enclosing scrap/void boundary).
- For a hole, the scrap side is inside the hole, except where an island lies inside
  it; the valid region is the hole minus the island and its descendants.
- The pierce point (start of lead) must lie on the scrap side; the lead path must
  approach the offset contour at the chosen start point and direction.

### 10.3 Placement algorithm

1. Generate candidate start points along the offset contour on the scrap side:
   - prefer long straight segments, away from corners, with a midpoint bias;
   - circles get a default tangent start (top or preferred angle) and arc candidates;
   - avoid segments near existing pierce points/travel? (score only in V1).
2. Build the lead geometry for each candidate in the actual cut direction, including
   arc lead constraints (arc must remain on the scrap side and not exceed the local
   scrap space).
3. Reject any candidate whose lead path intersects:
   - any other contour's offset/nominal cut path,
   - any other lead path,
   - a previously cut path (including its kerf envelope, approximated by offset path
     plus kerf margin),
   - the finished part material (interior of any part).
   Use a spatial index plus line/arc intersection tests with a numeric epsilon.
4. Score remaining candidates and pick the best; fall back to the least-intersecting
   candidate with a prominent warning if none is collision-free. Never silently emit
   a lead the checks rejected.
5. For open chains: lead-in extends from the start point into free space along or away
   from the path direction; lead-out extends past the end; no offset.

### 10.4 Smart-hole overlap

Circular holes that the preprocessor will recognise are emitted as compensated
full-circle `G3` cuts. The DXF stage still generates valid leads so the program is
usable standalone, but when smart holes is active the preprocessor replaces the whole
cut block (including the DXF lead) with its own smart-hole lead-in/overburn. The
workspace should inform the user that smart-hole processing may override those leads.
Non-circular holes and circles outside the smart-hole thresholds keep the DXF leads.

### 10.5 Manual editing

The 2D editor supports, per contour:

- select and drag the pierce/start point along the contour;
- reverse cut direction;
- toggle lead-in and/or lead-out;
- change lead type, length, radius, or angle;
- flip inside/outside, force open/closed, ignore contour;
- reset selected contour or all contours to automatic placement.

Every edit re-runs local validity checks and highlights intersections visually.
Manual start points and overrides are saved in the sidecar keyed by contour ID.
Undo/redo is maintained in memory for the workspace session.

### 10.6 Tabs

Tabs are manually placed uncut bridges on closed contours (external, holes, or
internal closed geometry):

- The toolbar **Place Tabs** toggle adds a tab at the nearest point on a closed
  contour when clicked; clicking an existing tab glyph removes it, and glyphs can
  be dragged along the contour to reposition them.
- Positions are arbitrary normalized fractions along the cut path (no even spacing
  assumption). One shared workspace **Tab width** setting applies to every tab and
  is saved in the sidecar and global presets.
- Tabs split the contour into cutting runs separated by uncut gaps; N tabs produce
  N runs. The primary run boundary is selected from the tab edges using the manual
  anchor or automatic start placement.
- Normal contour Lead In/Out applies at the primary start/end. A per-contour
  **Use leads at tab breaks** option applies the resolved Lead In/Out settings at
  the other tab-break edges; when off, those edges use plain pierce/stop cycles.
- Overlapping/out-of-range tabs, open contours, and invalid widths produce warnings
  and are ignored safely. Tab edits participate in undo/redo and sidecar persistence.

## 11. G-code Emission and Smart-Hole Contract

### 11.1 Emission contract

- One `preamble()` + `magic_material(...)` block using the active process values
  (kerf, pierce height/delay, cut height, feedrate, thickness, THC, amps/volts,
  pause-at-end, process name, material code), matching `shape_generator.py`.
- `G40`, absolute distance mode, `G64` tolerance and units matching the machine,
  reusing the `quickshapes.py` helpers where practical.
- One cut block per contour in cut order: rapid (`G0`) to pierce point, `M3 $0 S1`,
  lead-in, cut path, lead-out, `M5 $0`. Tabbed contours emit one torch cycle per
  cutting run with rapid moves across uncut tab gaps; Perforate emits its runs with
  torch off across perforation gaps.
- Arcs emitted as `G2`/`G3` with I/J centre offsets matching existing quickshape
  output; full circles as a single full-circle command.
- Closed contour direction policy by depth parity: outer profiles clockwise (`G2`),
  holes counter-clockwise (`G3`), so circular holes qualify as holes for the
  preprocessor.
- Numeric rounding at emission only, matching existing precision conventions.
- Output is written to a temp `.ngc` and loaded through `loadProgram()`;
  Export/Save writes the same emitter output to the user's chosen `.ngc` path
  (the preprocessor still runs on load).

### 11.2 Declaring compensated geometry

The preprocessor currently decides whether incoming geometry is compensated from a
global HAL/UI checkbox (`qtpyvcp.plasma-is-kerf-compensated.checked`). That is unsafe
for DXF programs: if the checkbox is off, smart holes subtract kerf a second time and
make holes undersized.

The emitter makes the program self-describing via an optional field in the
`magic_material` comment (`kcomp=1`), and the preprocessor reads that per program and
treats geometry as already compensated. The existing checkbox remains for external
G-code that has no marker. A `kcomp=0` marker is authoritative in the other
direction; absence falls back to the checkbox.

### 11.3 QtPyVCP prerequisite changes (`monokrom-testing`)

These do not affect current quickshapes (which emit uncompensated hole circles when
smart holes is enabled and rely on the checkbox being off). They are required for
compensated DXF output with smart holes active:

1. **Program-level compensated marker** as above; parse it and use it in place of
   (or as an override for) `kerf_adjusted`.
2. **Nominal diameter reconstruction.** `flag_holes()` computes
   `diameter = 2 * radius` from the incoming `G3`; with compensated input this is the
   tool-path diameter (nominal minus kerf). Use nominal diameter when the program is
   compensated before thickness-ratio, `max_hole_size`, small-hole, and HiDef lookup
   decisions.
3. **Consistent radii in `plasma_hole()`.** In compensated mode `r` is already the
   tool-path radius, but `inner_cut_radius = r - kc`, the `leadin_radius >= r - kc`
   test, and `leadin_outer_cut_radius = leadin_radius + kc` still assume nominal
   geometry. Use tool-path radii consistently so lead-in arcs, intersection points,
   and overburn end angles are correct.
4. **HiDef / hole-specific kerf re-offset.** With compensated input the cut radius
   is fixed by the DXF. To retain HiDef kerf and `plasma-hole-kerf` resizing, derive
   the nominal radius (compensated radius + process half-kerf) and apply the
   active/hole/HiDef kerf when generating the smart-hole toolpath.
5. **Tests.** Add preprocessor tests with the compensated path enabled: hole size,
   threshold/HiDef diameter lookup, hole kerf, and lead-in geometry. The existing
   fixture hardcodes `plasma-is-kerf-compensated.checked: False`, so this path has no
   coverage today.

## 12. Workspace UI

A new tab alongside the QuickShape tab contains:

- **Import / file controls:** open DXF, show source path and units, reload.
- **Layer panel:** every layer with colour swatch, entity count, and a
  `Cut`/`Ignore` toggle; Move Up/Move Down controls for top-to-bottom cut order;
  global preset and per-file override indication.
- **Process summary:** read-only display of the active process name, material/
  thickness, kerf width, and units used for V1 offsets; a note that changing process
  requires regeneration.
- **Lead defaults panel:** lead-in/out enable toggles, type selectors, length/radius/
  angle fields.
- **Warnings panel:** unsupported entities, gaps, self-intersections, collapsed
  offsets, invalid leads, orphaned sidecar overrides; clicking a warning highlights
  the geometry in the view.
- **2D toolpath view (QGraphicsView):** draw nominal contours vs offset paths, layer/
  operation colours, cut order numbers, direction arrows, pierce points, lead paths,
  tab glyphs/gaps, invalid lead highlighting, optional DXF ghost overlay; pan/zoom/fit.
- **Per-contour edit panel:** appears on selection with the controls in section 10.5
  plus a Tabs page for tab count, tab-break leads, remove/clear actions, and shared
  tab width shown from Lead Defaults.
- **Actions:** Generate G-code (temp load like quickshape refresh), Save/Export
  `.ngc`, Undo/Redo, Reset to auto.

Why QGraphicsView/QPainter rather than the existing Qt3D0/QtQuick3D backplot: the
backplot is a G-code renderer without a semantic contour model, editing hit-testing,
or undo stack. QGraphicsView gives selection, transforms, and efficient 2D painting
inside the existing QWidget/QtPyVCP stack. QML/QtQuick is a separate runtime with
model bridging and theming overhead and is not needed for this 2D editing task. The
Qt3D0 backplot remains the verification view of the loaded G-code.

## 13. Persistence and Project State

- **Sidecar:** `<dxf name>.mkrom.json` next to the DXF (contains a version, layer
  order and mapping overrides, per-contour classification/lead/direction/tab
  overrides, tab width, manual start anchors, and the kerf/settings snapshot used to
  generate). Living next to the
  DXF matches the user decision; if the directory is not writable, warn and refuse
  to save rather than silently putting it elsewhere.
- **Global presets:** remembered layer-name-to-operation mappings (and lead defaults)
  in VCP persistent settings/config; per-file sidecar takes precedence.
- **Regeneration:** changing layers, process, or auto settings rebuilds the toolpath
  and keeps matching manual overrides; stale entries are reported and dropped.
- **Generated G-code vs project state:** manual tweaks are made to the toolpath model
  and re-emitted; the workspace does not parse or patch G-code. Edits made to the
  loaded `.ngc` in the G-code editor are overwritten on the next Generate.

## 14. Error Handling, Performance, and Packaging

- Import/generation failures (unsupported entities, malformed DXF, unit ambiguity)
  produce explanatory warnings and partial results where safe; no silent drops.
- Large drawings: use spatial indices for containment, collision checks, and
  neighbour tests; avoid O(n^2) paths. Target typical sheet DXFs (thousands of
  entities) synchronously with progress indication; move to background execution if
  profiling shows UI stalls.
- Add `python3-ezdxf` as a Debian runtime dependency and to `pyproject.toml`.
  Keep the geometry core dependency-free; revisit `shapely` only for operations
  (general booleans/offsets) that justify the packaging cost.
- Follow the repo's fence-language rules in user-facing docs (`gcode`, `text`, etc.);
  design-internal snippets stay in `docs/_dev`.

## 15. Testing Strategy and Acceptance

### Unit tests (headless, no LinuxCNC)

- Import fixtures: small hand-built DXFs plus generated files covering layers, blocks,
  bulges, splines/ellipses, units, duplicates, gaps, and malformed entities.
- Chaining, closed/open detection, tolerance behaviour, containment depth parity,
  part grouping.
- Offset correctness: lines, arcs, circles, convex/concave joins, collapsing inward
  offsets, direction, open contours unchanged.
- Cut ordering for nested parts.
- Lead placement: candidates on scrap side, collision rejection against other
  contours/previous cuts/part interior, deterministic fallback, open-chain leads.
- G-code golden tests: preamble/magic material, direction, full-circle hole format,
  units, precision, export content.
- Sidecar round-trip, stable IDs, preset precedence.
- QtPyVCP preprocessor tests for compensated smart holes as listed in section 11.3.

### UI / integration

- Workspace model tests for layer toggles, overrides, undo/redo, and validation
  without requiring real rendering.
- Opt-in e2e in the sim: import DXF, tag layers, generate, confirm preprocessor
  output/backplot, save/export; verify smart holes behave with the compensated
  program.

### V1 acceptance

A DXF with multiple nested parts imports, layers can be tagged, closed contours are
offset on the correct side, open lines remain centreline, leads avoid other cuts,
the 2D editor allows manual adjustment, and Generate produces G-code that loads and
runs cleanly through the sim/preprocessor, including smart-hole processing when
enabled. Save/Export writes the same program to a chosen file.

## 16. Implementation Phases

### Phase 0 — QtPyVCP prerequisite (parallel, small)

- Program-level compensated marker.
- Fix nominal diameter, consistent compensated radii, HiDef/hole kerf re-offset.
- Add compensated smart-hole tests.

### Phase 1 — Geometry core and importer

- Model, ezdxf import, units, block/entity conversion, flattening, warnings,
  layer collection, chaining.
- Acceptance: fixtures parse to expected contours with tests.

### Phase 2 — Topology, offset, order, emitter

- Containment tree/parity, analytic offset, cut order, G-code emitter using active
  process; temp `.ngc` path through `loadProgram()`.
- Acceptance: golden G-code and offset/topology tests; sim backplot load.

### Phase 3 — Lead-in/lead-out

- Lead types, candidate scoring, scrap-region and collision checks, fallback,
  open-chain leads, smart-hole interaction note.
- Acceptance: property/fixture tests that no emitted lead intersects finished part or
  accepted cut paths (except documented fallback warnings).

### Phase 4 — Workspace UI

- Integrated tab, layer mapping, process summary, warnings, 2D QGraphicsView
  rendering, Generate/Save/Export, global presets.
- Acceptance: manual workflow usable end to end; model tests.

### Phase 5 — Manual editing and persistence

- Selection, drag start point, direction/lead/classification overrides, undo/redo,
  sidecar save/load, orphan handling, stale override handling.
- Acceptance: sidecar round-trip and reload reattachment tests; e2e coverage.

### V2 hooks (not implemented in V1)

- `mark` operation and marking parameters.
- Per-layer process/kerf and multiple `magic_material` blocks.
- Travel optimisation, tabs/bridges, better feature merging.

## Implementation Status

- MonoKrom branch `dxf-import` implements WP0-WP5 and WP7-WP9: geometry core,
  importer/chaining, topology/offset/order, lead placement, G-code emitter and
  service, workspace tab/2D editor, sidecar/presets, unit and e2e coverage.
- WP6 (QtPyVCP prerequisite) is delivered as
  `patches/qtpyvcp-smart-hole-compensated.patch` with instructions in
  `patches/README.md`; apply it on the QtPyVCP `monokrom-testing` branch before
  validating smart holes with DXF-generated programs.

## 17. Open Questions and Risks

- **Placement/part zero:** V1 preserves DXF coordinates relative to the current
  WCS with no automatic recentre; an explicit placement option may follow.
- **Lead defaults:** V1 defaults to a 4 mm straight tangent lead-in and lead-out off.
- **Compensated marker:** `kcomp=1` in the magic material comment (see section 11).
- **Gap handling:** chaining tolerance defaults to 0.01 mm and auto-closes gaps within
  tolerance; larger gaps remain open with warnings.
- **Self-intersecting/overlapping contours:** V1 warns and does not boolean-merge.
- **Kerf consistency:** changing the active process kerf requires regeneration; the
  workspace updates when shown or when generating.
- **Fixtures:** small DXF files are generated by test helpers; add redistributable
  real-world fixtures as issues are found.
