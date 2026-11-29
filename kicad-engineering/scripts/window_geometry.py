"""Read-only KiCad copper/holes/fills export for routing-window maps.

Run with KiCad Python (pcbnew + wx). Never refills or saves a board.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(board_path, bounds, context_mm=2., polygon_error_mm=.001,
           allow_missing_outline=False):
    import pcbnew as p
    if len(bounds)!=4 or not all(math.isfinite(v) for v in bounds):
        raise ValueError('Box must contain four finite coordinates')
    x0,y0,x1,y1=bounds
    if x1<=x0 or y1<=y0:raise ValueError('Box must be xmin ymin xmax ymax')
    if not math.isfinite(context_mm) or context_mm<=0:raise ValueError('Context must be positive')
    if not math.isfinite(polygon_error_mm) or polygon_error_mm<.000001:
        raise ValueError('Polygon error must be at least one native nanometre')
    board_path=Path(board_path).resolve()
    sources=[board_path]+[q for q in [board_path.with_suffix('.kicad_pro'),
                                     board_path.with_suffix('.kicad_dru')] if q.exists()]
    hashes={str(q):digest(q) for q in sources}
    board=p.LoadBoard(str(board_path))
    if board is None:raise ValueError('Cannot load board')
    layers={p.LayerName(l):l for l in board.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    error=round(polygon_error_mm*1e6)
    clip=p.SHAPE_POLY_SET();clip.NewOutline()
    crop=[x0-context_mm,y0-context_mm,x1+context_mm,y1+context_mm]
    for x,y in [(crop[0],crop[1]),(crop[2],crop[1]),(crop[2],crop[3]),(crop[0],crop[3])]:
        clip.Append(round(x*1e6),round(y*1e6))

    def xy(q):return [p.ToMM(q.x),p.ToMM(q.y)]

    def rings(poly, clipped=True):
        poly=p.SHAPE_POLY_SET(poly)
        if clipped:poly.BooleanIntersection(clip)
        result=[]
        for i in range(poly.OutlineCount()):
            def points(r):return [xy(r.CPoint(j)) for j in range(r.PointCount())]
            result.append(dict(outer=points(poly.COutline(i)),
                               holes=[points(poly.CHole(i,j)) for j in range(poly.HoleCount(i))]))
        return result

    def overlaps(item):
        q=item.GetBoundingBox()
        return not(p.ToMM(q.GetRight())<crop[0] or p.ToMM(q.GetLeft())>crop[2] or
                   p.ToMM(q.GetBottom())<crop[1] or p.ToMM(q.GetTop())>crop[3])

    solids=[];holes=[];pads=[];fills=[];keepouts=[]
    for item in list(board.GetTracks())+list(board.GetPads()):
        uid=item.m_Uuid.AsString()
        kind='via' if isinstance(item,p.PCB_VIA) else 'pad' if isinstance(item,p.PAD) else 'track'
        active=[name for name,l in layers.items() if item.IsOnLayer(l)]
        # Export holes independently of copper bounds (offset/slotted/NPTH pads).
        if kind in ['pad','via']:
            drilled=(item.GetDrillValue()>0 if kind=='via' else
                     min(item.GetDrillSize().x,item.GetDrillSize().y)>0)
            if drilled:
                poly=p.SHAPE_POLY_SET()
                item.GetEffectiveHoleShape().TransformToPolygon(poly,error,p.ERROR_OUTSIDE)
                shapes=rings(poly)
                # Pad drills pass through the board even if their copper/mask
                # layer set is restricted. Via drills follow the via span.
                if shapes:holes.append(dict(uuid=uid,kind=kind,
                    layers=list(layers) if kind=='pad' else active,polygons=shapes))
        if not overlaps(item):continue
        if kind=='pad':
            pads.append(dict(uuid=uid,ref=item.GetParentFootprint().GetReference(),
                             number=item.GetNumber(),net=item.GetNetname(),
                             xy_mm=xy(item.GetPosition()),layers=active))
        for name in active:
            # NPTH pads carry a drill, not the fictitious copper of their pad shape.
            if kind=='pad' and item.GetAttribute()==p.PAD_ATTRIB_NPTH:continue
            poly=p.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(poly,layers[name],0,error,p.ERROR_OUTSIDE)
            shapes=rings(poly)
            if shapes:solids.append(dict(uuid=uid,kind=kind,net=item.GetNetname(),
                                         layer=name,polygons=shapes))
    graphics=list(board.GetDrawings())
    for footprint in board.GetFootprints():
        graphics.extend(list(footprint.GraphicalItems()))
        graphics.extend(field for field in footprint.GetFields() if field.IsVisible())
    seen=set()
    for item in graphics:
        uid=item.m_Uuid.AsString()
        if uid in seen:continue
        seen.add(uid)
        if not overlaps(item):continue
        for name,layer in layers.items():
            if not item.IsOnLayer(layer):continue
            if not hasattr(item,'TransformShapeToPolygon'):
                raise ValueError('Unsupported copper graphic: '+item.m_Uuid.AsString())
            poly=p.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(poly,layer,0,error,p.ERROR_OUTSIDE)
            shapes=rings(poly)
            if shapes:solids.append(dict(uuid=item.m_Uuid.AsString(),kind='graphic',
                net=item.GetNetname() if hasattr(item,'GetNetname') else '',layer=name,polygons=shapes))
    zones=list(board.Zones())
    for footprint in board.GetFootprints():zones.extend(list(footprint.Zones()))
    seen=set()
    for zone in zones:
        uid=zone.m_Uuid.AsString()
        if uid in seen:continue
        seen.add(uid)
        if not overlaps(zone):continue
        for name,layer in layers.items():
            if not zone.IsOnLayer(layer):continue
            if zone.GetIsRuleArea():
                shapes=rings(zone.Outline())
                if shapes:keepouts.append(dict(layer=name,tracks=zone.GetDoNotAllowTracks(),
                                               vias=zone.GetDoNotAllowVias(),polygons=shapes))
            else:
                if not zone.IsFilled():raise ValueError('Unfilled zone; refill an external copy before export')
                shapes=rings(zone.GetFilledPolysList(layer))
                if shapes:fills.append(dict(uuid=zone.m_Uuid.AsString(),layer=name,
                                           net=zone.GetNetname(),polygons=shapes))
    outline=p.SHAPE_POLY_SET()
    outline_ok=board.GetBoardPolygonOutlines(outline,False) and outline.OutlineCount()>0
    if not outline_ok and not allow_missing_outline:
        raise ValueError('No valid closed board outline; explicitly use --allow-missing-outline for a crop-only diagnostic')
    for filename,h in hashes.items():
        if digest(Path(filename))!=h:raise RuntimeError('Source changed during export: '+filename)
    return dict(schema='kicad-window-geometry-v1',board_path=str(board_path),
        board_sha256=hashes[str(board_path)],source_hashes=hashes,
        kicad_version=p.GetBuildVersion(),box_mm=list(bounds),export_box_mm=crop,
        context_mm=context_mm,polygon_error_mm=polygon_error_mm,layers=list(layers),
        board_outline_error_mm=p.ToMM(board.GetDesignSettings().m_MaxError),
        board_outline=rings(outline,False) if outline_ok else [],
        solids=solids,holes=holes,pads=pads,fills=fills,keepouts=keepouts,
        limitations=['Geometry and filled zones are read from disk; fill freshness must be established before export.',
            'No automatic KiCad rule resolution; profile clearances must bound the effective rules.',
            'Copper and hole contours use native outside polygonisation; board outline uses KiCad outline conversion.',
            'Mask, paste, 3D/courtyard and component-height constraints are not evaluated.']+
            ([] if outline_ok else ['Board edges are not validated; only the artificial crop boundary is available.']))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',type=Path,required=True)
    ap.add_argument('--box',nargs=4,type=float,required=True,metavar=('XMIN','YMIN','XMAX','YMAX'))
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--context',type=float,default=2.,help='Export margin outside map, mm')
    ap.add_argument('--polygon-error',type=float,default=.001,help='Native polygon error, mm')
    ap.add_argument('--allow-missing-outline',action='store_true')
    a=ap.parse_args()
    if a.output.resolve().is_relative_to(a.board.resolve().parent):
        ap.error('Write diagnostics outside the source board directory')
    if a.output.exists():ap.error('Output already exists; select a new artifact path')
    import wx
    app=wx.App(False)
    result=export(a.board,a.box,a.context,a.polygon_error,a.allow_missing_outline)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(board_sha256=result['board_sha256'],
        **{key:len(result[key]) for key in ['solids','holes','fills','keepouts']})))


if __name__=='__main__':main()
