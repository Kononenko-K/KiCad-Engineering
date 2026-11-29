# Project profile

- Authoritative `.kicad_pro`, root schematic, and PCB:
- KiCad version, available backend, and CLI/Python paths:
- Source of truth, date of manual edits, and source SHA256 hashes:
- Current storage location for snapshots, candidates, and reports (project policy):
- Snapshot registry and roles/hashes; maximum 5 beyond main, including archives/autobackups:
- External auxiliary workspace registry and roles; maximum 5 roots, including reports/tools:
- Slot to retire before the next candidate; protected active analysis dependencies:
- Fabricator, production quantity, board thickness, stackup, and confirmation document:
- Layer assignments and reference planes; layers prohibited for signal routing:
- Minimum trace width, clearance, hole-to-copper clearance, and board-edge clearance; working widths and spacings:
- Via types, diameter/drill size, fill/cap requirements, and via-in-pad policy:
- Interfaces, data rates/edge rates, impedance model, and timing/package constraints:
- Supply rails and currents, power-copper neck limits, decoupling, and return-via requirements:
- Fixed mechanical features and placement; prohibited ECOs:
- Baseline DRC, native unconnected count, and known exceptions:
- Confirmed facts / calculated values / unresolved questions:

Do not replace unknown timing constraints with an invented length target in millimetres.
