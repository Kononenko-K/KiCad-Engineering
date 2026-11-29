# Diagnosing a failed route

Choose the next experiment by asking: **what measurement would distinguish the two likely causes?** If a route cuts a supply near a via, try another lead to the *same* hole. If both leads fail, test the barrel alone. If a search finds no route, establish whether a legal passage exists before spending more search time.

## Set up the comparison

- Start from the last accepted board. Record its SHA, the actual endpoint pads and their connected groups, the applicable rules, allowed layers and via technology. Reconcile editor and disk state. Invalidate affected geometry when the board changes.
- Split the connection into **escape A, main run, escape B**. Search ordinary slow controls together where useful. For controlled-impedance signals and critical clocks, use these checks to choose a *manual* topology. Plan power as broad copper with short necks.
- Extract the window once, with a halo for clearance calculations. Keep fixed conductors, holes, keepouts and reserved tuning space distinct from pour copper that may change shape if it retains its function. Run offline geometry checks and compiled searches on the same frozen input.

## No path found

| Observation | Discriminating test | Next step and evidence of success |
|---|---|---|
| One endpoint has no escape | Find the continuous region reachable by a legal track centreline from the usable pad land. Intersect it with sites that fit the **entire annulus**, through-drill clearances on every layer and a connected return. Include existing vias in the endpoint's group. | Try an edge launch, use an existing barrel to change layers, or stagger the near and far via rows. Require coordinates, a swept lead and an actual return before searching the main run. |
| Both ends have escapes, but the grid separates them | On the closest layer, measure the gap and identify which object's clearance envelope intersects the connecting line. Test the whole line and a short detour against continuous polygons; compare with a finer local grid. | If the passage exists, insert its verified vertices and recheck the swept trace. If a physical obstacle or tuning reserve cuts it, go around its end or change layers. State the window and masks covered by a negative result. |
| Escapes work separately but conflict together | Overlay the leads, annuli and returns. Check whether two pads need the same hole or one lead closes its neighbour's only exit. | Plan the bank together: stagger barrel distances, change exit order or use another signal layer. If an adjacent slow net must move, restore every branch. Require a compatible set of escapes on one board geometry. |
| The search stops despite a shared reachable region | Distinguish budget exhaustion from disconnection. Measure mask preparation and node expansions separately. Check the far-end approach and whether the crop excluded a detour. | Search from verified ports at both ends, refine only the throat, or extend the window toward the detour. Raise the budget only for a demonstrably reachable region. A completed search yields a proposal for refill. |

If removing one constraint opens a passage, record which constraint changed the result. Removing it in a diagnostic mask identifies the blocker; it does not authorize a layout change. For a component move, test **all** pads and nets, the mounting-side courtyard, the full narrow supply length and existing returns. Pin reassignment, interface changes or a different fabrication process require a project decision.

## Route damages copper after refill

1. **Identify what failed.** For a short or clearance violation, name the layer, both object UUIDs and the measured distance. For power loss, name the root, lost contacts and island. For a neck, record the net, layer, width threshold and how the original contact group splits when the sheet is eroded by half that width. For a reference gap, measure its length outside the signal's own aperture. For a lost return, identify the signal or mounting contact that lost its nearby path to ground. Total copper area and airwire count cannot distinguish these cases.
2. **Isolate the cause on the same source.** Refill each escape with its return, then the barrels without the main run, then the run by layer. Bisect long sets of segments until a subset reproduces the original failure. If refill results vary, run a no-edit refill as a control. Retest combinations: two edits that pass separately can cut the last two paths together.
3. **Change the geometry implicated by the test.**
   - **Lead or local track:** keep the working ports and splice between fixed vertices. Protect a continuous path of the required width *between the affected contacts on the failing layer*. Compare another lead to the same hole.
   - **Barrel or antipad:** choose another all-layer drill site or reuse an existing hole. When moving a GND via, check its mounting connection and every nearby transition that depended on it. A separate stitch can preserve those returns while the original via serves the component.
   - **Main run:** move the trunk to a backed internal layer and keep surface escapes local. If power copper must change, restore the broad current path. A thin bridge can restore DC connectivity while still failing the width check.
4. **Repeat the original failing test.** Use the same roots, contacts, layers and thresholds. For a moved contact, compare the same UUID at its actual position on **each** board. Proceed to the full route when the measured failure is gone and neighbouring connections still pass.

## Accept, reject or stop

Accept only a saved, independently reloaded board. The intended group must join, previous groups must remain intact, and every object change must match the declared plan. Require no new CLI DRC violations, lost root-fed contacts, narrowed required sheets, reference gaps, lost mounting returns or new single-via bridges. Bind the reports to the same saved SHA. If a gate fails, retain the evidence and continue from the last accepted board. See [candidate verification](verification.md).

Record each decision as `board SHA and pads -> observation (layer, object, measurement) -> hypothesis -> one discriminating test -> pass criterion -> result and next step`. Report unfamiliar escape development time separately from search, refill, save and saved-board verification. When there is no new testable hypothesis, report the measured blocker and the limits of the search instead of repeating it.

## Worked examples

- **No passage on one layer.** At a BGA FPGA's debug output, another control signal's clearance envelope occupied 0.192 mm of a 0.371 mm chord. Continuous polygons confirmed separation in a 3 × 3 mm window. At a different hole, an inner-layer lead disconnected a supply ball; a component-side lead to the same hole preserved the supply.
- **DC continuity but insufficient width.** A power-good route with a relocated return split an always-on rail's contact group into 21 + 2 at the design's 0.4 mm width screen. Moving the component return closer to its bypass capacitor and giving adjacent signals their own stitch preserved the group. The saved board went from four open signals to three.
- **A grid missed a legal passage.** At the BGA end of a sensor reset line, a 0.09 mm grid put the terminal sets in separate components. On one inner layer their nearest sites were **0.3245 mm apart** and the whole chord had clearance and reference coverage. A 0.015 mm search in a 3 × 3 mm patch recovered a swept path. The chord length is not the available track width. On a second inner layer, copper and drill clearances blocked 0.7763 mm of the candidate chord; its endpoints were in different continuous polygons. Only the first layer warranted a routing trial.
- **Change the approach that cuts the supply.** The first-layer trial connected the reset pins but split a 40-contact supply group into **37 + 3** at 0.4 mm. On the original width-eroded copper, the path between fragments crossed the final lead, not the signal holes. Keeping the source escape and the FPGA barrel fixed isolated that variable. A 10.591 mm bottom-side lead from the third trunk transition produced a 39.835 mm route. After refill the pads joined, the 40 contacts stayed together, and checks on returns and other rails passed. The accepted route did **not** use the earlier chord. See the [saved-board checks and timings](verification.md#camera-reset-acceptance).
