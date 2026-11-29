# Routing increment plan

## Baseline
- PCB hash and design-rule revision:
- Signal group, actual pads, and existing connected components of the connectivity graph:
- User-created objects to preserve:
- Snapshot count (maximum 5 beyond main, including archives); slot reserved before copying:
- External auxiliary workspace count (maximum 5 roots); reuse/rotation and dependency updates:

## Topology
- Most constrained pin, signal order, and routing sequence:
- Endpoint escapes, primary signal layer, reference planes, and shared corridor:
- Alternatives considered and rationale for the selected approach:
- Tuning space: shorter traces, expansion side, available width, and access:
- Effects on unrouted interfaces, power distribution, and return-path copper:
- Signal and return vias; rationale for any local ECO:

## Optional corridor-window evidence
- Map source hash/rules, layer, and trace/pair/group or all-layer via profile:
- Copper envelope, effective clearances, polygon error, and sampling pitch:
- Bottleneck capacity, reference coverage, power overlays, and tuning reservations:
- Analytical/native checks and limitations of the map:

## Explicit edits
- UUIDs of duplicates or remnants to remove; evidence supporting the retained path:
- Via moves, coordinates, and attached traces:
- New traces (net, layer, width, points) and new vias:

## Results
- Candidate SHA256; before/after DRC, new violations, and resolved violations:
- Preservation of placement and pad-to-net assignments:
- Before/after connectivity and power connectivity after zone refill:
- Layer-by-layer visual review; reference-plane and return-path checks:
- Timing status and unresolved issues:
- Installation record, final SHA256, and next routing increment:
- Retained snapshot paths/hashes and obsolete CAD/large artifacts retired:
