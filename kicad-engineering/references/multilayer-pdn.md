# Multilayer DC copper diagnostics

Use this workflow to identify supply regions fed through a small number of
physical barrels, long interlayer detours, and resistive copper necks. Counted
DC connectivity alone does not establish current-sharing quality.

## Extraction and topology

Run `pdn_export.py` with KiCad Python on a hash-verified external snapshot.
Provide a JSON object mapping each rail to its physical source pad, e.g.
`{"VRAIL":"L1.2"}`. The exporter verifies each root's actual net. It reads
stored fills without refilling or saving the PCB. It exports unfractured
filled polygons, tracks, pads, net-aware copper shapes, flashed lands, all
physical drill voids, and copper depth/thickness from the native stack.

`pdn_geometry.py` requires the packages in `scripts/requirements-pdn.txt`.
It unions copper per layer and subtracts drills before constructing planar
components. Individual physical plated barrels join those components.
Minimum vertex cuts assign capacity one to each complete physical barrel;
planar components have effectively infinite capacity. Do not count each
barrel's layer segment as a separate via. Report the downstream pads and
region area, distinguishing an ordinary one-pad escape from a shared feed.
Capacitor and passive-pad inventories are not automatically DC loads.

Conductor identities wholly inside drill voids have no independent sheet
copper. Classify these explicitly instead of reporting a falsely unfed load.
Compare root-fed conductor membership with an independent native audit;
investigate any near-boundary or polygonization discrepancy rather than
adding a numerical bridge. Unfracture area changes are bounded and recorded
at the native-grid scale, not silently treated as physical copper edits.

## Resistive model

`pdn_solver.py` takes the export, net, scenario JSON and external output path.
Required scenario fields are `pitch_mm`, `barrel_plating_mm`, and `loads`
(`[{"pad":"U1.1","current_a":1.0}]`). Optional `source` selects a physical
pad/layer; otherwise the verified root and its mounting layer are used.
`grid_phase` shifts the mesh origin in pitch units. Resistivity defaults to
bulk copper at approximately 20 °C and must be reviewed for the application.

Every occupied layer is a square finite-volume resistor sheet. An entire
neighbouring-cell centre segment must be covered by copper. A finite barrel
resistance connects successive flashed annular contacts:

`R = rho * length / (pi * plating * (finished_inner_diameter + plating))`.

Annular lands are ideal equipotential contacts; their local spreading
resistance is omitted. Do not interpret density inside these contacts as
resolved copper current. Non-circular plated slots are rejected. Filled/capped
vias do not imply a solid copper-filled drill; resin fill is not a DC conductor.

Positive pad currents are extracted uniformly over the sampled land. The
source is a zero-drop boundary. Floating unloaded copper is excluded; an
unfed load, unresolved annulus, source/load overlap, non-convergence, or failed
KCL/energy balance causes an error. The model does not crop the rail, infer
package connections, or include the return net, regulator, connector, thermal
feedback, AC impedance, or current-capacity limits.

Use explicit physical power-input pins from the schematic netlist. Do not
assign a load to a feedback, enable, mode-select or configuration strap merely
because it is connected to a supply. Until actual loads are known, label
1-A-total scenarios as normalized geometry comparisons. Equal per-pin currents
are an assumption, especially across FPGA banks and different devices.

## Validation and presentation

- Run `test_pdn.py` with KiCad Python and the scientific environment on
  `PYTHONPATH`. Fixtures cover analytic sheet resistance, parallel barrels,
  a split sheet bypassed through another layer, parallel-via improvement,
  disconnected/wrong-layer/wrong-net contacts, removed lands and drill voids.
- Compare at least two pitches, terminal drops, total loss and via currents.
  Check mesh-origin sensitivity for selected bottlenecks. Corner peak density
  is mesh-dependent and is not an ampacity or temperature estimate.
- State barrel-plating assumptions and check sensitivity where barrel losses
  materially influence the recommendation. A high barrel current and a high
  barrel loss fraction are different observations.
- `pdn_render.py` produces sheet drop, density and via-current maps. Via-current
  summaries take the maximum segment magnitude per physical barrel, not the
  sum of segment currents. Preserve signs in machine-readable results.
- Present corresponding layers at the same XY scale and use common colour
  limits for before/after scenarios. Annotate sources, selected loads, current
  units, grid pitch, material assumptions and board hashes. An exploded-layer
  view must identify its exaggerated vertical separation. Do not draw current
  through inactive barrel stubs.

Choose the repair from the observed mechanism. Extra parallel vias can help a
shared transition; they do little for a long, narrow sheet detour if barrel
loss is negligible. A short broad supply connection can be preferable. Any
physical candidate still requires native DRC, all-net membership, mounting
returns, copper-width/reference preservation, layer review and fresh hashes.

When a new higher-priority same-net pour overlaps an old pour, fill ownership
may move between zone objects. Verify physical copper and width on the union
of that net's same-layer fills. Preserve the raw per-zone change report; an
ownership change is neither a copper loss nor permission to ignore a real
net-union neck regression.

## Portable interactive atlas

Use `scripts/pdn_atlas.py` with the scientific Python environment. It reads
existing solver outputs and does not open, refill or save the PCB. Copy
`templates/pdn-atlas.json` into the external analysis workspace and set:

- `title`: the display title, independent of project identity;
- `cases[].native`: the native export used by this case;
- `cases[].result`: a directory containing `report.json` and `fields.npz`;
- `label` and `stage`: display strings;
- `group`: comparison identity. Cases in the same group must have identical
  net, source and load-pad currents. They share colour limits and XY bounds.
  Omit it for an independent case with its own scales.

All input paths are relative to the manifest file. Example invocation:

```sh
python /path/to/kicad-engineering/scripts/pdn_atlas.py \
  --manifest /external/analysis/atlas.json \
  --output /external/analysis/atlas.html
```

The generated HTML embeds its PNG fields, CSS, JavaScript and metadata; it
needs no web server, CDN or Python installation to view. Copy it to another
machine and open it in a browser. The adjacent `.provenance.json` records
input, template, generator and output SHA256 hashes. Export/report board hashes
and the report's native-export hash must agree before rendering.

The viewer includes exploded copper layers, individual layer maps, linear
voltage-drop and logarithmic current-density scales, sources/loads, ranked
physical barrel currents, highlighting and coordinate tooltips. Layer count,
total current, mesh pitch and plating come from each result, not hardcoded
board assumptions. The maximum load metric is the maximum **mean pad drop**,
not the largest field pixel. Barrel circles use the layer-current magnitude;
the table ranks maximum segment magnitudes. Only active barrel portions are
drawn. Cases without barrels are supported.

Before delivery, open the generated file in a real browser. Check each case,
both map modes, all solved layers, via visibility/highlighting and a narrow
viewport; inspect the console and capture an overview and layer-map preview.
An optional Playwright installation can automate this browser check. Do not
claim mesh convergence merely because the renderer accepts a result: run the
numerical validation above first. Keep the entire skill directory together
when copying it, including the HTML template and scientific requirements.

For automated previews, install Playwright separately (`pip install playwright`
and `python -m playwright install chromium`) and run:

```sh
python /path/to/kicad-engineering/scripts/pdn_atlas_check.py \
  --atlas /external/analysis/atlas.html --output /external/analysis/previews
```

Use `--browser /path/to/chromium` when using an existing executable. This
checker captures overview/layer PNGs per case and verifies controls, solved
layer counts, shared comparison scales and JavaScript errors.
