# Tooling and data preservation

## Choosing a backend

Check the available MCP/IPC/CLI/SWIG tools, active board, and dirty state.
When working in an open editor, use the appropriate live backend; editing a
stale disk copy can lose the user's work. An MCP success response does not
establish that changes were saved: reload the result and verify its hash.

Use the location required by the current project storage policy for candidates;
prefer an external directory unless the user requests compact in-project work.
KiCad may archive a project synchronously when switching projects; thousands
of candidates in `checks/` can stall the UI in BackupProject/Archive/zlib.
If this occurs, inspect a stack sample and the project tree's size. Inventory
archives, verify needed backups and their CRCs, and prune obsolete copies under
the budget below. Moving archives does not reduce the snapshot count.

## Snapshot budget and rotation

Keep **at most 5 external auxiliary workspace roots** at any instant, including
analysis, reports, tools, archives and candidate workspaces. This is independent
of the snapshot limit below. Register their paths and roles; reuse existing roots
and consolidate retired stages before creating another. Internal data/history
subdirectories are not separate workspace roots, but all nested CAD states still
consume snapshot slots. Repair active dependencies after relocation and verify
file hashes. Consolidation does not replace pruning obsolete large results.

Keep **at most 5 snapshots in addition to the main project**, at any instant,
across all workspaces. Count source, refilled baseline, candidates, rollback
copies, standalone PCB/schematic copies and compressed/automatic KiCad backups.
An archive containing multiple historical states consumes multiple slots;
identical physical copies also count separately. Independent reference projects,
libraries and synthetic fixtures are not snapshots of the working project.

Before any writer, copy, refill-baseline export or backup, inventory existing
copies and reserve its slot in a project registry (paths, roles, hashes).
At the limit, remove a proven obsolete copy **before** creating the replacement;
never temporarily create a sixth. Reuse an identical source for baseline/rollback
when no mutation is needed. Account for automatic KiCad backups before editor use.
Do not alter global settings for unrelated projects to evade the budget.

Protect the current source, active candidate, necessary rollback and active
analysis dependencies. Check unfamiliar files before removal. Preserve compact
plans, hashes and final reports rather than all rejected CAD states. Log retired
paths and bytes; update active references and mark historical inputs as retired.
Delete obsolete reproducible large exports, solver fields and renders as well;
moving or compressing them indefinitely is not cleanup. Follow the latest project
location decision; for in-project work, keep compact CAD, plans and final reports,
and regenerate heavy intermediates on demand from verified inputs and recorded
commands. Move each CAD state atomically rather than splitting it into two copies.
This policy supersedes older advice
to retain every archive or rejected candidate.

## Environment

Set the paths `KICAD_PYTHON`, `KICAD_CLI`, `SKILL_DIR`, `BOARD`, `BASELINE`, and
`WORK`. Set `WORK` according to the current project storage policy. Native CAD scripts require
`pcbnew` and `wx` from a compatible KiCad build. They use `wx.App(False)`;
headless systems may need a
display server. Installing KiCad does not make its Python modules available
to an arbitrary virtual environment.

`topology_report.py` uses standard Python. `window_map.py` uses a separate
scientific Python environment, while its `window_geometry.py` exporter uses
KiCad Python; see [window-maps.md](window-maps.md) for dependencies, profile
configuration, CLI commands and analytical/native checks. Electrical-analysis
runtimes are described in [quick-analysis.md](quick-analysis.md).

Validated with KiCad 10.0.4 on macOS; check the API and command help before using
another version. In KiCad 10, internal copper layer IDs do not lie in a simple
numeric range between `F_Cu` and `B_Cu`. Use `IsCopperLayer`, the enabled layer
set, and canonical `LayerName` values. SWIG string-map keys may need conversion
with `str()`.

### Saved tuning patterns

`tuning_patterns.py` also needs `sexpdata` (1.0.2 in the tested KiCad Python).
Run against the saved PCB; an unsaved change in an editor will not appear.

```sh
"$KICAD_PYTHON" -B "$SKILL_DIR/scripts/tuning_patterns.py" --board "$BOARD" --require-fillet
```

Add `--uuid "$GENERATOR_UUID"` or `--net "$NET"` for a specific window or net.
Omit `--require-fillet` to inventory chamfers as well. Output is JSON on stdout;
the command exits nonzero for an inconsistent single-track generator, a requested
match that is absent, or an unmet fillet requirement. See the [editor procedure
and report fields](tuning-patterns.md) for the separate `E` check and length definitions.

## Commands

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/inventory.py" \
  --board "$BOARD" --baseline "$BASELINE" --output "$WORK/inventory"

python3 "$SKILL_DIR/scripts/topology_report.py" \
  --geometry "$WORK/inventory/geometry.json" --output "$WORK/topology.json"

"$KICAD_PYTHON" "$SKILL_DIR/scripts/apply_plan.py" \
  --board "$BOARD" --plan "$WORK/plan.json" --output "$WORK/candidate" \
  --resource fp-lib-table --resource lib
```

Repeat `--resource` for the library files/directories actually used within the
source directory. The names `lib` and `fp-lib-table` are examples, not a mandatory
project layout. Resolve external library dependencies separately in the isolated
copy. The output directory must not already exist and must be outside the source
directory. The plan specifies full net names, canonical layers (`F.Cu`, `In2.Cu`,
etc.), dimensions in millimetres, and the source SHA256. It contains no routing
algorithm. See `../templates/edit-plan.json` for the JSON structure.

First inspect `kicad-cli pcb drc --help` for the installed version. For the
validated version, refill zones on the **candidate** with:

```sh
"$KICAD_CLI" pcb drc --refill-zones --save-board --all-track-errors \
  --format json -o "$WORK/after-drc.json" "$WORK/candidate/board.kicad_pcb"
```

Replace `board.kicad_pcb` with the actual board filename. Generate baseline DRC
results the same way on a separate copy. `--save-board` modifies the PCB; do not
run it on the working source without first establishing its current state.
The CLI may return zero despite violations, so inspect the JSON report.
`SaveBoard` sometimes rewrites the adjacent `.kicad_pro`; the bundled writer
preserves its bytes, but settings must also be compared after CLI operations.

Explicitly fix the net assignment of new stitching and power vias before saving.
In the validated build, a via eligible for automatic net reassignment could
inherit a net from stale fills or neighbouring copper. The writer uses
`SetIsFree(True)` and reloads the saved file to verify every new object's net
name. It uses `SetNet` for zones. This safeguard **does not replace** short-circuit
checks after refill.

For a short power bridge between pours, explicitly define `zones` with:
`net`, `layer`, `points`, `clearance`, `min_thickness`, and `priority`.
These are new single-layer zones with solid pad connections; neither shape nor
layer is selected automatically. The outline must enclose via annular rings
with margin. After refill, verify continuity, current-carrying capacity, and
preservation of neighbouring copper.

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/audit_delta.py" \
  --before "$BASELINE" --after "$WORK/candidate/board.kicad_pcb" \
  --before-drc "$WORK/before-drc.json" --after-drc "$WORK/after-drc.json" \
  --changes "$WORK/candidate/changes.json" --output "$WORK/audit.json"
```

For sequential editing stages, supply every stage's `--changes` file. Large
GND planes can make the island audit slow; allow sufficient execution time or
run it in the background and wait for completion. The script exits with a
nonzero status on regression. Importing the bundled scripts does not automatically
run DRC, render the board, or save files.

## Installing a verified candidate

None of the bundled scripts installs a candidate into the source project.
After a successful audit and visual review, compare source CAD hashes with
the snapshot and recheck GUI/MCP state. Stage the verified file beside the
destination and replace the PCB atomically; record the verified SHA256 and
installation log. Replace schematics, project settings, or libraries only when
the task actually changed them and they have been verified separately.
