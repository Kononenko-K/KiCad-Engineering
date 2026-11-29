# Editable rounded tuning patterns

Use this procedure to add length to a routed, point-to-point **single track** in KiCad PCB Editor. The object to create is a *tuning pattern*: selecting it and pressing `E` must still open **Tuning Pattern Properties** after a save and reload. Names below are from KiCad 10.0.4 in English.

## Create a pattern, or change an existing one

1. Open a private candidate of the current board with its project rules. Identify the net, physical endpoints, layer, expansion side and required additional delay. Reserve a straight interval with room for both the first and last turns. If vias divide the reserve, leave the straight bridge in place and tune the two windows separately.
2. For a **new** pattern, choose **Tune Length of a Single Track** (`7` by default). Click the routed track at the start of the window, move along the track on the intended side, and click to place the pattern at the end of the window. Exit the tool. Use a length target appropriate to the routed path: the target is not the number of millimetres to add inside the window.
3. For a new **or existing** pattern, select the **Tuning Pattern** object and press `E`. If *Track & Via Properties* opens, cancel and select the pattern rather than a copper member. Set **Corner style → Fillet**, **Radius (r)** in percent, **Spacing (s)** and **Minimum/Maximum amplitude (A)**. Use **Single-sided** if only one side is available. Select dimensions from the actual free space; the spacing setting is not a measured copper clearance.
4. Click **OK** to apply the changes and inspect the rebuilt copper. To explicitly regenerate an existing pattern with its current settings, select only that generator and use **Rebuild Selected Generators** (`pcbnew.Generator.regenerateSelected`) if exposed in your build. Applying a changed setting in `E` also rebuilds the pattern. **Update All Tuning Patterns** would retune unrelated windows.
5. Save, close and reopen the **same candidate file**. Select the same pattern, press `E`, and record the enabled corner style, radius, spacing and amplitude fields. **Cancel** is enough for inspection. To exercise editing, change one setting within the reserved space on the candidate, apply it, save and repeat the check: the generator UUID should stay the same and the copper should reflect the change. Its individual member UUIDs may change.

### Optional scripted start from a straight track

KiCad 10.0.4 exposes `board.Generators()` in SWIG but no public tuning-pattern constructor. The [single-track seed template](../templates/single-track-fillet.sexpr.in) is the length-domain equivalent of starting the tool on a straight window. Use it on a **closed private candidate**. Split the original straight track at the chosen window boundaries; keep its net, layer and width on all pieces. Only the middle piece's UUID goes in `members`. The generator needs a separate new UUID. For an existing pattern, keep its UUID and edit it in the editor instead.

Supply the template's named values from the plan: coordinates and distances in mm, canonical layer, initial side `left` or `right`, radius in percent, `single_sided` as `yes` or `no`, and the intended path target/range. For example, given the middle `track`, a `values` dictionary and the skill directory `skill_dir` (a `Path`):

```python
import json
from string import Template

values['quoted_net'] = json.dumps(track.GetNetname(), ensure_ascii=False)
values['window_track_uuid'] = track.m_Uuid.AsString()
template = (skill_dir / 'templates/single-track-fillet.sexpr.in').read_text()
fragment = Template(template).substitute(values)
```

Place `fragment` as a top-level child of `kicad_pcb` alongside the tracks. This records a seed with **no turns yet**. Open the candidate and rebuild only the selected generator as in step 4, then save and reopen. Bind any mutating IPC action to the private editor's socket, PID, full document path and selected UUID; a board filename alone is insufficient. The read-only check below needs no editor session.

**Small practice board:** connect two pads 30 mm apart with collinear 8 + 14 + 8 mm tracks, 0.20 mm wide. Seed only the 14 mm middle track. With a 38 mm path target (37.9–38.1 mm), single-sided, 0.74 mm spacing, 0.30–1.50 mm amplitude and 75% radius, the tested rebuild produced 16 arcs and **22.000011 mm inside the window**. The straight seed failed `--require-fillet`; the rebuilt pattern passed, and `E` showed the same settings after reopening. This example adds about 8 mm; it does not add 38 mm.

## Check the saved copper

