# Copper balance and thieving

**Decision rule:** add copper when it addresses a measured density problem for the
chosen fabrication process and the extra conductor fits outside electrically and
mechanically protected regions. Blank space on screen is not sufficient evidence.

On etched inner layers, the amount and distribution of remaining copper affect
resin demand and pressed dielectric thickness. Asymmetry across the stack can
contribute to bow or twist. On outer layers, plating-current distribution can also
matter. Copper patterns on a **production panel's rails** are the fabricator's
job. They are distinct from copper left **inside the finished board**: rail fill
alone need not correct a local inner-layer imbalance. Review in-outline CAM
additions against the same electrical rules as additions made in CAD.

## Measure the saved artwork

1. Use a known, saved refill; record the PCB hash, stack order, copper weights
   and board outline. Compute `area(union of copper inside outline) / area of board`.
   Include actual filled polygons (and their holes), tracks, arcs, flashed lands
   and copper graphics. Zone boundaries and the sum of object areas can give
   very different answers. Exclude profile cuts and panel rails. Say whether
   measuring the etched image before drilling or physical copper after drills.
2. Report whole-layer values and a map on one XY grid clipped to the board.
   Compare `Lk` with `L(N+1−k)` in the **same** XY window, in the same view;
   the reflection is in stack depth, not in the artwork. Report differences in
   **percentage points**, the window size and coordinates. A matching mean can
   conceal a near-solid power sheet above bare laminate. Conversely, two sparse
   layers can match locally while both have low residual copper. Use the fab's
   window size/step if known; investigate offset or overlapping windows when
   a feature straddles a grid boundary. Consider asymmetrical copper weights or
   dielectrics with the fabricator; area alone cannot predict warp or impedance.
3. Run the native screen with KiCad Python (tested on 10.0.4):

   ```sh
   "$KICAD_PYTHON" -B "$SKILL_DIR/scripts/copper_density.py" \
       --board "$BOARD" --window-mm 10 > density.json
   ```

   `10` mm is an example window, not a process limit. `tiles[k]` gives the
   top-left window coordinate and in-board area for `layers[i].tile_pct[k]`.
   The tool reads saved zone data, intersects KiCad's unioned polygonal copper
   with `Edge.Cuts`, and neither refills nor saves the board. It does not model
   panel processes or subtract a separate drill file. Check actual Gerbers for
   the layers in question, especially conditional via/pad flashes, plot-specific
   clearances and negative/clear features. Use a fixed physical origin, scale
   and clipping mask across images. If rasterizing, test finer resolution and
   use area-weighted antialiasing with fully opaque copper. Check local windows
   as well as totals: a mirror error can leave the total unchanged.

## Choose the intervention

- Ask the fabricator for the acceptable residual density and local variation
  for **this stack and panel**; establish who supplies the pattern. For example,
  [JLCPCB's inner-layer technical guide](https://jlcpcb.com/help/article/inner-layer-copper-coverage-pcb)
  recommends adding copper to empty areas when a layer's coverage is below 25%,
  subject to electrical performance. Its [general thieving article](https://jlcpcb.com/blog/copper-thieving-pcb-balance)
  gives 40–60% as a rule of thumb. Neither is a universal acceptance band or a
  reason to cut slots in solid reference planes.
- If the problem is pair imbalance, consider the **less dense member at that
  location**. If both are too sparse, consider both and check the result across
  the stack. Size the pattern by how much usable area remains after exclusions.
  Agree feature size, pitch, edge/drill clearances and allowed layers with CAM.
- Reserve controlled-impedance traces **including their side fields**, tuning
  space, breakouts, launches, return-via/antipad fields and reference transitions.
  Side copper changes a non-coplanar line's electric field even if DRC passes;
  derive its setback from the actual stack or re-solve the cross-section.
  Protect functional power islands, necks and mounting contacts, switch nodes,
  inductors, high-impedance/analog nodes, antennas, isolation gaps, mechanical
  features and explicit no-copper regions on all affected layers.
- Small isolated dots or squares are process features, not return paths. Use
  floating copper only in agreed regions and sizes. A GND fill is an **electrical**
  change: connect and verify the actual reference contacts, remove floating
  slivers and inspect effects of any stitching barrels through the stack. Do not
  add a forest of drilled vias to implement a drill-free copper pattern.

## Accept an in-board change

Save a separate candidate, refill, then reload and plot it. Compare the same
global and local density metrics **before/after**; check the Gerber copper delta
is confined to the allowed regions and that the pattern actually survived island
removal. Check the drill files if any via was intended. Run native DRC and compare
original connected groups, reference coverage/return vias, functional power
sheets, necks and their real contacts. Recheck impedance and delay if fields have
changed. Keep the verified routing when the fabricator accepts it as drawn.
