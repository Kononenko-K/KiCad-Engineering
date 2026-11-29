# Candidate verification and evidence

## Minimum checks when continuing a manually routed PCB

For a dedicated zone-only stitching via, set the explicit net and the free-via flag (`SetIsFree(True)` in KiCad 10 SWIG). After a native refill and save, check its **reloaded net**, position and annular contact on every intended return plane: a non-free via can be reassigned to an unrelated nearby supply. Also inspect any newly single-barrel-fed island. A new ground via may collect an unloaded outer-layer sliver even while all reference sheets remain connected. Distinguish a real terminal or sheet feed from this dead copper; if using a local pour-only relief, recheck the filled power and reference geometry with the via still in place.

If a proposed route passes signal connectivity but cuts a supply sheet or
reference, follow [the failure decision tree](routing-failures.md#route-damages-copper-after-refill)
to isolate the responsible lead, barrel or trunk before the next full run.

### Timing real saved-board decisions

Time the fanout, window/mask preparation, first useful path, native refill and
serialization, independent reload, CLI DRC, power/return and width checks.
Report wall time, not the sum of concurrent jobs. Say whether guards, ports
or geometry were learned on prior failed attempts. A replay of a known path,
a first save after developing guards, and the first decision on an unseen net
measure different things. Stop the timer on a rejection as well as on a pass.

For two alternative connectors on one receiver, identify the single physical
tee and the three terminal pads of **each conductor** on the saved board. Measure
the unused arm from the trunk layer to the empty connector, including the
appropriate portion of the via barrel. For each populated-port case compare
only the two active pad-to-receiver paths for pair skew. A local fit with
partial trunks, or the sum of all three arms, does not give the installed
channel delay. State whether the unused port has a cable.

For a vertical-to-horizontal flex socket change, verify the contact face and
pin order in the assembled orientation. If system/cable numbers differ from
manufacturer circuit numbers, cross-check the full row against production pad
coordinates and nets, document both numbers and mark the supply/ground ends.
Check the open actuator's swept area against the enclosure and board edge,
not only the closed footprint courtyard. Report nominal overhang separately
from finger and tolerance allowances.

For filled/capped vias, check the effective process on the saved board. A via
may explicitly request a process, explicitly disable it, or inherit the board
default; checking diameter and drill or only the new vias misses inherited
exceptions. Verify fill and cap independently.

For ordinary additive candidates: check every retained CAD block (excluding
actual stored zone fills), previously connected same-net groups by conductor
UUID, actual net/geometry of new items, reference gaps outside their antipads,
and the DRC delta and remaining nets on **the saved SHA**. Enumerate all actual
poured net names plus any tracked supplies without a pour. Check root-fed
geometry after drilling, existing mounting paths/vias, new barrel bridges and
contact membership in the eroded sheets. Identical **ordered** integer operands
can skip both unions; for changed operands use the full native boolean/XOR and
width tests. Do not compare only total area or a count of connected pads.

For a rotated component, assert the complete contact UUID/net set, side, centre
and orientation. Compare each contact in the width-eroded sheet at its actual
coordinate on **each** board, even if the sheet itself is unchanged. Replay only
the declared pose on the source in memory and serialize the individual footprint:
its complete block must match the saved candidate, including pad angles, fields
and graphics. Measure the mounting-side courtyard clearance on the saved board.
In one hub layout, anchoring a strap pad allowed two I²C leads to move; 16.075 s
for the prepared search and 9.890 s for refill/save. A verifier start failure
required a separate 21.465 s full saved-board audit; it was not a single timed pass.

`scripts/native_copper` packages whole integer contours using KiCad's public
polygon `Format()` in one call per shape; no per-vertex SWIG iteration or live
board pointers in the offline solver. Include holes/slots, land flashing,
layer-specific padstacks, footprint zones and net-carrying graphics. Reject
unhandled arcs or use the reference verifier. Use per-thread GEOS contexts.
The compiled critical-vertex pass and 1-nm geometry matched the physical
34-root control: 3.805/3.820 s to load, extract and analyze the baseline and
candidate respectively; 0.034/0.046 s for the graph stage. Two additional
regulator roots brought coverage to 36 roots across all 35 poured nets. Test
*negative* examples on fresh refills: both solvers found the same 12 lost
conductors on one supply, and 84 + 18 on two other rails in a second case.
`check.py LIB` in `native_copper` tests land/drill contact and bridge removal.

In a strict replay, even a tiny difference in refilled polygons is a different
PCB SHA. Use a serialized stream for a byte-for-byte check at the snapshot
limit; never transfer a receipt from the archived PCB to a different stream.
If the native refill varies, benchmark a genuine first write and rerun all
checks on its actual file. For an exact rollback of additive work, a proven
compact delta of changed *fill lines* plus the declared conductor UUIDs can
recover the original bytes when a reverse refill cannot. Verify reconstruction
before retirement and require a free registered slot before restoration.

When a saved route preserves DC connectivity but splits a width-eroded sheet,
intersect each old contact group with the new sheet components and record the
actual fragment sizes. For a BGA debug output, CLI reported one fewer open
and the DC roots were intact, but a 40-contact supply group on an inner layer
split into 27 + 10 + 2 + 1 at the design's 0.4 mm threshold.
Select contact pairs joining the fragments on the **original** eroded copper;
check their whole reserve paths and the contacts again on the working SHA.
Keep measurements from the failed saved file rather than attributing a second
native refill's geometry to it.

For a *new* supply there is no previous contact group to preserve. Require
both vias of every planned transfer pair to land on the same continuous
width-eroded sheet, from the source pair to the load pairs; check each local
pad-to-sheet neck as well. Moving existing vias with their UUIDs requires
testing the original and new positions on their respective fills. These tests
can expose a throat in a supply that still has zero opens and no DRC errors.

If refill disconnects an otherwise remote load, retain a physical witness
(e.g. a named pad that lost its root). Bisect the rejected additions on fresh
copies of the same source in RAM, testing tracks and barrels separately.
A failing subset is sufficient to reproduce the loss, not necessarily minimal.
For a camera interface, seven consecutive inner-layer segments with no new
barrels reproduced the loss of a peripheral's supply pin. Reserving the
affected supply path on the cut layer permitted a different route; guarding
that supply on every layer disconnected the search space.
The saved bypass passed all 34 rails, 42 width screens and 639 prior groups.

If a full route passes native connectivity but fails sheet width at one
contact, first try a local splice between fixed vertices on the same layer.
Reserve the measured path from that contact to its neighbor in the original
width-eroded pour. Recheck the *entire* route and all rail layers after refill:
a list of likely rail/layer combinations can miss even an isolated bypass
feed on an unexpected layer. Keep in-memory results tied to both the board
SHA and the proposal digest, then repeat on the serialized candidate.

For a proposed signal/return pair, check the neighboring supply **on every
layer touched by its clearance envelope**, including the exposed narrow lead
between a regulator and its decoupling. Testing zones that contain the centre
of the return is insufficient: a return outside the boundary can still narrow
the feed beside the signal hole. Compare the full-board native refills with
the saved geometry at the design's width thresholds. A cropped projection is
an early screen, not evidence that connectivity or width was retained. If
the pair fails, test the signal alone, then the return and remote launches.
Reserve a real contact-to-contact path in the original width-eroded sheet;
check the revised route against the refilled copper again before accepting.

In KiCad's SWIG bindings, a via returned by `GetConnectedItems(pin)` may be
wrapped as `PCB_TRACK` even though `GetClass()` is `PCB_VIA`. Resolve its UUID
against `board.GetTracks()` before testing the Python subclass or querying
drill properties. Check one known connected pad-to-via group against the
planner's reported barrel count before treating a zero-port endpoint as blocked.

In KiCad's SWIG API, `BOX2I.GetOrigin()` can be a borrowed vector. Retain the
box while reading its coordinates (`bb = item.GetBoundingBox(); a = bb.GetOrigin()`).
Building a spatial index from `item.GetBoundingBox().GetOrigin()` can silently
move one corner of the cached box: the native DRC then sees shorted exposed pads
and long crossing traces which the routing field omitted. Verify the index on
a known pad interior and a near-miss along a long track before using it for fanout.

All verification copies share the **maximum 5 snapshots beyond the main project**
budget, including refilled baselines, candidates, rollback files and archives.
Reserve space before making a copy; reuse a hash-identical immutable source when
appropriate. Follow [rotation rules](tooling.md#snapshot-budget-and-rotation).
Also check the independent **maximum 5 external auxiliary workspace roots**,
including verification reports and tool environments; reuse existing roots.

1. Check the baseline and candidate with the same KiCad version and identical
    `.kicad_pro`, `.kicad_dru`, library tables, and libraries. Refill both copies.
    Keep the installed-source hash distinct from the refilled-baseline hash.
    A refill can change unrelated copper even without an outline edit. If
    hashes differ, compare serialized non-fill content and use native filled
    polygon XOR/difference to locate physical changes. Check affected-net
    conductor membership, mounting contacts and DRC; do not dismiss a small
    changed area before locating it, since it may be a critical neck.
2. Compare UUIDs and geometry for all pads, footprints, tracks, and vias. Every
   deletion or move must match the explicit plan. Preserve net assignments,
   mechanical features, zones, and components unless the plan declares a change.
3. Compare **connected-group membership**, not just group counts. Retained
   conductors from each original group must remain connected; new connections
   may merge groups. A lower overall airwire count does not compensate for
   breaking another net.
4. For power and GND, treat each filled island separately. One ZONE object can
   contain multiple disconnected islands; do not collapse them into a single
   graph node.
   Fill-outline indices are not stable across refills. Match old and new islands
   by native geometry and conductor membership before calling an island new or
   removed. Classify unmatched conductor-free fragments explicitly; proximity
   to an old island or a small total area does not establish connectivity.
   For pad/via contacts, check actual land presence with `FlashLayer(layer)`
   and intersect native geometry after excluding the drill void. Do not gate
   this test on `IsConnectedOnLayer`: it can be false for a filled island wholly
   contained within an enabled annulus. Such an island can be fed through the
   via barrel even though the native per-layer connection flag is false.
5. Separate new or worsened native DRC violations from remaining baseline
   violations. Compare type, affected objects, description, and numeric values,
   not just counts. If redrawing changes UUIDs, review the differences by content.
6. Inspect the selected route visually on each layer. A diagnostic image without
   zone fills cannot establish reference-plane continuity; a pad's bounding box
   is not its exact shape.
   For differential pairs, confirm native recognition and effective constraints,
   then check coupled spacing, uncoupled regions, transitions, and intra-pair
   skew. A clean DRC with no applicable pair rules proves none of these. An
   isolated diagnostic rule using `inDiffPair()` can establish recognition;
   deliberately failing measurement probes must never be installed as rules.
   Include a negative control for new rules: a known out-of-limit geometry must
   produce the expected native violation. KiCad can account for out-of-gap
   portions within an uncoupled-length allowance, so verify the interaction of
   gap and uncoupled constraints rather than assuming independent rejection.
7. Before installation, recheck hashes of the source board, project, schematics,
   and rules, and check for unsaved editor changes. Do not replace files if
   their current state conflicts with the baseline.

### Camera reset acceptance

Keep a feasible passage and an accepted route as two different records.
In a sensor reset trial, using a swept edge missed by the coarse grid brought
the open count to zero in 53.495 s (20.090 s search). The saved file still failed: the
0.4 mm inner-layer supply group split 37 + 3. Retain the source and rejected SHAs,
split contacts and the original contact-to-contact copper path. Compare
candidate terminal leads on the same frozen fields. The 1.144 s comparison
selected a bottom-side lead to the existing FPGA barrel; the accepted route
bypassed the failing inner layer. Neither the failed search nor the comparison is part of
the accepted candidate's save time.

On the serialized replacement, repeat the failing width screen and check all
other pours, earlier pin groups and mounting pairs. If a supply outline was
edited, verify its UUID, net, layer and *all* before/after vertices; for a
byte-exact rollback preserve those original outline bytes as well as fill
deltas. At the source device, verify the two original supply barrels and follow each narrow
feed all the way to wide, root-fed copper. The measured paths were 1.245 mm,
0 mm (already on the wide sheet) and at most 3.653 mm, counting the full
board thickness on the last path. All met this project's 5 mm limit.

From the prepared short proposal, refill/save took 10.390 s; verification
wall time was 22.392 s (CLI 7.836, reload with return checks 5.500, power
topology 14.644, widths 22.388 s). Decision: **32.820 s**. Earlier source-escape
extraction, local geometry and the launch-only refill/check on that source
took 2.601, 0.691 and 23.053 s respectively. Report them as development
measurements. Reload the installed path and compare it with the previous main
board as a final, separate check; here all nine target pad groups joined and
the CLI still reported ten inherited errors and nineteen warnings.

## Accelerating repeated copper checks

Profile an actual native refill and screen before adding JIT dependencies.
Separate the first cold call, repeated proposals in one worker, and the total
batch time. Count native unions; separately time masks, route search, refill,
DRC, and time waiting for a writer lock. Faster screening is not a measured
increase in accepted nets per hour.

- For immutable native eroded islands, call `BuildBBoxCaches()` once and use
  `Contains(pos, -1, 0, True)`. Rebuild caches after any modification. On the
  example 34-rail width audit (KiCad 10.0.4, arm64), 40,930 point queries fell
  from 14.34 to 0.39 seconds; cProfile total 31.57 → 17.58 seconds.
- `native_width_sheets.SheetCache` takes zones and non-via same-layer
  conductors in their original order. It fingerprints integer contours including
  holes, the operand boundaries and which operands require `Unfracture`. Arc
  inputs bypass reuse. Identical inputs reuse one immutable native sheet;
  different inputs run the original `BooleanAdd` sequence. Keep this LRU
  in RAM. Never key a fill on zone UUID, bounding box or area. Do not mutate
  a cached sheet to erode it; make a native copy first.
- In a batch, retain the original board, source contact IDs/positions and
  source sheets for one path **and board SHA**. Refill a fresh candidate for
  every proposal. Cache width groups and polygon witnesses by sheet identity,
  net, layer, threshold and source contact population. Pin the sheet object
  until eviction and clear groups on baseline change. The immutable source
  cache must never be exposed to candidate setup callbacks.
- Run `KICAD_SHEET_UNION=reference` for a serial, uncached control. Compare
  full reports, including group membership, splits and witness paths; use a
  known failing and a succeeding proposal on the same board. In a parallel
  camera-bus example, the second proposal changed only an internal splice. Its
  nine ground/supply width checks required **1 instead of 366** unions and took 11.4 s
  instead of 24.7 s. The *pair* took 37.8 vs 46.8 s; the cold call was slower.
  The single-pass 34-rail audit skipped 414 of 1,198 unions, with a smaller
  timing effect. To benchmark your own board, replay the same two proposals
  with and without [`SheetCache`](../scripts/native_width_sheets.py); compare
  the saved-board reports as well as the native union counts.
- Do not detach distant hole rings and reattach after the union merely because
  their boxes miss the new conductors. A trial of that optimization produced
  a **nonempty native B.Cu XOR** and was discarded. Require a native empty
  symmetric difference for changes to the geometric construction, not just
  unchanged counts or small area. See also [grid preparation](routing.md#profiling-dense-routing-grids).

## Limitations of the bundled scripts

For a coordinated net rename, compare fresh schematic exports by physical-pin
groups using an explicit polarity-preserving map. Prove all other CAD content
is unchanged (for example, by byte-exact inverse substitution), then check
native PCB assignments and schematic parity. Separate any accompanying routing
edit into an independently audited delta; routing-only checks assume stable names.

- `inventory.py`: reports native pad/track/via groups **without filled zones**.
  Reported netclasses are explicit assignments from `.kicad_pro`, not the result
  of full pattern-rule resolution. Via-in-pad detection checks whether the via
  centre lies inside a same-net pad, not overlap of the full annular ring or mask.
  Check moved vias separately for newly introduced overlap.
- `topology_report.py`: detects exact collinear overlaps of straight segments
  and cycles in the endpoint graph. It does not model mid-segment contacts,
  connections through pads or fills, or arcs. An empty report does not prove
  the absence of loops; a detected cycle does not necessarily identify redundant copper.
- `apply_plan.py`: applies explicit conductor deletions, via moves, straight
  traces, through vias, and new single-layer zones with solid pad connections.
  It neither changes the schematic nor verifies electrical validity. Even a
  geometrically valid JSON plan can create a short circuit. New vias receive
  a fixed net assignment (`SetIsFree(True)`); net names of new objects are checked
  after saving. Do not trust contacts with old zone fills before refill: those
  fills have not yet cleared copper around the new vias.
- `audit_delta.py`: checks routing-only changes. It verifies key footprint/pad
  geometry fields, nets, zone outlines, declared conductor changes, and preservation
  of connectivity, including filled islands. Only declared new zones are allowed;
  retained zone outlines must remain unchanged. This is not a complete comparison
  of footprint/zone settings, text, solder mask, paste, 3D models, or schematics.
  Input DRC JSON reports must correspond to the specified PCBs and their rules;
  a filename alone cannot establish the provenance of an external report.
- `power_connectivity.py`: combines native conductor contacts with geometric
   intersection tests for individual filled islands on each layer. It checks DC
   connectivity, not current capacity, thermal performance, neck width, or return-path quality.
   Pad/via lands must be flashed. Drilled lands use inner polygons and drill
   voids use outer polygons, each with 1-nm approximation error, making near-boundary contacts
   conservative at that scale; ambiguous grid fragments need separate review.
  Net-aware copper `PCB_SHAPE` objects are conductors too, including chains
  of touching shapes. Whole `ZONE` objects are excluded from native adjacency
  so disconnected islands cannot become a fictitious bridge. Unassigned
  decorative copper is not silently treated as a supply connection.
  `audit_delta.py` also includes these shapes in non-zone net groups; its
  geometry-preservation checks are still limited as described above.

Run `scripts/test_native_power.py` with KiCad Python to check a polygon
bridge, a cut bridge, a wrong-layer shape, a single zone containing two
disconnected filled islands, and a fill inside an enabled annulus despite a
false native per-layer flag. Controls cover removed lands, drill-only overlap
and a wrong-net via. For an existing switching node, a useful native
negative control is to remove its local copper shape in an unsaved memory
copy, confirm that the inductor becomes disconnected, and restore the shape.
Never install that negative-control copy.

Choose removal controls that cut the intended connection. Removing a segment
inside or immediately adjacent to a pad may leave a valid contact through the
following segment's endcap. Record that bypass explicitly; do not interpret a
surviving pad-land overlap as an unexpected external branch. Removing the full
new escape and then restoring it provides an independent endpoint control.

## Native pad layers and path reference points

For an SMD pad's mounting side, use its parent footprint layer and confirm
`pad.IsOnLayer(layer)`. Some SWIG versions return a misleading default from
`PAD.GetLayer()` even for a Bottom pad. Use the pad layer set for electrical
presence; do not limit pad rendering or clearance checks to outer layers,
because plated-through connector pads also occupy internal copper layers.

When a route directly enters a plated-through pad on an internal layer,
record that layer as the path reference. `signal_path.py` measures track
centreline and explicit PCB-via barrels; it does not automatically add the
connector pad's plated barrel or package/cable delay. Report those omissions
instead of assigning them a zero physical length. Reference-plane sampling
must distinguish that pad's native antipad from an unexpected plane gap.

## Filled-copper width diagnostics

Native zone fills can contain zero-width fracture seams that connect hole
boundaries to the outer outline. Before applying negative `Inflate` to a
**copy** of a filled `SHAPE_POLY_SET`, call `Unfracture()` on that copy.
Otherwise erosion can widen serialization seams into fictitious cuts.
Check that unfracturing preserves the physical area within the chosen
polygon tolerance, and compare against explicit bands of native fill samples.
Unfracture each stored-fill input **before** Boolean union. Do not call
`Unfracture()` again on an already unfractured Boolean result: some native
versions can discard existing holes and create fictitious wide connections.
Check union area and hole geometry against the original inputs; retain raw
diagnostics if a verification implementation needs correction.
After erosion by half a proposed width, shared component membership of
selected contact centres establishes a conservative geometric width screen.
Endpoint clipping can limit that screen; it is not an exact bottleneck,
route-length measurement, current rating, or a method for selecting a route.

Use actual supply contacts as width-screen endpoints. A junction used to
construct a wide polygon may lie inside a foreign via antipad even when the
filled copper safely passes around it. Report missing samples separately from
contacts that exist but belong to different eroded components. Do not lower a
width requirement merely because a construction point was poorly chosen.

When moving a peripheral supply via from a pad to a short escape, distinguish
the moved via centre from the stationary load-pad contact. A pour-only width
screen cannot evaluate the new trace-to-via endpoint. Retain the trunk-layer
via-group screen, compare stationary mounting-layer supply contacts, and check
the load pad and declared neck separately. A return stitch can constrict a
power branch on another layer without causing a DRC error or DC disconnection;
inspect all-layer width changes before accepting its position.

Treat a capacitor supply-via endpoint according to its physical return loop:
verify the opposite ground land, at least the required number of nearby fed
mounting contacts, and actual annular contact to the reference planes used.
A signal-transition proximity threshold is not a capacitor terminal-pitch
constraint. Record the endpoint-specific criterion and measured distances;
do not silently waive a failed general screen.

For remote refill XOR fragments, retain native vertices and locate every
component before interpreting its area. Distance from a single endpoint chord
does not measure the thickness of a bent sliver. A diagnostic erosion of an
unfractured copy can test whether a fragment has any interior beyond an
explicit native-grid-scale tolerance. Record the radius, polygon error and
remaining area; also verify affected conductor groups and reference coverage.
This is numerical change classification, not permission to ignore a physical
neck loss or relax board rules.

A refill can also change boundary tessellation by more than the native grid.
Keep those physical changes distinct from grid slivers. Locate their vertices,
test containment in an explicitly sized original-boundary band, and recheck
affected source-to-load groups, individual islands and previously accepted
width screens. Record the installed-source, refilled-baseline and candidate
comparisons separately; a verified localized rounding change is not a blanket
tolerance for unrelated copper loss.

If an all-zone refill regresses an unrelated copper neck, reject that result.
For a localized conductor edit, a native selected-zone refill can preserve
established unrelated fills, provided every affected zone and fill dependency
is included. Prove that excluded zone outlines do not intersect conservative
edit envelopes, preserve their settings and fills, and run full native DRC on
the resulting board. Record the refill scope and recheck the failed neck;
do not widen a numerical boundary tolerance to conceal a width regression.

## What DRC cannot establish

ERC/DRC do not establish the correctness of the original pinout, FPGA bank
assignments, or power design, nor do they demonstrate timing closure, SI/PI,
thermal performance, or the manufacturability of a particular footprint.
Release requires the full workflow, an up-to-date netlist, component and
fabricator specifications, mechanical verification, and a consistent export set.

For an intermediate result, report the hash, completed connections, regressions,
remaining DRC violation types, native unconnected count, and specific next steps.
If DRC truncates the unconnected-item list, do not present its length as the total count.
