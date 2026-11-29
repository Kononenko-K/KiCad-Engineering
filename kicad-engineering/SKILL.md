---
name: KiCad Engineering
description: Design, review, and continue KiCad schematics and PCBs; preserve manual layout, plan dense BGA and high-speed routing by topology, repair duplicate tracks, verify ground-via stitching and return paths, evaluate copper balance and thieving, generate multilayer DC power heatmaps and interactive atlases, and prepare portable manufacturing projects.
---

# KiCad Engineering

Take the project from requirements to a verified manufacturing package. When
continuing a manually routed PCB, first reconstruct the user's design intent.
Derive dimensions, fabrication processes, and delay targets from the current
project and component documentation; example values are not defaults.

In reusable examples, identify the device by role and package (for example, a
reset input on an FPGA in a BGA package). Keep the measurement and acceptance
test; put the board name and exact pin map in the project report.

All paths below are relative to this skill directory. The user selects the
project files separately; the working directory need not be the skill directory.

Maintain this skill entirely in English, including references, templates,
examples, code comments and messages in bundled tools.

## Workflow

1. **Establish the task and current state.** Read the project instructions,
   requirements, latest decisions, schematic, PCB, rules, and library tables.
   Identify the authoritative project copy, KiCad versions, and source of truth
   after manual edits. Check open editors, unsaved MCP/IPC state, and on-disk hashes.
   **Physical PCB revisions:** the first board is Rev A. Advance one letter only
   when the factory actually fabricates a changed board (a respin). A repeat run
   of the same board keeps its letter. Identify CAD, drawing, BOM and export
   iterations by SHA256; preparing a package or placing an order does not advance
   the revision. See [release and handover](references/design-workflow.md#9-release-and-handover).
2. **Preserve the source.** Create a snapshot with SHA256 hashes in the location
   required by the project's current storage policy, or reuse an identical existing snapshot. Keep **at most
   5 snapshots in addition to the main project**, across all directories;
   rotate obsolete copies before creating another. Record placement, pad-to-net assignments, conductor
   UUIDs, and baseline DRC results. When continuing manual routing, do not let
   outdated generators rebuild the board. See [references/tooling.md](references/tooling.md).
3. **Select the engineering stage.** For schematics, libraries, placement, and
   release, read the relevant sections of
   [references/design-workflow.md](references/design-workflow.md).
   For layout analysis or routing, always read
   [references/routing.md](references/routing.md) and
   [references/verification.md](references/verification.md).
   If no path is found, adjacent launches collide, or a refill damages copper,
   use the [routing failure decision tree](references/routing-failures.md)
   before retrying: identify a measurable failure, change one cause, and name
   the result that would justify the next step.
4. **Define a verifiable plan.** Use
   [templates/project-profile.md](templates/project-profile.md) for project
   parameters and [templates/route-plan.md](templates/route-plan.md) for complex
    signal groups. Choose escapes, signal order, layers, return paths, and tuning
    space first. Address the most constrained pins and effects on adjacent interfaces.
    For dense or unclear passages, consider clearance-aware Voronoi/medial-axis
    window maps as described in
    [corridor-window diagnostics](references/routing.md#optional-corridor-window-diagnostics).
    Use them to assess corridor capacity before choosing the topology.
5. **Implement a small, complete routing increment.** Remove confirmed duplicates
   only after establishing that the retained path preserves the intended connectivity.
   Preserve placement and tuning space. Make straightforward corrections within
   the task scope; pin-assignment ECOs, removal of functional blocks, and mechanical
   changes require a separate decision.
6. **Verify the candidate.** Refill zones → run native DRC → compare connectivity
   and object preservation → inspect return-path and power copper → review each
   layer visually. Resolve new violations. A zero CLI exit code does not mean
   the board passes DRC.
7. **Install the verified result.** Recheck source hashes and editor state; if
   they conflict, reload the latest manual work. Keep a backup and replace only
   verified files. Do not automatically copy back a `.kicad_pro` file that the API
   may have rewritten while saving the PCB.
8. **Update the status and continue.** Record the specific changes, verification
   evidence, remaining unrouted connections, and next routing bottleneck.
   Geometric connectivity, timing closure, and release readiness are distinct stages.

## Mandatory routing principles

**Choose the method by electrical function before giving any nets to a router:**

| Net function | Method | Acceptance |
|---|---|---|
| Controlled impedance, differential pairs, high-speed data, clocks with critical timing or return paths | Manual topology, launch, common corridor and reference. Exclude from every autorouter allowlist, including A*. | Check stackup, return, coupling and electrical delay as applicable. |
| Power distribution and GND | Plan polygons/planes and short necks to loads; use net-aware SW–L copper and physical stitching. | Check filled islands, neck width/length and mounting returns against project limits. |
| Ordinary slow control (e.g. enables, straps, IRQ, low-speed status) | Route batches with a protected autorouter or bounded A*. | One native refill and delta DRC/connectivity/retained-copper check per batch; inspect failures and outliers. No per-net SI exercise. |
| Local feedback, bias, bootstrap, reset or a clock with a specific layout constraint | Classify by the actual component requirement; use constrained local search only when electrically appropriate and not impedance-controlled. | Enforce length, branch/loop, noise separation and return constraints specific to the circuit. |

Classify by the fastest relevant edge, topology and component requirements, not
by the protocol name or nominal clock rate alone. Do not send unclassified nets to the router.

- **Snapshot retention: maximum 5 beyond the main project, at any time.**
  Count source/baseline, candidates, rollback copies, standalone CAD copies,
  archives and KiCad automatic backups together; each state inside an archive
  counts separately. Retire an obsolete copy before allocating a new slot.
  Preserve active verification inputs and unique manual work; keep a registry
  of retained paths, roles and hashes. Prune obsolete large exports/renders too.
  See [storage and rotation](references/tooling.md#snapshot-budget-and-rotation).
- **External auxiliary workspace retention: maximum 5 at any time.** Count
  analysis, reports, tools and archives as well as candidate workspaces. Reuse
  existing roots; consolidate retired stages before opening another root.
  Register paths and roles and repair active dependencies after relocation.
  Nested CAD states still count against the independent five-snapshot budget.
- Follow the latest project storage location decision. When the user requests
  current materials inside the project, use a compact work directory, move CAD
  states atomically, and prune reproducible exports/renders/caches. Keep verified
  inputs and regeneration commands for unfinished checks; moving a candidate
  into the project does not mean accepting or installing it.

- Select complex topology and reserved corridors before route search. Where
  the project permits automation for remaining signals, compare a direct elbow
  with bounded A* on the same layer and obstacles. For protected DSN/SES or
  local searches, see [accepting router additions](references/routing.md#accepting-router-additions).
  Record useful findings with their tool version, scope and verification result.
- Plan the entire interface: orderly routing corridors, straight runs and 45°
  diagonals, with local detours near packages. Keep accessible tuning space
  alongside the shorter traces.
- For high-speed groups, prefer a single internal signal layer between endpoint vias. Justify any
  unavoidable intermediate transition, including its return path and added skew.
- For ordinary slow control, use legal through vias to pass occupied channels.
  When the project permits this, use a modest via cost rather than an arbitrary
  per-branch quota. Verify clearances, connectivity and filled copper per batch.
- Use via-in-pad selectively for BGAs, two-terminal components, and justified
  power connections. Escape peripheral QFN pads and connector pads with a trace
  to a via outside the pad. Review thermal/exposed-pad structures separately.
- Do not length-match using the total copper length of a net with loops or
  branches. Establish connectivity and topology first, then evaluate electrical
  delay using package delays and interface requirements.
- Do not relax design rules merely to make a candidate pass DRC.
- **Ground-via stitching:** plan edge rows and interior fields separately. Keep
  connector/signal-transition returns, mounting rings and decoupler vias fixed.
  When tightening pitch, replace only the identified general-stitch groups;
  qualify the new annuli on every target plane and compare the same XY probes
  before and after. See [ground stitching and pitch changes](references/ground-stitching.md).
- **Before adding copper thieving**, measure actual layer coverage and compare
  equal-XY windows on layers opposite each other in the stack. Use the fabricator's
  process and the electrical keepouts to decide where fill would help. Preserve
  continuous references and power delivery; reserve panel-border thieving for CAM.
  See [copper balance and thieving](references/copper-balance.md).

## Bundled tools

Commands and limitations: [references/tooling.md](references/tooling.md).

| Script | Purpose |
|---|---|
| `scripts/copper_density.py` | Read-only layer and window coverage, clipped to the board outline, with same-XY mirror-pair differences. [Measurement and Gerber check](references/copper-balance.md#measure-the-saved-artwork). |
| `scripts/stitch_coverage.py` | Read-only comparison of nearest through-via distance on a frozen list of qualified XY probes. Reports the median, 95th percentile, maximum, and worst coordinate. [Usage and limits](references/ground-stitching.md#measure-the-saved-boards). |
| `scripts/native_width_sheets.py` | Process-local reuse of identical KiCad fill/track unions for width screens; [cache keys, bbox caches and parity checks](references/verification.md#accelerating-repeated-copper-checks). |
| `scripts/native_astar/` | Single C++17 A* engine for **allowlisted slow control signals**. [Single-layer JSON CLI / swept-edge callback](references/routing.md#portable-slow-signal-search) via `scripts/slow_signal_astar.py`; [multilayer batch API and build](references/routing.md#compiled-multilayer-search) with explicit through-via and return masks. |
| `scripts/inventory.py` | Native geometry, pad/track/via connectivity, and comparison with a baseline |
| `scripts/tuning_patterns.py` | Read-only audit of saved settings, member ownership and actual arc lengths. [Editor procedure and examples](references/tuning-patterns.md) · [straight-base seed template](templates/single-track-fillet.sexpr.in). |
| `scripts/topology_report.py` | Identify potential collinear duplicates and cycles in the segment-endpoint graph |
| `scripts/window_geometry.py` | Read-only native copper, drill, keepout, fill and outline export for routing-window diagnostics |
| `scripts/window_map.py` | Configurable trace/pair/group/through-via free-space masks and sampled-boundary Voronoi maps; no route search |
| `scripts/apply_plan.py` | Apply an explicit JSON plan to a new external copy, with source-hash verification |
| `scripts/audit_delta.py` | Check declared changes, DRC differences, and preservation of previously connected conductors |
| `scripts/power_connectivity.py` | Audit pads, tracks, net-aware copper shapes and individual filled copper islands |
| `scripts/signal_path.py` | Measure an unambiguous straight-track physical-pin path, branches, barrel distance and conditional delay; refuses arcs |
| `scripts/power_sheet.py` | Single-layer finite-volume DC voltage/current-density SVG heatmaps from native filled copper |
| `scripts/pdn_export.py`, `scripts/pdn_geometry.py` | Native multilayer copper export and physical-barrel cut sets with downstream pads |
| `scripts/pdn_solver.py`, `scripts/pdn_render.py` | Multilayer DC sheet/barrel drop, current-density and via-current maps |
| `scripts/pdn_atlas.py` | Self-contained interactive HTML atlas with exploded layers, shared before/after scales and selectable barrel currents |
| `scripts/si_channel.py` | Conditional scalar transmission-line step, reflection and random-NRZ eye estimates |
| `scripts/si_geometry.py` | Native pair paths, stackup and copper screening to supported stripline sections and explicitly flagged fallback channel elements |
| `scripts/si_cross_section.py` | Cached dielectric/vacuum electrostatic solves for balanced differential impedance and delay |
| `scripts/si_geometry_sensitivity.py` | Mesh, domain, geometry/material and conditional channel sensitivity comparisons |
| `scripts/si_losses.py` | Causal dielectric participation and effective-slab/surface-current conductor losses |
| `scripts/si_loss_sensitivity.py` | DC/skin/dielectric/combined frequency, step and eye comparison |
| `scripts/si_via.py` | Native local reference-fill export and experimental cached openEMS four-port via coupon |
| `scripts/si_via_mesh.py` | Native copper surfaces, fixed ports and local graded coupon meshes |
| `scripts/si_via_native.py` | Read-only native local copper export, explicit terminal cuts, port checks and native-coupon meshing |
| `scripts/si_via_network.py` | Full wave-matrix S extraction, uniform-line references and conditional passive LC fits |

To verify the saved single-track fillets, run `"$KICAD_PYTHON" -B "$SKILL_DIR/scripts/tuning_patterns.py" --board "$BOARD" --require-fillet`. Reopen the pattern with `E` to check its editable fields.

For fast electrical estimates, read [references/quick-analysis.md](references/quick-analysis.md).
For multilayer supply bottlenecks, read [references/multilayer-pdn.md](references/multilayer-pdn.md).
For reusable corridor-window scripts, profiles and validation, read
[references/window-maps.md](references/window-maps.md).
For local 3D coupon setup, read [references/openems-setup.md](references/openems-setup.md)
before building or troubleshooting openEMS/CSXCAD.
Use explicit device, stack, load and source assumptions; check analytical
fixtures and numerical convergence. These estimates supplement the native
connectivity/DRC workflow and do not select routes or establish SI/PI signoff.

These are supporting tools, not a general-purpose autorouter or a substitute for
ERC or signal-integrity analysis. Installation and self-contained verification
examples: [references/installation.md](references/installation.md).
