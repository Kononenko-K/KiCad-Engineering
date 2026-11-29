# Manual routing topology and style

Routing increments must respect the **5-snapshot maximum beyond the main
project**, including all candidates, baselines and backups. Reserve a slot
before applying edits; see [rotation](tooling.md#snapshot-budget-and-rotation).
External auxiliary workspace roots also have an independent **maximum of 5**;
reuse existing roots for routing reports, analysis and tools.

## Reconstructing design intent

For a blocked escape, apparent grid disconnection, or a rejected pour, start
with the [failure decision tree](routing-failures.md). It connects the
observed failure to a specific experiment and the evidence needed to proceed.

### Multiport searches between congested banks

Bind each launch to the UUID and actual net of the source pad and check the
opposite pad on the loaded board. Several same-net points on the launch land
can be valid: for reproducible fanout prefer a qualified short centre exit if
present, then consider edge exits. Check the entire annulus, all through-hole
clearances and the actual paired-return site. Bind the fanout, masks and search
result to the board SHA. Give each search a private report directory: only the
saved-candidate writer needs a shared lock.

Label each layer's free regions, join only at through-barrel sites, and test
the terminal groups before expanding the maze. If a fine local probe hits a
genuine differential-pair reserve, enlarge the window around the *ends* of the
reserve. In one debug-interface escape from a BGA FPGA, two reachable regions
remained 1.847 mm apart on an inner layer even at 0.015-mm grid pitch. Widening
the window margin from 17 to 28 mm exposed a path over reference copper. Independent
routes from one frozen board may choose the same drill sites; replan the second
against the first installed route or solve both together.

`native_astar/weighted_wave.cpp` implements bidirectional multiport Dijkstra
with circular integer queues for explicitly allowlisted, ordinary slow nets.
Blocked cells and reserved copper are hard constraints. Use a separate *cost*
for traversing the broad part of a mutable pour and for drilling into it. If
a refill still splits a width-eroded sheet, protect the measured path between
contacts on that specific layer. A low path cost or completed search is not an
electrical acceptance criterion. `check_wave.py LIB` compares optimum costs and
budget/legality results with a single-ended heap solver on 180 windows.

### When components of a coarse routing grid do not touch

Measure the closest same-layer sites belonging to the two reachable terminal
sets. Test the **whole chord** in the continuous clearance-and-reference field;
if blocked, search a small fine-pitch patch spanning those exact sites. Join
the two coarse searches with that verified planar leg. It is not a via: retain
its real vertices, check the swept trace after simplification, then refill the
whole candidate. Recompute the link if the obstacles change. Do not raise the
global search budget to compensate for cells lost to rasterization.
`scripts/native_astar/seam.py` joins the two native wave searches under one
expansion budget. The caller must certify the edge in the continuous field
and check membership in the two terminal sets on the current board SHA.

If the two endpoints are in distinct polygon components even **before**
rasterization, look for a layer change between the terminal rooms. Intersect
the backed track polygons on the two layers with the all-layer keepout, drill
and return fields. A usable placement cell may contain no coarse lattice
point. Keep physical obstacles separate from refillable pour vetoes. Select
one site, measure its margin to the admissible cell boundary, then refill its
complete local lead and barrel before using it as a port. Compare two leads
to the same barrel to distinguish route damage from hole damage. In a 3-mm
window at a BGA debug output, another control trace's clearance envelope cut
a 0.371-mm chord. At a different via site, an inner lead disconnected the
supply at a power ball; a component-side lead to the same hole passed all
33 width screens in that design.

For a display control line, two disjoint components of a 0.09-mm grid had a
legal 0.255-mm chord on one inner layer. On another, a 3-mm patch sampled at
0.015 mm admitted a detour around a ground barrel. Both produced complete
signal paths; native width checks rejected the first for narrowing a 1.8 V
supply, the second for narrowing bottom-side ground.
Checking the launch in isolation distinguished a trunk problem from a bad port.
All proposed barrels together, without the trunk, passed the three bottom-GND
thresholds. Keeping B.Cu available only for short terminal launches then moved
the long run inside without losing the fine-grid BGA escape. KiCad CLI on
the saved display-control candidate confirmed one fewer open, no new DRC and 45 native
width screens passed across 34 rails. A snapshot may be retired after a
strictly additive successor passes both retained-block and reverse-refill
checks; keep the exact added UUID list and the fill comparison evidence.

### Profiling dense routing grids

If the C++ router appears to run for many minutes before reporting its first
expansion, sample the active process. Check for GEOS rebuilding an
`IndexedPointInAreaLocator`/STRtree during point queries. On Shapely 2.0 /
GEOS 3.11, prepare the **final** geometry before `contains_xy` on a large
grid: `g = union_all(parts).buffer(-radius); shapely.prepare(g); mask =
shapely.contains_xy(g, X, Y)`. Preparing `parts` or the geometry *before*
the buffer does not prepare `g`. Reuse unchanged clipped reference fills,
the through-drill field and its masks across diagnostics in the same frozen
board/window. Preserve the order of clip, union and offset. Compare direct
and prepared predicates on identical sites; keep any sampling explicitly
distinct from a full mask comparison. Independent read-only probes may run
with private SHA-tagged inputs and results; do not let a second worker
overwrite the terminal seed or hold the PCB writer lock during a long scan.

Measured example (a camera-interface enable, with board and launches held fixed):
an unprepared paired-return scan was interrupted after over 45 min. The same
worker with prepared predicates finished in 34.76 s, including A*. Six
reference masks each covered 1,089,978 sites in 0.210–0.222 s and matched
64 unprepared control sites per mask. This is a completed vs interrupted
job, not an exact end-to-end speed ratio. Its search still hit the expansion
limit. Cache identical single-layer legs (ordered start/goal sets) **only
within one frozen multiport search and budget policy**. A bidirectional C++
leg search then found a geometry in 340,382 expansions; native refill
rejected it for disconnecting a 1.8 V supply. A faster proposal is not a routed net.

If a multilayer search is disconnected when restricted to existing return vias,
measure the effect of adding a signal/return pair before enlarging the search
window again. On the legal through-drill grid, mark sites for the second barrel
with enough ground copper on the reference layers. Convolve that mask with the
allowed separation annulus: the inner radius comes from physical clearances,
the outer radius from the project's local return requirement. This is an early
feasibility screen. Reselect each return against the actual routed segments and
the other barrels, then check supply widths and source connectivity after refill.

For limited-window searches, profile the whole planner. Unfracture the native
fill first, then crop it with a halo larger than the composed geometric offsets
before buffering it in GEOS. Verify mask hashes as well as route parity on a
fixed board: clipping a fractured fill can alter the mask. Charge forward,
reverse and multi-endpoint searches against one per-job expansion allowance;
`slow_last_expanded()` reports even failed searches on the calling thread.
Report budget exhaustion separately from disconnection on the tested mask.

Compare the current PCB with the last known state, not just with screenshots.
Identify moved components, retained UUIDs, new segments and vias, and changed
pad-to-net assignments. Distinguish observations, assumptions, and user-confirmed
rules. Do not carry an old experimental ECO into the current board.

Measure main-run lengths, widths, pitch, layer usage, and transition counts;
identify tuning space. Look for shared group corridors, straight runs and 45°
diagonals, coordinated bends, and complexity confined to local fanout. Do not
treat isolated defects in the source as style conventions. The fabricator's
minimum clearance is not the optimum spacing for crosstalk control.

## Planning a complex route

1. Establish the actual endpoints: net names do not guarantee module identity,
   and airwire lists may be truncated. Reconcile pads with connected groups.
2. Start with PCLK/CK/DQS and the most constrained pins. Determine signal order
   at both ends; split the bus into order-preserving groups where necessary.
3. Check the package escape, the complete routing corridor, and the approach
   at the far end. Through vias obstruct every copper layer. Open space on a
   layer does not establish that a particular BGA pin can reach it.
   Include footprint-owned rule areas as well as board-owned zones in native
   geometry inventories. For castellated modules, identify which side of each
   host land faces the module keepout before choosing external via positions;
   clearing the land alone does not establish a legal escape.
   Inspect filled power copper as well: crossing its only neck requires a
   planned restoration of the power path. A traces-only view hides this layer
   occupancy. For a short bridge, consider connecting existing supply vias or
   decoupling pads on the component's mounting layer.
4. Consider a shared group detour and local endpoint-fanout changes before
   numerous independent detours. Compare added length, skew, transitions,
   return-path copper, and space taken from adjacent interfaces.
5. Confine signal-order permutations to the endpoints; keep the main corridor
   orderly. Do not impose alternating horizontal-only/vertical-only layer
   assignments when the existing layout uses diagonal corridors.
6. When blocked, evaluate local fanout changes, a detour, a justified layer
   transition, reworking an adjacent group, an agreed pin-assignment ECO, or
   placement changes, in that order. Removing an interface is a functional
   design decision, not a side effect of routing.

Do not automate route search for this planning process. A geometry script checks
explicit points selected by the engineer or agent; it must not choose the next
point or enumerate hundreds of candidates. After DRC, correct an understood
local cause and document the decision.

Evaluate narrow-channel capacity separately from open routing area. For a
straight passage between identical vias with pitch `P` and copper diameter `D`,
a necessary condition for `N` traces of width `W` and uniform clearance `S` is:
`N·W + (N+1)·S ≤ P−D`. This is a local capacity estimate, not proof of access
at either end: adjacent rows, traces, and antipads may block the approach.
Routing one clock does not establish that the entire bus can pass.

### Optional corridor-window diagnostics

Reusable exporters, profile-driven map generation and checks are documented in
[window-maps.md](window-maps.md).

A generalised Voronoi diagram or medial axis of free space can reveal local
windows and bottlenecks before selecting a topology. Use actual copper
boundaries: a point-centre diagram of unequal pads, vias and traces does not
measure available clearance. Expand fixed obstacles by the applicable
clearance plus half the proposed trace or full pair/group envelope width.
Keep the free-space polygon mask separate from its skeleton.

For a straight common corridor, define the copper envelope explicitly:
`E = W` for one trace, `E = 2W + G` for a symmetric pair, and
`E = sum(W_i) + sum(G_i)` for an ordered group. A local physical opening
must accommodate `E` plus the applicable clearances on both sides. With a
uniform side clearance `C`, a conservative circular envelope expands each
obstacle by `C + E/2`; add a documented polygon/numerical guard if needed.
For a via use its actual layer-dependent annulus and drill restrictions.
Use effective rules for the proposed net and each obstacle, not a global
minimum where a stricter class or custom constraint applies. This capacity
screen does not prove endpoint access, polarity order or coordinated bends.

Boundary-sampled point Voronoi is an approximation, not an exact segment
Voronoi diagram. State the sampling pitch and polygon error, check sensitivity
on analytical slots and compare representative open/blocked locations with
native shapes. Validate whole skeleton segments, not just their endpoints;
coarse sampling can omit narrow branches. Artificial crop boundaries must be
labelled and must not be interpreted as physical board edges.

Build separate maps for a trace on one layer and a new through-via, whose
obstacles are the relevant all-layer union. Check drill constraints separately
unless explicitly shown to be dominated by the copper-envelope restriction.
Intersect trace windows with the required continuous reference coverage, and
overlay power fills and reserved tuning corridors. Repourable copper is not
automatically safe to cut; return contacts and island/DC preservation still
need native verification. Distinguish same-net landing permissions from a
conservative generic foreign-copper map.

Use these maps as geometric evidence for manual topology selection, not as
an endpoint-to-endpoint path search or an instruction to follow every skeleton
bend. Apply orderly straight/45-degree runs and coordinated pair bends, then
perform the usual native clearance, reference and power checks.

Record the source PCB hash, rule revision, layer/profile, envelope dimensions,
polygon error, sampling pitch, reference masks and tuning reservations with
each map. Regenerate affected maps after copper, placement or rule changes.

## Accepting router additions

### Portable slow-signal search

Build the [native library](#compiled-multilayer-search) first. `python3
scripts/slow_signal_astar.py window.json --library <library-path>` uses the
same C++ engine as the multilayer planner, without loading KiCad. Set
`SIGNAL_ASTAR_LIB` to omit `--library`. Example JSON (illustrative dimensions):

```json
{"net":"LED_EN","routing_class":"slow_signal","allowed_slow_nets":["LED_EN"],"controlled_impedance":false,"layer":"F.Cu","pitch_mm":0.1,"max_nodes":200,"max_length_mm":1.5,"start":[0,1],"goal":[6,1],"grid":[".......","..###..","......."]}
```

Export a fresh board-specific mask that already accounts for trace width,
clearance, holes, rule areas, power copper, tuning reserve, reference and raster
error. For exact native shapes, import `search()` with a swept-segment `edge_ok`
callback. The single-layer mode uses physical step lengths (1 and √2 pitches)
and prunes paths over `max_length` during search. `search()` is a geometry
primitive: classify the net before calling it. Check off-grid pad leads and
post-simplification geometry in KiCad.
The generic tool never selects nets or layers, creates vias or guesses a stackup.
Use a batch of ordinary control signals, try simple elbows first and inspect the
exceptions. Do not use this tool on power distribution, impedance-controlled
signals or high-speed buses, even if a path on the grid exists.

### Compiled multilayer search

Build `scripts/native_astar/` once for both modes. The Python adapter handles
inputs and results; there is no separate Python pathfinder. Validate proposed
copper by batch refill and native delta checks.

From the skill directory, choose a build directory inside the project workspace:

```sh
cmake -S scripts/native_astar -B build/astar -DCMAKE_BUILD_TYPE=Release
cmake --build build/astar --config Release
python3 scripts/native_astar/check.py build/astar/libslow_astar.so --bench
```

Use `libslow_astar.dylib` on macOS or the generator's `Release/slow_astar.dll`
on Windows. The core uses the C++ standard library only. `slow_astar.h` is the
C ABI; `backend.py` accepts native contiguous arrays without copying. `check.py`
contains a complete two-layer example with an obstructed top layer. Supply a
separate cost per permitted layer, via cost, search margin and node budget. At
weight 1 it searches by grid cost (10/14 orthogonal/diagonal); higher weights
prefer speed over minimum cost. Enforce physical length/via limits on the result.

`occ[layer,y,x]` is int16, `via[y,x]` int16, `returns[y,x]` **uint8**. A set
return bit means the caller qualified that site. Pre-expand the via mask for the
entire barrel through all physical layers, not just the search layers; reserve
power necks, reference copper and tuning space. Rasterization samples cell
centres with even–odd holes; supply clearance and raster-error margins yourself.
Use the guarded Python entry point to require the allowlist and deny controlled
impedance. A native C caller must enforce the same classification before search.

`check.py --bench` times five warm native mask searches on a 180 × 100 grid;
it excludes polygon extraction, refill and DRC.

- For a local control branch, choose the two connected groups, layer, available
  window and permitted detour first. Compare straight/45° elbows and bounded
  A* on identical geometry. Check the full width of every edge, including
  off-grid leads and any simplified path. Protect filled power and SW shapes,
  continuous reference copper, capacitor returns and tuning space. A shortest
  path in a limited graph can still be too long; exhausting a window does not
  prove the board is unroutable. Keep timing and placement limits separate
  from empirical search limits. Merge forward collinear segments exactly.
- In a KiCad 10.0.4 / Freerouting 2.5.0 trial, DSN `protect` constrained the
  router but full SES import recreated every original track/via UUID. Test an
  import in isolation before using SES on manual layouts. If identity or copper
  changes, extract only verified additions onto the original native board.
  Inspect the stage log: a time-limited run can write an SES during fanout,
  before a full routing pass. A saved session or a lower airwire count alone
  is not evidence of a usable result.
- After refill, check which branch actually joined, all new DRC entries, retained
  geometry and IDs, mounting-side ground contact groups and narrowed necks.
  Count nets separately from connections: joining two of three pads can remove
  one airwire without completing the net. Use these accepted results, not raw
  router completion, when comparing approaches.

## Duplicates and unintended remnants

- **Overlapping segments:** compare net, layer, centreline, and interval overlap.
  A segment can be entirely contained within a longer one even if their endpoints differ.
- **A multilayer loop:** two paths between the same vias can provide complete
  connectivity and pass DRC. Inspect the graph and each branch layer by layer.
- **A branch:** distinguish an accidental stub from a pull-up, termination, or
  intended branch. Do not remove all dangling vias; many are future endpoints.
- **An unintended layer:** a short signal segment on a reference plane may
  result from an accidental layer switch. Establish the intended path before removal.

Select the retained branch based on length, layer, reference planes, routing
regularity, and available space. Log removals by UUID and demonstrate that the
intended pad groups remain connected. Summing all segment lengths inventories
copper; it does not measure the signal channel.

## Reserving space for delay matching

For each group, specify the expansion side, available width, and estimated
additional length. The reserve must be adjacent to the shorter traces, rather
than separated from them by a longer trace or another interface. Keep incidental
control signals, power connections, and vias out of this space.

Before signing off timing, establish the operating frequency/mode, edge rates, stackup,
package delays, and controller constraints. For DDR, match each byte lane to
its DQS and treat CA/CK separately; do not impose a common length on all DDR
nets without a specification. For a source-synchronous parallel camera bus,
measure data and qualification signals relative to the sampling clock.
For differential pairs, address intra-pair skew first. For a multi-lane PCIe
link, [check the lane-to-lane delay spread](tuning-patterns.md#pcie-lane-to-lane-skew)
before reserving space for inter-lane tuning.

Include series components, modules, and cables in the complete channel.
Tightly packed serpentine sections with strong self-coupling do not add delay
in direct proportion to their geometric length. Recheck impedance geometry
and DRC after tuning.

For a provisional PCB-only correction, state the target/reference and the scope
of the delay estimate. For an editable rounded serpentine, follow the
[single-track tuning procedure and worked example](tuning-patterns.md):
**Tune Length of a Single Track** (`7`) → **Properties** (`E`) → **Fillet**.
Keep a straight bridge if a via field divides the reserve. After saving, check
that the generator owns actual arcs, its settings reopen, the full copper width
stays over the references and no short entry or exit stub bypasses a turn.
Use native arc lengths; report the window copper, gain over its base and
pin-to-pin delay as separate measurements.

## Vias, reference planes, differential pairs, and power

- Define the stackup, via dimensions, and permitted fabrication processes in
  the project profile. Do not inherit minimum dimensions from another board,
  including a small module.
- BGA via-in-pad can improve escape routing; verify fill/cap requirements,
  assembly constraints, and fabricator capability. For QFNs and connectors,
  place vias beyond the pads and check the annular ring, hole, solder mask,
  and paste. A via centre outside a pad does not establish that there is no overlap.
- Before routing a differential pair, verify native KiCad recognition. Its
   nets must share a base name and use matching native polarity conventions.
   Prefer unambiguous `_P`/`_N` or `+`/`-`; some KiCad versions also recognise
   `P`/`N` before numeric lane suffixes. Confirm the actual complementary net
   with native lookup and assertion probes rather than renaming by assumption.
   `DP`/`DM` alone do not form a recognised pair. Check both polarities against
  physical pins and reconcile schematic labels, sheet ports, PCB names, and
  netclass assignments. A nearby second trace is not evidence of recognition.
- Route a differential pair together, with coordinated bends and controlled
  spacing. Keep deliberate local uncoupling near pads short. An outer-layer
  section does not inherit the impedance model of an internal stripline.
- Distinguish router presets from checked rules: a netclass differential gap
  is a routing optimum, not a DRC minimum or maximum. Use layer-appropriate
  `diff_pair_gap` constraints for coupled trunks; inspect and measure endpoint
  fanout separately. Establish an uncoupled-length budget from the interface
  requirements and escape topology before treating it as an acceptance limit.
  Do not infer acceptable uncoupling or skew from a small total length mismatch.
- At every transition, check the return path to the reference planes actually
  used. Reserve room for GND vias early; proximity to an arbitrary GND object
  is insufficient.
- Check every new through via on all copper layers, even when it serves only
  a short power connection. A clear position on a power-pour layer may intersect
  a signal pair on another layer. Check hole clearances as well.
- Do not cross reference-plane gaps. GND-via distance and sampled copper
  coverage are diagnostic metrics, not proof of signal integrity.
- Size and shape power copper for current, voltage drop, current-loop geometry,
  and thermal performance. Prefer broad pours and short necks; copper between
  a switching node and its inductor must use the correct net. Check decoupling
  ground connections on the mounting layer and multiple nearby GND transitions
  around power circuitry as required by the circuit. Recheck power islands
  after signal routing.
### Staggered peripheral escapes

Size a family of exits from the pin pitch, track width, and via annulus and drill
clearances. Alternate near and far rows where they open a lane for the next pin;
check lead-to-lead and lead-to-barrel distances, including the existing exits at
both ends of the bank. Reserve selected launches before routing the trunks. A
valid site in isolation is not evidence that either a bank or its inner-layer
egress works. Count completed native connections after refill. If a nearby
passive is movable, compare a local move or rotation against the cost of routing
around it, and include both pads, courtyards, power feed and local return in the
placement change. For a standalone GND stitching via, set an explicit retained
net and read its assigned net back from the saved PCB.
