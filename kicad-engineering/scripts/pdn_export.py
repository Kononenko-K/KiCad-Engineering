"""Read-only native copper/land/barrel export for multilayer DC diagnostics.

KiCad Python; no refill/save. Filled polygons are unfractured before export.
Pads/vias must flash on the layer. Drill voids are exported independently.
Roots JSON maps net names to physical reference.pin identifiers.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from si_cross_section import parse_stack


def extract(board, text, roots):
    import pcbnew as p
    from power_connectivity import net_conductors, uid
    layers = [dict(name=s['name'], thickness_mm=s['z1_mm']-s['z0_mm'],
                   z_mm=(s['z0_mm']+s['z1_mm'])/2)
              for s in parse_stack(text) if s['copper']]
    ids = {p.LayerName(l): l for l in board.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    xy = lambda v: [p.ToMM(v.x), p.ToMM(v.y)]

    unfracture_audit = []
    def polygons(poly, unfracture=False):
        poly = p.SHAPE_POLY_SET(poly)
        area = poly.Area()/1e12
        if unfracture:
            poly.Unfracture()
        if unfracture:
            perimeter = sum(math.dist(xy(poly.Outline(i).CPoint(j)),xy(poly.Outline(i).CPoint((j+1)%poly.Outline(i).PointCount())))
                            for i in range(poly.OutlineCount()) for j in range(poly.Outline(i).PointCount()))
            bound = max(1e-8, perimeter*2e-6)
            delta = poly.Area()/1e12-area
            unfracture_audit.append(dict(before_mm2=area,delta_mm2=delta,native_grid_area_bound_mm2=bound))
            if abs(delta)>bound:
                raise RuntimeError('Unfracture area change exceeds 2-nm boundary-area bound')
        def ring(r):
            return [xy(r.CPoint(j)) for j in range(r.PointCount())]
        return [dict(outer=ring(poly.Outline(i)), holes=[ring(poly.Hole(i,j))
                     for j in range(poly.HoleCount(i))]) for i in range(poly.OutlineCount())]

    allitems = list(board.GetTracks()) + [q for f in board.GetFootprints() for q in f.Pads()]
    holes = []
    for item in allitems:
        if not isinstance(item, (p.PAD, p.PCB_VIA)):
            continue
        hole = item.GetEffectiveHoleShape()
        if not hole or hole.GetWidth() <= 0:
            continue
        poly = p.SHAPE_POLY_SET()
        hole.TransformToPolygon(poly, 1, p.ERROR_OUTSIDE)
        holes.append(dict(uuid=uid(item), polygons=polygons(poly),
                          layers=[s['name'] for s in layers if isinstance(item,p.PAD) or item.IsOnLayer(ids[s['name']])]))
    rails = []
    for net, root in roots.items():
        items = net_conductors(board, net)
        rows = []
        for item in items:
            row = dict(uuid=uid(item), kind=item.GetClass(), xy_mm=xy(item.GetPosition()), lands={})
            if isinstance(item, p.PAD):
                f = item.GetParentFootprint()
                row.update(pad=f.GetReference()+'.'+item.GetNumber(), ref=f.GetReference(),
                           value=f.GetValue(), mounting=p.LayerName(f.GetLayer()))
            if isinstance(item, (p.PAD, p.PCB_VIA)):
                if isinstance(item, p.PCB_VIA):
                    drill = item.GetDrillValue()
                    row.update(barrel=True, drill_mm=p.ToMM(drill))
                else:
                    drill = item.GetDrillSize()
                    row.update(barrel=bool(drill.x and item.GetAttribute()==p.PAD_ATTRIB_PTH),
                               drill_mm=p.ToMM(drill.x), slotted=drill.x != drill.y)
            for s in layers:
                name = s['name']; layer = ids[name]
                if not item.IsOnLayer(layer):
                    continue
                if isinstance(item, (p.PAD, p.PCB_VIA)) and not item.FlashLayer(layer):
                    continue
                poly = p.SHAPE_POLY_SET()
                item.TransformShapeToPolygon(poly, layer, 0, 1, p.ERROR_INSIDE)
                row['lands'][name] = polygons(poly)
            rows.append(row)
        if not any(r.get('pad')==root for r in rows):
            raise ValueError('Root absent or wrong net: '+net+' / '+root)
        fills = []
        for zone in list(board.Zones()) + [z for f in board.GetFootprints() for z in f.Zones()]:
            if zone.GetNetname()!=net or zone.GetIsRuleArea():
                continue
            if not zone.IsFilled():
                raise ValueError('Unfilled zone: '+uid(zone))
            for s in layers:
                if zone.IsOnLayer(ids[s['name']]):
                    fills.append(dict(uuid=uid(zone), layer=s['name'],
                                      polygons=polygons(zone.GetFilledPolysList(ids[s['name']]), True)))
        rails.append(dict(net=net, root=root, items=rows, fills=fills))
        print(net, 'items', len(rows), 'layer fills', len(fills), flush=True)
    return dict(layers=layers, holes=holes, rails=rails, polygon_error_mm=.000001,unfracture_audit=unfracture_audit,
                extraction='Native stored fills, pads, tracks, net-aware shapes; flashed lands and explicit drill voids; no refill')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board', type=Path, required=True)
    ap.add_argument('--roots', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    import wx
    import pcbnew as p
    app = wx.App(False)
    raw = a.board.read_bytes(); digest = hashlib.sha256(raw).hexdigest()
    board = p.LoadBoard(str(a.board)); board.BuildConnectivity()
    result = extract(board, raw.decode(), json.loads(a.roots.read_text()))
    result['board_sha256'] = digest
    if hashlib.sha256(a.board.read_bytes()).hexdigest()!=digest:
        raise RuntimeError('Board changed during read-only extraction')
    a.output.write_text(json.dumps(result, separators=(',', ':'))+'\n')


if __name__=='__main__':
    main()
