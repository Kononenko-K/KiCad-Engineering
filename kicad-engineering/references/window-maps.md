# Reusable routing-window maps

Use these read-only diagnostics when narrow passages or through-via placement
are difficult to assess visually. Select the topology yourself after reviewing
the maps. The tools have no endpoints, route search, path ranking or PCB writer.

For a yes/no screen in a routing client, intersect each **legal landing region**
with the connected polygons of the clearance-offset free space. Skip planar
route search if the endpoints share no polygon. For competing pins, subtract
the first route's clearance envelope before querying the second. Link layers
only at legal through-via sites with an available return. Reserve sampled
Voronoi construction for locating bottlenecks or ranking corridor widths. A
negative applies to that window, obstacle set and layer choice; a positive is
not a refilled-board connectivity or power-width check.

## Two runtimes

- `scripts/window_geometry.py`: KiCad Python with `pcbnew` and `wx`. Exports
  native copper polygons, pad/via holes including rotated slots, copper
  graphics/visible fields, board and footprint keepouts, filled zones and the
  board outline. It reads the board on disk and never refills or saves it.
- `scripts/window_map.py`: ordinary Python with NumPy, SciPy, Shapely 2 and
  Matplotlib. Consumes the exported JSON and explicit profiles. It expands
  obstacles, intersects reference masks and builds a boundary-sampled Voronoi
  skeleton of the remaining space.

Keep both scripts with the skill. They have no project-specific coordinates,
paths, component references, net names or stackup assumptions. `GND` and the
dimensions in the example configuration are illustrative inputs, not defaults
in the geometry engine.

## Setup and invocation

Set `KICAD_PYTHON`, `SKILL_DIR`, `BOARD` and an external `WORK` directory as in
[tooling.md](tooling.md). Use a compatible KiCad runtime; the native exporter
has been exercised with KiCad 10.0.4. Establish that the snapshot's zone fills
are current before exporting. The exporter checks the board/project/rule
hashes again before writing its output.

```sh
python3 -m venv "$WORK/windows-venv"
"$WORK/windows-venv/bin/python" -m pip install \
  -r "$SKILL_DIR/scripts/requirements-windows.txt"

cp "$SKILL_DIR/templates/window-profiles.json" "$WORK/window-profiles.json"
```

Edit the profile copy for the actual board. Supply effective clearances,
qualified via dimensions, routing/reference layers, reference net names and
any tuning reservations. The scripts do **not** resolve KiCad custom rules.
`rules_note` is required to record the basis of the chosen bounds. All numeric
distances and coordinates are in millimetres.

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/window_geometry.py" \
  --board "$BOARD" --box 50 40 65 55 --context 2 \
  --polygon-error 0.001 --output "$WORK/window-geometry.json"

"$WORK/windows-venv/bin/python" "$SKILL_DIR/scripts/window_map.py" \
  --geometry "$WORK/window-geometry.json" \
  --config "$WORK/window-profiles.json" --output "$WORK/window-maps"
