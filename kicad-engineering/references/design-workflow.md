# KiCad schematic and PCB design workflow

A portable guide for engineers and AI agents developing a new design, modifying
an existing schematic, reconstructing a device, or preparing a PCB for release.
Use it alongside project-specific requirements and component documentation.
Select the layer count, assembly processes, fabrication rules, and automation
tools for the task; do not reuse another board's parameters without verification.

## 1. Getting started and preserving project data

1. Review the project structure, instructions, requirements, source material,
   and current stage. Establish the required deliverable: schematic, PCB,
   library, review, or manufacturing package.
2. Locate the authoritative `.kicad_pro`, root schematic, child sheets, PCB,
   library tables, custom rules, and generators. Check the KiCad version and
   availability of dependencies.
3. Before making changes, identify manually edited files and any unsaved work
   in open editors. Preserve a source snapshot before bulk regeneration.
4. After manual CAD edits, the generator and its intermediate model may be
   outdated. Reconcile the changes first; do not rebuild an old project over
   newer manual work.
5. Maintain one clearly identified working project. Keep test schematics,
   intermediate routing candidates, old exports, and archives separate from
   the current deliverable.
   Keep **no more than 5 snapshots beyond the main project**, including baseline,
   candidates and archived/automatic backups. Retire obsolete copies before
   creating another; preserve active inputs and record retained hashes. Prune
   obsolete large results under [the storage policy](tooling.md#snapshot-budget-and-rotation).
   Independently keep **at most 5 external auxiliary workspace roots**, including
   reports, analysis and tools. Consolidate completed stages and update active
   dependencies before opening another root.
6. Record the physical board revision and the factory build history. Start at
   **Rev A** before the first build; the first manufactured board is still A.
   Advance one letter only when the factory physically makes a changed board:
   the first fabricated respin is B. Additional units of the same design keep
   their letter. Track design edits, reviews and regenerated files by SHA256.
   Never derive the board revision from a document number, commit or export count.
7. Work in stages:

   **Requirements and sources → circuit design → connectivity → footprints →
   placement → routing → verification → release.**

8. Record decisions, assumptions, and unresolved questions throughout the work.
   Distinguish schematic readiness, PCB completion, and manufacturing readiness.

## 2. Sources and electrical verification

1. Use manufacturer documentation for the exact component and package. Check
   part-number suffixes, variants, document revisions, and whether package
   drawings show a top or bottom view.
2. When reconstructing a design, recover the pin-by-pin netlist before drawing
   the schematic. Check images alongside text: OCR may lose an inversion mark,
   pin number, junction dot, or component-value notation. Do not treat an old
   draft as a primary source.
3. Account for every physical terminal: power, ground, NC, exposed pad, shield,
   and additional connector contacts. Determine the roles of mechanical and
   electrical pads separately.
4. Do not guess missing connections. An unknown pin function does not mean NC.
   Mark what is confirmed, what is calculated, and what remains to be established.
5. Check power requirements, consumption, tolerances, thermal operating conditions,
   required supporting circuitry, power sequencing, and permitted power-off states.
6. For logic-level compatibility, compare guaranteed VOH/VOL with VIH/VIL at the
   operating supply voltages, temperatures, and loads. Account for configuration
   modes, signal direction, pull resistors, edge rates, and line capacitance;
   matching nominal supply voltages alone is insufficient.
7. Document substitutions: original and replacement components, affected pins
   and nets, changes to supporting circuitry and packages, and the basis for compatibility.

## 3. Symbols, footprints, and libraries

### Matching the physical component

1. Verify the complete mapping: **physical terminal → symbol pin number → PCB
   pad number**. A matching part name and pin count do not establish compatibility.
2. For multi-unit symbols, check all units, common pins, hidden power pins,
   instance structure, and field consistency. Geometry checks must include
   only the placed unit's graphics and graphics shared by all units.
3. Assign electrical pin types according to function; do not change them to
   suppress ERC. Place no-connect markers only on intentionally unused pins.
4. Compare the footprint with the mechanical drawing: pitch, pad dimensions and
   numbers, orientation, holes, thermal pad, solder mask, paste, body outline,
   and courtyard.
5. Check the exact model of each connector, socket, and switch: similar packages
   may differ in mounting features, pin arrangement, or contact arrangement.
   Use 3D models for mechanical verification, not as a pinout source.

### Library configuration and portability

1. Register project libraries in `sym-lib-table` and `fp-lib-table` using
   `${KIPRJMOD}/...` paths. Give local copies a unique project prefix, such as
   `MyBoard_Devices` or `MyBoard_Package_TO_SOT_SMD`.
2. **Do not register a reduced library copy under a standard library's name.**
   A project entry shadows a global library with the same name, exposing only
   the local subset instead of the complete library. This applies to both
   symbols and footprints.
3. Preserve third-party table entries and user assignments. Do not rewrite
   KiCad's global configuration to configure a single project.
4. Distinguish library IDs from file paths. A new alias does not update existing
   assignments or automatically provide a fallback for a standard ID. When
   changing footprint IDs, update the schematic and PCB consistently, then
   verify their correspondence.
5. Select and document a library delivery strategy:
   - standard IDs that require the corresponding KiCad libraries to be installed;
   - project-specific IDs with bundled local libraries;
   - a mixed approach with explicit external dependencies.
6. Embedded symbol and footprint graphics in CAD files do not establish that
   the libraries are available for adding components or applying later updates.
7. Record library provenance, versions, licences, and 3D-model dependencies.
   Check for name conflicts, resolution of all assigned IDs, and access to the
   complete standard libraries. Refresh library lists or reopen the editors
   after changing library tables.
8. Test portability in another directory. If independence from global libraries
   is claimed, test in an environment without them; moving the project on the
   same machine does not establish that independence.

## 4. Readable schematics

1. Connect components within a functional block using actual wires. Use labels
   to identify signals and connect distant blocks while keeping signal flow clear.
2. Group components by function. Place decoupling, dividers, filters, and control
   circuitry near the component they serve. Maintain consistent signal-flow direction.
3. Route wires orthogonally with as few bends as practical. Before replacing a
   long wire with labels, consider whether better component placement would help.
4. Show connections explicitly with junction dots. Avoid ambiguous four-way
   crossings; electrically separate wires must not terminate on another wire or pin.
5. Respect the scope of local, global, and hierarchical labels and power symbols.
   Do not merge separate power domains by assigning identical global names.
6. Use hierarchy when it clarifies the design. For a multi-sheet schematic,
   prefer a block-level top sheet with functional child sheets. Do not split
   a small schematic artificially.
7. Define inter-sheet interfaces with matching sheet pins and hierarchical
   labels. Check names, directions, bus members, and instance paths. Use global
   signal labels deliberately, where global scope is actually required.
8. Keep symbol pins, wire endpoints, label anchors, and sheet pins on compatible
   grids. **1.27 mm (50 mil)** is a typical choice for standard symbols; a fine
   display grid must not create endpoints that appear connected but are not.
   Select the PCB grid separately.
9. Keep fields and annotations clear of symbols, wires, and other text. Leave
   readable spacing; 1.27 mm between text blocks is a practical starting point,
   adjusted for font size and sheet density.
10. When generating schematics, account for actual graphic and text extents,
    orientation, and symbol units. Visually inspect every changed sheet using
    PDF/SVG output and use available checks for grid alignment, overlaps, and
    dangling endpoints. An electrically correct schematic must also be readable.

### Removing an approved functional block

1. Export a fresh native netlist and enumerate the removed physical references,
   exclusive nets, and released pins on retained multi-unit devices. A sheet name
   or placement rectangle alone is not sufficient evidence of ownership.
2. Keep all units of a retained device represented. Place explicit no-connects
   on released pins using the embedded symbol's actual pin endpoints. Preserve
   instance paths and UUIDs when repurposing a sheet as spare I/O documentation.
3. Relocate any shared hierarchical label anchored inside the removed block to
   an existing retained connection. Remove exclusive sheet ports, labels and
   wire branches together; retain shared power, reset and permission networks.
4. Identify PCB deletions by UUID. Remove exclusive conductors and local supply
   drops, but check common-rail branches and filled islands before deleting them.
   Ground stitching may remain useful after the original load is removed.
5. Compare fresh before/after netlists by physical pin membership. Every retained
   group must equal its original group minus explicitly removed pins; released
   pins must become independent NC nets. Check retained BOM fields and native
   PCB pad assignments as well as ERC and schematic-parity DRC deltas.
6. Compare serialized retained CAD objects, refill both boards, then verify
   retained conductor groups, individual islands, mounting returns and relevant
   width screens. Removing obstacles can expand one power pour into another
   pour's former area; connectivity and local copper width still need checking.
7. Install the coordinated schematic/PCB/project/BOM set after a fresh hash and
   editor-state check. Mark old generators and derived exports as historical
   unless they have also been updated to the new functional scope.

## 5. PCB setup and placement

1. Before routing, define board dimensions, mounting features, cutouts,
   connectors, enclosure constraints, assembly requirements, layer count,
   stackup, and the selected fabricator's capabilities.
2. Configure netclasses and rules from electrical and manufacturing requirements:
   clearances, widths, vias, holes, board edges, solder mask, differential pairs,
   impedance, and length constraints. Do not blindly copy numeric rules from
   another board.
3. Transfer components and nets from the verified schematic. After updating the
   PCB, check component inventory, footprint assignments, connections, and
   schematic correspondence, including no-connect pads.
4. Place mechanically fixed parts first, then critical circuits, their supporting
   components, and the remaining parts. Allow access for assembly, adjustment,
   and measurement.
5. Place decoupling capacitors near the supply pins, with short current loops
   and paths to the reference plane. Proximity to the package alone does not
   guarantee effective decoupling.
6. Minimise high-frequency converter loops, switching-node copper area, and
   coupling to sensitive circuits. Route feedback according to the manufacturer's
   recommendations.
7. Check pin 1, polarity, connector orientation, courtyards, component heights,
   thermal paths, and mechanical clearances. Lock components whose positions
   are constrained by the enclosure.

## 6. Routing and reference copper

1. Start with the critical circuits appropriate to the design: clocks, high-speed
   interfaces, differential pairs, sensitive analogue signals, power-switching
   loops, and supply distribution.
2. Select widths and topology based on current, temperature rise, stackup, and
   signal requirements. Assess high-frequency behaviour using rise/fall times,
   not frequency alone.
3. Provide continuous return paths. Do not route fast signals across reference-plane
   gaps; account for return-current transfer at signal-layer transitions.
4. Where necessary, protect reference copper with keepouts that specify separate
   restrictions for tracks, vias, pads, and zone fills. Check the actual copper
   after refill, not just the drawn zone outline.
5. Match lengths and delays only against justified interface constraints. Do not
   add serpentine routing merely to make geometric lengths equal.
6. Check thermal reliefs, narrow necks, islands, pad connections, and current
   capacity at pour connections. Refill zones before the final DRC.
7. When reviewing previously autorouted copper, repeat the normal PCB checks.
   Router status messages, SES import, and the absence of airwires do not replace
   rule and connectivity checks in KiCad.
8. Sampling copper coverage beneath a trace helps identify gaps but does not
   replace impedance analysis, signal-integrity analysis, or measurements when
   the project requires them.

## 7. Automation: CLI, Python, and MCP

### Organising scripts

1. Keep working scripts in `scripts/` and verification outputs separately, for
   example in `checks/`. Keep generated libraries separate from automation source code.
2. Resolve the data root independently of the current working directory. For
   a script located directly in `<project>/scripts/`, use:

   ```python
   from pathlib import Path
   ROOT = Path(__file__).resolve().parent.parent
   ```

3. Document each script's purpose, command, dependencies, inputs, outputs,
   overwritten files, and limitations. Explicitly identify operations that
   remove routing, recreate the outline, change placement, or overwrite project rules.
4. Separate schematic generation, PCB updates, placement, routing, verification,
   and export. A verification script must not silently modify the source project.
5. Structure new scripts with `main()` and `if __name__ == '__main__':` so that
   importing them or viewing help does not modify files. Read unfamiliar scripts
   first: they may have top-level side effects during import or before processing `--help`.
6. Require an explicit mode to reset placement or routing, and validate inputs
   before the first write. Where possible, write to a temporary file and replace
   the working file after verification. Use explicit checks and exceptions for
   mandatory safeguards; Python disables `assert` with `-O`, so assertions must
   not be the sole protection against data loss.
7. Make coordinates, library IDs, component counts, and revisions explicit
   parameters or verifiable preconditions. A fixed-placement script requires
   renewed review after manual component moves; it is not a general-purpose
   board-update mechanism.

### Environment and state preservation

1. Distinguish standard Python, a generator environment such as SKiDL, and the
   KiCad API. Check `pcbnew` availability and API compatibility in the interpreter
   being used; do not assume an arbitrary virtual environment can access it.
2. Record application and library versions. Configure CLI and library paths
   through settings or environment variables. Check available commands and
   options using `kicad-cli --help` and the relevant subcommand's help in the
   installed version.
3. When editing files directly, preserve UUIDs, instance paths, multi-unit symbol
   structure, hierarchical net names, and no-connect designations. Prefer a parser
   or supported API for S-expression transformations; text replacement must not
   damage nesting or strings.
4. Before saving through an API or MCP, check whether the on-disk file has changed
   since loading. If it has, reload the current state and reapply the intended
   changes. Do not bypass stale-state save protection.
5. Inspect the tool's result, not just its success status: confirm that changes
   were saved, footprints and nets were applied, and no objects were skipped.
6. For an operation with a known failure in a particular API, use a verified
   alternative for that version, such as the CLI or editor. Do not generalise
   one KiCad build's limitations to every platform and version without checking.
7. An export that refills zones and saves the PCB is a modifying operation.
   Document that behaviour in the command description and operate on the current
   project state.

## 8. Verification and supporting evidence

1. Run ERC across the complete hierarchy and check annotation, connections,
   interface directions, grid alignment, geometry, and intentional no-connects.
   Passing checks on a test block does not validate the entire schematic.
2. Use `PWR_FLAG` only for a confirmed power source that ERC does not recognise
   automatically. The flag neither supplies power nor repairs the circuit.
3. Export a fresh netlist and compare component inventory, values, footprints,
   pin numbers, groups of electrically connected pins, and no-connects. After
   renaming hierarchy, compare the pin groups themselves, not just net-name strings.
4. Check the PCB after zone refill: DRC, unrouted connections, schematic parity,
   outline, holes, solder mask, silkscreen, and mechanical constraints. A fully
   routed board must have no unrouted connections.
5. Do not hide violations by broadly disabling rules. Scope a local exception
   to the necessary objects and justify it with a drawing, electrical calculation,
   or fabrication capability. Report remaining violations and accepted exceptions.
6. Every report must correspond to the state under review. Record the tool
   version, verification scope, result, and input hashes where appropriate.
   An old JSON report or a generator's geometry manifest does not validate new
   manual CAD edits.
7. Repeat affected checks after changes. If only script paths changed, syntax,
   imports, and path resolution checks are sufficient; do not run a generator
   that overwrites the user's schematic merely to verify those paths.
8. Distinguish independent verification against documentation from comparing
   two exports of the same model. Agreement among the model, schematic, and PCB
   establishes consistency, not correctness of the original data.
9. State separately what was verified by calculation, CAD tools, visual inspection,
   or hardware testing. Do not claim hardware tests were performed on the basis
   of ERC/DRC results.

## 9. Release and handover

1. Identify the main project file, KiCad version, package contents, library setup,
   and current stage: development, verified prototype, or production release.
2. Include current schematics and PCB, libraries and tables, custom `.kicad_dru`
   rules, a complete schematic PDF, change notes, and verification results.
3. Generate manufacturing data from one consistent design state: Gerbers, drill
   files, BOM, and component-placement data as required by the fabricator and
   assembler. Check DNP settings, assembly variants, units, origins, board sides,
   and rotations.
4. Inspect manufacturing layers in a viewer, including the outline, solder mask,
   paste, and plated and non-plated holes. A correct view in the PCB editor does
   not guarantee a correct export set.
5. Keep draft exports separate from released files. Do not accidentally include
   old files in a new archive because they share an output directory. Preserve
   the release manifest and identifier. Check the physical revision on the PCB
   drawing, plotted PDF, archive label and manifest against the same project
   record. An RFQ, order or locally verified package is not evidence of fabrication.
   When fabrication is confirmed, record the revision, factory lot or build date,
   and the hashes of the board and package actually built. Export scripts read
   the revision; they must not advance it.
6. Verify that the delivered project opens and its library dependencies resolve
   in the stated environment. Include reproduction instructions for the scripts
   and external tools used.
7. In the final message, briefly state the result, project path, completed checks,
   and specific unresolved issues. Readiness claims must reflect the stages
   actually completed.
