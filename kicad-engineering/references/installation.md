# Installation and verification examples

## OpenCode V2

Official format documentation:
<https://opencode.ai/v2/docs/skills>.

Copy the **entire** `kicad-engineering` directory to:
- `.opencode/skills/` in the project for project scope;
- `~/.config/opencode/skills/` for personal global scope.

Project skills are discovered automatically; no separate `opencode.json` is
required. The directory name determines the ID, `kicad-engineering`; the YAML
`name` is the display name. The `description` specifies when the agent should
load the instructions. Users can invoke it explicitly with `@kicad-engineering`;
the skill tool uses the exact ID. Adjacent references, scripts, and templates
are not loaded into context automatically. If IDs conflict, consult the
documentation for source precedence and permissions.

Do not install globally unless the user requests it. OpenCode handles skill
loading and formatting; the Python scripts require the separate KiCad
environment described in `tooling.md`.

## Optional local 3D solver

For an isolated headless openEMS/CSXCAD build, tested macOS dependency setup,
Python verification and runtime pitfalls, read
[openems-setup.md](openems-setup.md). Numerical coupon validation is described in
[quick-analysis.md](quick-analysis.md).

## Self-contained engineering examples

- **Parallel paths.** Routes on different layers connect the same two endpoint
  vias. Connectivity and DRC may be correct, but total trace length does not
  describe the channel. Select the intended path based on topology and reference
  planes, then verify connectivity after removing the duplicate.
- **A severed power pour.** A new signal trace divides a narrow power pour.
  A lower total airwire count does not establish that power connectivity was
  preserved. Compare connected-group membership using individual filled islands,
  then verify the repaired connection.
- **A new via's net assignment.** Before refill, stale copper fills may affect
  automatic net assignment. Set the net explicitly, reload the saved file, and
  run DRC after updating the copper fills.
- **A power bridge.** A new pour reconnects one rail but splits an adjacent power
  pour. Check every affected net after refill. Choosing another layer requires
  inspection of its pads, traces, and actual filled islands; checking only the
  repaired rail is insufficient.
- **A stale source.** The user modifies the board while a candidate is being
  prepared. A SHA256 mismatch must stop installation; reload the manual edits first.

These examples illustrate verification methods, not ready-to-use design
parameters. Define the stackup, via dimensions, fabrication limits, and delay
targets separately in each board's profile. Keep verification results in the
report for the corresponding task.
