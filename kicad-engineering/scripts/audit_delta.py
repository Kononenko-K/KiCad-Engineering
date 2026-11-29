"""Read-only native KiCad check of a routing-only candidate against a filled baseline.

Run with KiCad Python. --changes may repeat, accepting apply_plan changes.json.
Checks declared track edits, footprint/pad geometry and nets, retained conductor
connectivity (including individual filled zone islands), and DRC regressions.
No ERC, SI, timing, mask/paste or full footprint-library validation is implied.
Both inputs must already be refilled using the same project rules/libraries.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import pcbnew as p
import wx
from inventory import footprint, track, uid, mm
from power_connectivity import audit_power_net, net_conductors


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def groups(b, net):
    conn = b.GetConnectivity()
    items = {uid(q): q for q in net_conductors(b,net)}
    result = []; remaining = set(items)
    while remaining:
        todo = [next(iter(remaining))]; seen = set()
        while todo:
            key = todo.pop()
            if key in seen:
                continue
            seen.add(key); item = items[key]
            todo.extend(uid(x) for x in conn.GetConnectedItems(item)
                        if uid(x) in items and uid(x) not in seen)
        remaining -= seen; result.append(seen)
    return result


def pads(b):
    return {uid(q): dict(ref=f.GetReference(), number=q.GetNumber(), net=q.GetNetname(),
                        xy=mm(q.GetPosition()), size=mm(q.GetSize()), drill=mm(q.GetDrillSize()),
                        angle=q.GetOrientationDegrees(), shape=int(q.GetShape()),
                        layers=list(q.GetLayerSet().Seq()))
            for f in b.GetFootprints() for q in f.Pads()}


def zone_defs(b):
    result = {}
    for z in b.Zones():
        poly = z.Outline(); loops = []
        for i in range(poly.OutlineCount()):
            rings = [poly.Outline(i)] + [poly.Hole(i, j) for j in range(poly.HoleCount(i))]
            loops.append([[mm(r.CPoint(k)) for k in range(r.PointCount())] for r in rings])
        result[uid(z)] = dict(net=z.GetNetname(), layers=list(z.GetLayerSet().Seq()),
                              rule_area=z.GetIsRuleArea(), outlines=loops)
    return result


def drc_key(v):
    return v['type'], v['severity'], v['description'], tuple(sorted(i['uuid'] for i in v['items']))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ['before', 'after', 'before-drc', 'after-drc', 'output']:
        ap.add_argument('--' + name, type=Path, required=True)
    ap.add_argument('--changes', type=Path, action='append', default=[])
    a = ap.parse_args(); app = wx.App(False)
    hashes = {str(x): digest(x) for x in [a.before, a.after]}
    old, new = p.LoadBoard(str(a.before)), p.LoadBoard(str(a.after))
    old.BuildConnectivity(); new.BuildConnectivity()
    errors = []; removed = set(); modified = set(); added = set(); zones_added = set(); expected_nets = {}
    for path in a.changes:
        rec = json.loads(path.read_text()); plan = rec['plan']
        removed.update(plan.get('remove', []))
        modified.update(m['uuid'] for m in plan.get('move', [])); added.update(rec['added'])
        zones_added.update(rec.get('zones_added', []))
        expected_nets.update(rec.get('expected_nets', {}))
    ot = {uid(t): track(t) for t in old.GetTracks()}; nt = {uid(t): track(t) for t in new.GetTracks()}
    if set(ot) - set(nt) != removed - added:
        errors.append('Removed object set differs from declared edits')
    if set(nt) - set(ot) != added - removed:
        errors.append('Added object set differs from declared edits')
    unexpected = [k for k in ot.keys() & nt.keys() if ot[k] != nt[k] and k not in modified]
    if unexpected:
        errors.append('Unexpected track modifications: ' + str(unexpected))
    if {uid(f): footprint(f) for f in old.GetFootprints()} != {uid(f): footprint(f) for f in new.GetFootprints()}:
        errors.append('Footprint placement/identity changed')
    if pads(old) != pads(new):
        errors.append('Pad geometry or net assignments changed')
    oz, nz = zone_defs(old), zone_defs(new)
    if set(nz) - set(oz) != zones_added or oz != {k: v for k, v in nz.items() if k not in zones_added}:
        errors.append('Zone definitions changed')
    actual_nets = {k: v['net'] for k, v in dict(nt, **nz).items()}
    if any(actual_nets.get(k) != n for k, n in expected_nets.items() if k not in removed):
        errors.append('New conductor/zone net differs from plan')
    old_pro, new_pro = a.before.with_suffix('.kicad_pro'), a.after.with_suffix('.kicad_pro')
    if old_pro.exists() and (not new_pro.exists() or old_pro.read_bytes() != new_pro.read_bytes()):
        errors.append('Project rules/settings changed')
    zone_nets = {z.GetNetname() for b in [old, new] for z in b.Zones() if not z.GetIsRuleArea() and z.GetNetname()}
    nets = sorted({q.GetNetname() for f in old.GetFootprints() for q in f.Pads() if q.GetNetname()})
    regressions = []; power = []; checked = 0
    for net in nets:
        if net in zone_nets:
            src = next((f.GetReference(), q.GetNumber()) for f in old.GetFootprints() for q in f.Pads() if q.GetNetname() == net)
            reports = [audit_power_net(b, net, src) for b in [old, new]]
            og, ng = [[set(c['conductors']) for c in r['components']] for r in reports]
            power.append(dict(net=net, before_components=len(og), after_components=len(ng),
                              before_unfed=len(reports[0]['disconnected']), after_unfed=len(reports[1]['disconnected'])))
        else:
            og, ng = groups(old, net), groups(new, net)
        membership = {key: i for i, group in enumerate(ng) for key in group}
        for group in og:
            retained = group - removed
            if not retained:
                continue
            checked += 1
            if any(key not in membership for key in retained) or len({membership[key] for key in retained if key in membership}) > 1:
                regressions.append(dict(net=net, conductors=sorted(retained)))
    if regressions:
        errors.append('Previously connected conductors split: ' + str(len(regressions)))
    od = json.loads(a.before_drc.read_text()); nd = json.loads(a.after_drc.read_text())
    before_drc = Counter(drc_key(v) for v in od['violations']); after_drc = Counter(drc_key(v) for v in nd['violations'])
    new_drc = list((after_drc - before_drc).elements())
    if new_drc:
        errors.append('New or worsened DRC records: ' + str(len(new_drc)))
    for path, h in hashes.items():
        if digest(Path(path)) != h:
            errors.append('Input changed during audit: ' + path)
    report = dict(errors=errors, hashes=hashes, connectivity_groups_checked=checked,
                  regressions=regressions, power=power, new_drc=new_drc,
                  drc_before=dict(Counter(v['type'] for v in od['violations'])),
                  drc_after=dict(Counter(v['type'] for v in nd['violations'])),
                  native_unconnected_before=old.GetConnectivity().GetUnconnectedCount(False),
                  native_unconnected_after=new.GetConnectivity().GetUnconnectedCount(False))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ['power', 'regressions', 'new_drc']}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
