"""Apply explicitly planned track edits to an isolated KiCad candidate.

KiCad Python (pcbnew, wx). No pathfinding. JSON plan: source_sha256,
remove UUIDs, move [{uuid, xy}], routes [{net, layer, width, points}],
vias [{net, xy, diameter, drill}] (through vias only), and
zones [{net, layer, points, clearance, min_thickness, priority}] (solid connection).
Layers use canonical KiCad names, dimensions mm. Creates a NEW output directory
outside the source project, copying PCB/pro/dru. Never installs the candidate.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--resource', action='append', default=[],
                    help='Relative source resource to copy, e.g. fp-lib-table or lib')
    a = ap.parse_args()
    source, out = a.board.resolve(), a.output.resolve()
    plan = json.loads(a.plan.read_text())
    if source.parent == out or source.parent in out.parents:
        raise ValueError('Output must be outside the source project directory')
    if out.exists():
        raise ValueError('Output directory must not exist')
    if digest(source) != plan['source_sha256']:
        raise ValueError('Source changed: re-read and re-plan')
    resources = []
    for name in a.resource:
        f = (source.parent / name).resolve()
        if source.parent not in f.parents or not f.exists():
            raise ValueError('Resource must exist inside source directory')
        resources.append((f, out / f.relative_to(source.parent)))
    import pcbnew as p
    import wx
    app = wx.App(False)
    b = p.LoadBoard(str(source))
    items = {t.m_Uuid.AsString(): t for t in b.GetTracks()}
    remove = plan.get('remove', [])
    moves = plan.get('move', [])
    ids = remove + [m['uuid'] for m in moves]
    if len(ids) != len(set(ids)) or set(ids) - items.keys():
        raise ValueError('Duplicate or unknown edit UUID')
    layers = {p.LayerName(l): l for l in b.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    nets = {str(k): v for k, v in b.GetNetsByName().items()}
    def point(xy):
        return p.VECTOR2I(p.FromMM(xy[0]), p.FromMM(xy[1]))
    for route in plan.get('routes', []):
        if route['net'] not in nets or route['layer'] not in layers:
            raise ValueError('Unknown net or disabled copper layer')
        if route['width'] <= 0 or len(route['points']) < 2:
            raise ValueError('Invalid route')
        for start, end in zip(route['points'], route['points'][1:]):
            if start == end:
                raise ValueError('Zero length segment')
    for m in moves:
        if not isinstance(items[m['uuid']], p.PCB_VIA):
            raise ValueError('move supports vias only; attached tracks need explicit edits')
    for v in plan.get('vias', []):
        if v['net'] not in nets or not 0 < v['drill'] < v['diameter']:
            raise ValueError('Invalid through via')
    for z in plan.get('zones', []):
        if z['net'] not in nets or z['layer'] not in layers or len(z['points']) < 3:
            raise ValueError('Invalid zone')
        if z['clearance'] <= 0 or z['min_thickness'] <= 0 or z['priority'] < 0:
            raise ValueError('Invalid zone settings')
    for key in remove:
        b.Remove(items[key])
    for m in moves:
        items[m['uuid']].SetPosition(point(m['xy']))
    added = []
    zones_added = []
    expected_nets = {}
    for spec in plan.get('zones', []):
        z = p.ZONE(b); z.SetNet(b.FindNet(spec['net']))
        z.SetLayer(layers[spec['layer']]); z.SetAssignedPriority(spec['priority'])
        z.SetLocalClearance(p.FromMM(spec['clearance']))
        z.SetMinThickness(p.FromMM(spec['min_thickness']))
        z.SetPadConnection(p.ZONE_CONNECTION_FULL)
        poly = z.Outline(); poly.NewOutline()
        for xy in spec['points']:
            pt = point(xy); poly.Append(pt.x, pt.y)
        b.Add(z); zones_added.append(z.m_Uuid.AsString())
        expected_nets[z.m_Uuid.AsString()] = spec['net']
    for spec in plan.get('vias', []):
        v = p.PCB_VIA(b)
        v.SetPosition(point(spec['xy']))
        v.SetWidth(p.FromMM(spec['diameter'])); v.SetDrill(p.FromMM(spec['drill']))
        v.SetViaType(p.VIATYPE_THROUGH); v.SetLayerPair(p.F_Cu, p.B_Cu)
        # Explicitly assigned stitching/power vias must not inherit another net
        # from stale filled copper during SaveBoard, before the CLI refill.
        v.SetIsFree(True)
        v.SetNet(b.FindNet(spec['net'])); b.Add(v)
        added.append(v.m_Uuid.AsString())
        expected_nets[v.m_Uuid.AsString()] = spec['net']
    for route in plan.get('routes', []):
        for start, end in zip(route['points'], route['points'][1:]):
            t = p.PCB_TRACK(b)
            t.SetStart(point(start)); t.SetEnd(point(end))
            t.SetWidth(p.FromMM(route['width'])); t.SetLayer(layers[route['layer']])
            t.SetNet(b.FindNet(route['net'])); b.Add(t)
            added.append(t.m_Uuid.AsString())
            expected_nets[t.m_Uuid.AsString()] = route['net']
    if digest(source) != plan['source_sha256']:
        raise ValueError('Source changed during operation')
    out.mkdir(parents=True)
    for src, dst in resources:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    for suffix in ['.kicad_pcb', '.kicad_pro', '.kicad_dru']:
        f = source.with_suffix(suffix)
        if f.exists():
            shutil.copy2(f, out / f.name)
    dest = out / source.name
    pro = dest.with_suffix('.kicad_pro')
    pro_bytes = pro.read_bytes() if pro.exists() else None
    if not p.SaveBoard(str(dest), b):
        raise RuntimeError('SaveBoard failed')
    if pro_bytes is not None:
        pro.write_bytes(pro_bytes)
    elif pro.exists():
        pro.unlink()
    saved = p.LoadBoard(str(dest))
    actual = {item.m_Uuid.AsString(): item.GetNetname() for item in list(saved.GetTracks()) + list(saved.Zones())}
    if any(actual.get(key) != name for key, name in expected_nets.items()):
        raise RuntimeError('Saved object net differs from explicit plan; reject candidate')
    record = dict(plan=plan, added=added, zones_added=zones_added, expected_nets=expected_nets,
                  candidate_sha256=digest(dest))
    (out / 'changes.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(dict(removed=len(remove), moved=len(moves), added=len(added), candidate=str(dest))))


if __name__ == '__main__':
    main()