```

The box is `xmin ymin xmax ymax`; replace the example coordinates. Output paths
must be outside the source board's directory. Existing output files/directories
are refused. `--no-images` emits JSON/GeoJSON without PNG/SVG. A missing/invalid
board outline is rejected unless `--allow-missing-outline` explicitly requests
a crop-only diagnostic, which is marked as not validating board edges.

## Profile contract

See [window-profiles.json](../templates/window-profiles.json) for a runnable
configuration structure. Only include enabled canonical copper layer names.

| Kind | Geometry fields | Obstacle layers |
|---|---|---|
| `trace` | `width_mm`, `layer` | Selected layer |
| `pair` | `width_mm`, `gap_mm`, `layer` | Selected layer; envelope `2W+G` |
| `group` | `widths_mm`, `gaps_mm`, `layer` | Selected layer; N widths and N−1 gaps |
| `via` | `diameter_mm`, `drill_mm` | All enabled copper layers, through-via only |

Each profile needs a unique filename-safe `name`. A via can additionally supply
`diameter_by_layer_mm`, an exact-layer dictionary of annulus diameters overriding
the default diameter. The drill must be smaller than every annulus.

Common numerical settings can be overridden in an individual profile:

- `clearance_mm`: reviewed conservative foreign-copper clearance.
- `edge_clearance_mm`: copper-to-physical-board-edge clearance.
- `hole_to_copper_mm`: both existing drill to new copper and new via drill to
  existing copper. Existing pad drills obstruct every copper layer even if the
  pad's copper layer set is restricted.
- `hole_to_hole_mm`: required for a via profile.
- `hole_to_edge_mm`: optional additional via drill-to-edge restriction; omitted
  means only the copper-envelope edge restriction is applied.

`clearance_by_net_mm` within a profile adds stricter clearances for exact obstacle
net names. The maximum of that value and the baseline clearance is used. It
does not grant same-net exceptions: all retained fixed copper is conservatively
treated as foreign. Endpoint escapes and legitimate landings need separate
native checks. For complex effective rules, use a conservative bound or split
the analysis into explicit profiles; do not substitute a weaker global minimum.

`references` is a list of `{ "layer": "In1.Cu", "net": "GND" }` objects with
distinct layers. The usable centres must support the complete envelope over
all those filled-copper masks. Empty references are reported as **not assessed**.
Via reference contacts are never established by this operation.

Optional configuration fields:

- `board_sha256`: reject profiles prepared for a different exported board.
- `guard_mm`: geometric guard, at least the native polygon error (default
  0.002 mm). The native board-outline approximation bound is added separately
  to the physical edge restriction.
- `sampling_pitch_mm`: boundary sampling pitch (default 0.025 mm).
- `max_sites`: explicit memory/work bound (default 100000). Exceeding it stops
  the run rather than silently changing the pitch.
- `label_refs`: component references to annotate; empty means all applicable
  pads in the displayed crop.
- `reservations`: objects with `layer` (canonical name or `all`), polygon
  `points_mm` and optional `margin_mm`. Their expanded areas are excluded,
  preserving explicitly reserved tuning corridors.

The export context must exceed the profile's maximum obstacle expansion; the
map builder checks this. The visible crop edge is an artificial envelope bound,
not a physical board edge. Valid board outlines and internal cutouts are
handled independently. Effective keepouts are expanded by the envelope radius;
they are not simply drawn over a permissive map.

## Outputs and interpretation

Each profile produces:

- PNG/SVG: fixed copper, geometric free space, missing references, reservations,
  filled-copper review overlays and the approximate skeleton.
- JSON: explicit profile, areas/component count, sampled sites, ridge segments
  and conservative centre-space reserve diameter along each **whole segment**.
- GeoJSON: separate usable-centre, clearance-only, missing-reference and
  reservation polygon masks. Consumers must select the appropriate role;
  overlapping roles are not extra independent routing area.

`summary.json` binds the maps to the PCB/project/rule hashes, exact export and
configuration hashes, full configuration and numerical buffer settings. Freeze
the Python package versions for reproducible external artifacts if needed.

The skeleton is a sampled-boundary approximation to a generalised medial axis,
not an exact segment Voronoi solver. Adjacent-site spokes are filtered, so narrow
features can disappear from the skeleton at coarse pitch even when present in
the separately stored polygon mask. Round buffer chord errors are conservatively
compensated. Invalid polygons are rejected rather than silently repaired.

Filled power copper is a review overlay, not permission to cut it. A future
route/via still needs native DRC, fresh refill, electrical reference contacts,
island preservation and any required DC/SI checks. These maps also do not solve
pair polarity, coordinated bends, endpoint access, impedance or timing.

## Verification

```sh
"$WORK/windows-venv/bin/python" "$SKILL_DIR/scripts/test_window_map.py"

"$KICAD_PYTHON" "$SKILL_DIR/scripts/test_native_windows.py" \
  --work "$WORK/native-window-fixture"
```

The numerical tests cover analytical slot capacity, pair/group envelopes,
sampling sensitivity, whole-ridge containment, hidden-layer obstacles,
layer-dependent annuli, both drill-clearance directions, reference gaps,
reservations, cutouts/keepouts and rejection of stale or invalid settings.
The native integration test creates a synthetic board in a new external
directory and checks rotated NPTH slots, plated/via holes, restricted pad
layer sets, copper fields, inner tracks, footprint keepouts and the outline.
It verifies that export leaves the synthetic source unchanged.

For a new board/runtime, also compare representative open/blocked map locations
against native shapes and visually review the resulting layer maps. Tests of
the geometry tool do not validate an actual routed channel.
