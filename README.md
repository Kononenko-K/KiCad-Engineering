# KiCad Engineering

A skill for AI agents that design schematics and **route PCBs in KiCad**. For critical signals, the agent chooses how to escape the pads, keep a differential pair coupled and give its return current a path through each layer change. It then lays down the traces. For less critical nets, such as enables and status lines, it can use a [native C++17 A\* search](kicad-engineering/references/routing.md#compiled-multilayer-search) within the allowed layers and clearances.

The agent can start new routes or extend a hand-routed layout. It refills the copper and checks connectivity and design rules on the saved board. The studies below show what it can learn from that copper.

[![KiCad Engineering — a studio render of the assembled board, viewed from the USB connector edge](showcase/images/cover.png)](showcase/images/assembly-studio.jpg)

[Full board · 3840 × 2400](showcase/images/assembly-studio.jpg) · [Edge connector close-up · 2880 × 1800](showcase/images/assembly-detail.jpg)

[Explore the skill](kicad-engineering/SKILL.md) · [Installation](kicad-engineering/references/installation.md) · [Signal integrity examples](#04--signal-integrity) · [How to read the figures](showcase/README.md)

## 01 · Power distribution

Every memory power pad was connected, yet the source vias fed almost no net current into the bottom pour. Reshaping that copper reduced the worst modeled pad drop from **3.228 mV to 1.247 mV** under the same 1 A load. Color shows current density on the same scale in both views.

![Bottom-layer current density before and after reshaping the pour. The source-via cluster, marked A in both views, now feeds the bottom layer.](showcase/images/memory-rail.png)

## 02 · Camera connector escape

Can another differential pair pass between two contacts on a camera connector? The opening is **0.170 mm**; the traces, their spacing and the side clearances need **0.673 mm**. The Voronoi ridges show where there is room to route around the row.

![Five camera connector lands. Gold is existing copper; mint lines trace the middle of the space available to a pair.](showcase/images/camera-connector.png)

## 03 · Signal flight time

Two signals on a parallel camera interface travel from connector to FPGA. The pixel clock uses more via barrel; line-valid travels farther in plane. For simultaneous launches, the estimated **board delay is 5.245 ps longer for line-valid**. The estimate ends at the receiver pads.

![Two saved copper paths in the same projection. Estimated flight times are 485.6 ps for the pixel clock and 490.8 ps for line-valid.](showcase/images/path-delay.png)

## 04 · Signal integrity

**What changes if the copper stays the same but the solder mask changes?** These cross-sections show the electric field around a differential pair. Adding the modeled mask changes the calculated differential impedance from **98.6 Ω to 90.7 Ω**. Both views use the same 1 V excitation and color scale.

![Two quasi-static electric-field maps, bare copper on the left and a solder-mask profile on the right. Color shows field strength in V/mm; white contours join points of equal potential.](showcase/images/electric-field.png)

A via transition needs a 3D model. The skill uses **openEMS** to solve Maxwell’s equations in the time domain on a local four-port test structure. In this example, doubling the simulation window from 2 to 4 ns changed the port response by less than the chosen tolerance through **3 GHz**. The **5 GHz** band exceeded it.

![Maximum change in the four-port S-parameters when the simulation window doubles. The 1 and 3 GHz bands meet the 0.002 time-window tolerance; the 5 GHz band exceeds it.](showcase/images/via-response.png)

[Cross-section solver](kicad-engineering/references/quick-analysis.md#supported-section-physics) · [Four-port via model](kicad-engineering/references/quick-analysis.md#experimental-cached-four-port-via-coupon)

<a name="04--fabrication-notes"></a>

## 05 · Fabrication notes

The original KiCad drawing puts the board outline, layer stack and all twelve fabrication notes on one sheet. Zoom the image to read them in place.

![Original fabrication drawing in a frame, with the full board profile, stackup table and all three columns of notes.](showcase/images/fabrication.png)

## Inside the skill

| Engineering question | Where to look |
| --- | --- |
| How do I route a critical interface and leave room to tune it? | [Routing topology](kicad-engineering/references/routing.md) · [Editable tuning patterns](kicad-engineering/references/tuning-patterns.md) |
| How do I route a batch of slow control nets? | [C++ A\* engine](kicad-engineering/scripts/native_astar/) · [Allowlist and multilayer search](kicad-engineering/references/routing.md#compiled-multilayer-search) |
| Does a new return via land on the ground planes it should? | [Ground stitching](kicad-engineering/references/ground-stitching.md) |
| How do I check what changed after a routing pass? | [Saved-board verification](kicad-engineering/references/verification.md) · [Multilayer DC analysis](kicad-engineering/references/multilayer-pdn.md) |

To use the skill with OpenCode, copy [**`kicad-engineering/`**](kicad-engineering/) into your project's `.opencode/skills/` directory.

## License

The [MIT License](LICENSE) covers the skill instructions, code, templates, documentation, and original [showcase images](showcase/images/), including the board renders and the published image of the fabrication drawing. The installable skill includes a [copy of the license](kicad-engineering/LICENSE).