Run with the matching KiCad Python (`pcbnew`, `wx`, `sexpdata`; see [environment](tooling.md#environment)). This prints JSON to stdout. `--net` uses the exact name of the member copper; two windows on one net yield two records. Use `--uuid` instead to follow one generator across edits.

```sh
"$KICAD_PYTHON" -B "$SKILL_DIR/scripts/tuning_patterns.py" \
  --board "$BOARD" --net "$NET" --require-fillet
```

There are three separate checks:

| Evidence | What to check |
|---|---|
| Saved settings | The generator with the intended UUID has `(type tuning_pattern)`, single-track mode and `(rounded yes)`. The script compares the saved settings with KiCad's in-memory `PCB_IO_KICAD_SEXPR.Format` of that loaded generator. |
| Generated copper | Saved member UUIDs, the loaded group's member list and track parent UUIDs agree. The members belong to one net on the generator layer. `--require-fillet` requires at least one owned `PCB_ARC`; free arcs nearby do not count. It also fails on an empty match. Other generator types and tuning modes are listed as skipped. |
| Editability | **On the reopened file**, `E` opens **Tuning Pattern Properties** and the fields in step 5 are editable. The JSON reports disk state and geometry; it cannot exercise this dialog. |

`member_length_mm` sums native `GetLength()` for every member, including the **arc**, not the straight line between its ends. `chord_undercount_mm` is the sum of `arc length − endpoint chord` for the arcs only. `added_to_base_mm` subtracts `straight_base_mm` only when the stored base has two points matching the ends of one connected member chain. Otherwise both base fields are `null`. An endpoint chain alone cannot exclude side contacts between wide turns.

## Check the route around the pattern

- Compare copper outside the window, including entry/exit stubs, layer changes and return vias. If the rebuild renumbered tracks outside the window, prove a one-to-one match of centreline (including arc midpoint), width, net, layer, lock and group state before restoring identities. Do not dismiss a geometry change as UUID churn.
- Check the **full swept copper width**, including rounded caps and arcs, against foreign copper, holes, keepouts and refilled pours. Project it onto the required reference planes and verify that the return vias still contact them. Compare pre/post refill, DRC, opens and native same-net contacts. A short tail can let nonconsecutive end caps touch and bypass a turn despite clean DRC. A nanometre-long tangent stitch with the expected two neighbours is a different case; do not delete it just because it is short.
- Measure PCB delay separately along the unique path between physical pins: sum each layer's actual length times its propagation delay per unit length and add the **traversed** via-barrel sections. If the path is ambiguous, leave its delay `null`. For DDR data, compare each DQ/DM to `(t_DQS_P + t_DQS_N) / 2` **of its own byte**; CA/CK is a separate group. The bundled `signal_path.py` refuses arcs; use an arc-aware path extractor for that measurement. Neither the tuner display nor the pattern sum accounts for package delay or self-coupling between tight turns.

## Decide what needs tuning

- For an AC-coupled differential link, identify the two *physical pins of the same series part* on each leg. Report signed P-minus-N both per PCB section and across the chain: opposite local errors can cancel in the sum. Do not count component, connector, package or cable delay as measured PCB copper. Prefer a short outward correction near the imbalance and remeasure how much of both legs falls outside the common parallel pitch.
- On a source-synchronous parallel input, compare each sampled signal to the clock travelling with it, including qualifiers such as frame/line valid. A sensor's reverse-direction master clock is a different path. A small delay on the forwarded clock can be preferable to rerouting the latest qualifier; check the *signed* earliest and latest arrivals afterward.
- On a bidirectional bus whose PHY supplies the clock, the PHY-to-link external input delay uses **data flight minus clock flight**. For the path clocked at the far-end link and returning to the PHY, use **clock flight plus data flight**. Include unidirectional controls in the appropriate direction. Compare against the actual device's min/max timing before adding any copper. If an offset landing leaves the pin-centre delay unknown, report the axis-based part and the missing term separately.

### PCIe lane-to-lane skew

1. Compare the TX lanes of one link in one group and its RX lanes in another. REFCLK belongs to neither group. For each lane, estimate PCB flight time as `t_lane = (t_P + t_N) / 2`, using complete copper paths between the same endpoint interfaces. For AC-coupled TX, sum the PCB sections on both sides of each capacitor before averaging. Report the fastest and slowest lane IDs and `max(t_lane) − min(t_lane)` per direction. If any lane has an incomplete leg, name it; the spread among the complete lanes is only a lower bound.
2. Compare each spread with the **skew budget allocated to this PCB** for the target rate and form factor. The receiver aligns symbols across lanes (deskew). For example, at 5.0 GT/s, [PCI Express Base Specification 2.0, §4.2.4.10 and Table 4-12](https://pcisig.com/PCIExpress/Specs/Base/_2.0) specifies 8 ns of lane-to-lane skew tolerance **at the receiver**. Transmitter output skew, the boards at both ends, connectors and cable all contribute. If the board allocation is unknown, report the measured PCB contribution and leave full-link compliance open.
3. Leave the routes as drawn when the board spread fits its allocation. If it exceeds the allocation, first look for a shorter route for the slowest lane. If a faster lane must be lengthened, route its P and N together and recheck both intra-pair skew and lane-to-lane spread.

## Worked example: four saved windows

These are measurements from one KiCad 10.0.4 DDR3 board, **not design defaults**. All four reopened dialogs showed **Fillet**, radius **75%**. The two DQ8 windows kept a via field and the straight track between them intact.

| Window | Layer | Spacing / max amplitude (mm) | Owned arcs | Copper in window (mm) | Added to straight base (mm) |
|---|---|---:|---:|---:|---:|
| DQ8a | `In7.Cu` (L8) | 0.50 / 0.68 | 12 | 6.253858 | 3.114304 |
| DQ8b | `In7.Cu` (L8) | 0.56 / 0.85 | 8 | 5.238560 | 2.678834 |
| DQ12 | `In2.Cu` (L3) | 0.73 / 1.78 | 8 | 9.001438 | 5.522472 |
| DQ14 | `In2.Cu` (L3) | 0.56 / 0.69 | 16 | 9.027642 | 4.077894 |

The 99 members include 44 arcs. Replacing those arcs with chords would undercount the copper by **1.484354 mm**. DQ14 illustrates why the comparison baseline matters: its 9.027642 mm of copper replaced a 4.949747 mm **straight base**, but it gained only **1.651317 mm over the previous chamfered route**. Neither difference is the ball-to-ball delay.
