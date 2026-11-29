# Ground stitching: choose, change and verify the pitch

**Give each barrel a purpose.** A close return at a signal layer change, a capacitor mounting return and a grounded fastener ring are functional connections. Inventory them by UUID before editing. General-purpose stitching ties existing ground sheets together. An edge row and a staggered interior field solve different placement problems. None of them substitute for a short return at a high-speed transition or for fabrication copper balancing.

## Plan on the actual filled board

1. Identify the reference net, the layers to be joined, legal via dimensions and process, and the closed board profile. Use the actual annulus on each layer, drill, mask and edge clearance; do not assume every layer called a reference carries the same net. Respect isolation barriers, antenna keepouts, both faces of connectors, fastener hardware and all board- and footprint-owned rule areas.
2. Choose an edge offset and pitch for each usable edge segment. Choose a separate row and column pitch for broad interior fields; a half-column offset on alternate rows gives a staggered lattice. Choose these from the stack, edge spectra, existing returns, available space and drilling cost. A mechanical or coverage pitch alone is not an EMC specification. At corners use the actual routed profile; around a connector, document the interruption rather than forcing a drill into its launch.
3. Sweep each proposed land and bore through the entire stack. Reserve controlled-impedance lanes and tuning envelopes, switching and sensitive nodes, and both outlines and actual copper of supply pours and necks. Require solid copper beyond the annulus on every target sheet. Count existing ground anchors before filling an empty-looking area. Avoid crowded duplicates and accidental single-barrel feeds to an isolated sliver.
4. To tighten an installed pattern, verify the original file and explicitly whitelist the dedicated general-stitch groups and members. Re-phase those rows; preserve coincident UUIDs where possible. Keep all other vias fixed. Record old-only, common and new-only sites separately. Do not superimpose a second independent lattice on the first.

## Measure the saved boards

Freeze a set of legal XY probe sites on the same physical board area for both revisions, independent of the movable stitching. Record the reference frame, units, probe pitch, exclusions and point list. For each probe, measure centre-to-centre XY distance to the closest ground via. Compare the median, P95, maximum and its location. Also measure actual intervals along each edge, distinguishing regular runs from intentional gaps. A sampled maximum describes those sites, not every point on the board.

`scripts/stitch_coverage.py` takes two saved boards and **one** probe file, for example `{"units":"mm","points":[[40,44],[42,44],[44,44]]}`. Use approved points from the project, not this illustrative row:

```sh
"$KICAD_PYTHON" -B "$SKILL_DIR/scripts/stitch_coverage.py" \
  --before "$BEFORE" --after "$AFTER" --net GND --probes "$PROBES"
```

The tool records both PCB hashes and a digest of the common coordinates. It counts through vias assigned to the exact net; it does not count mounting pads, qualify a site, verify annular contact, or predict emissions. On a board with split references or multiple islands, establish membership of the intended sheets before interpreting the nearest-distance comparison.

## Accept the change

**If an edge row is accepted but the centre looks uneven:** freeze the existing row, its group membership and all functional anchors. Define the interior measurement rectangle before choosing new sites; also inspect the geometric core so an improvement near the boundary cannot mask a crowded centre. Subdivide the existing staggered lattice in broad ground fields and fill the remaining legal gaps in descending order of distance to *any* ground via. Pick a minimum new-to-existing centre separation as well as a coverage goal. Keep measurement probes independent of the placement sites (a finer or phase-shifted mesh is useful). Score the exact same legal coordinates on both saved boards; also report the unmasked window, including forbidden regions. A large distance in a supply island is not by itself permission to drill there. Use paired maps with identical extent and bins; visibly distinguish excluded ground, existing anchors and additions. The sampled maximum and its XY may differ from the largest distance on the placement grid.

- Set explicit net and free-via status for zone-only stitching. Refill natively and reopen the file. Check the effective via diameter, drill, span, fill/cap and tenting. For each stitch, intersect the *flashed metal outside the bore* with every target plane, verify continuity to the main sheet and the retained ground group. A matching net label or zero opens is insufficient.
- Compare retained conductor UUID/net/geometry, routes, tuning patterns, plane fills, supply islands and necks, and the specific local returns. Check DRC/ERC and unconnected items on the saved revision. Compare PTH commands by coordinate **and diameter** in both directions, account for the common sites and check NPTH. Compare copper plots, mask, paste and profile, not just a drill-count delta.
- Keep a rollback for the previous groups, the verified board hashes, a placement map, and the before/after measurements. If the project maintains copper-density windows, refresh them: flashed functional ground lands contribute area on otherwise empty signal layers.

**Worked example, not a default:** A 12-layer 140 × 110 mm board used tented, filled/capped 0.45/0.20 mm through vias. A 2.5 mm open-edge row and an 8 mm staggered field were tightened to **2.0 mm** and **6.5 mm** respectively, with a **1.5 mm** setback on straight edges and a **3.25 mm** row offset in the field. Its 844 pre-existing functional/other ground vias remained fixed. On the same 976 qualified probes, P95 fell from 5.332 to 4.500 mm and the maximum from 7.211 to 6.000 mm. The 14–32 mm interruptions at connector regions were evaluated separately from the regular edge pitch.
