"""Read saved KiCad copper; report layer coverage and same-XY mirror-pair deltas. No refill or save."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def measure(path, window_mm):
    import pcbnew as p

    if not math.isfinite(window_mm) or window_mm <= 0 or p.FromMM(window_mm) < 1:
        raise ValueError('The window size must be positive and representable in KiCad units')
    step = p.FromMM(window_mm)
    sha = lambda: hashlib.sha256(path.read_bytes()).hexdigest()
    baseline = sha()
    board = p.LoadBoard(str(path))
    board.BuildConnectivity()
    layers = list(board.GetEnabledLayers().CuStack())
    zones = [*board.Zones(), *(z for fp in board.GetFootprints() for z in fp.Zones())]
    if any(not z.GetIsRuleArea() and any(z.IsOnLayer(l) for l in layers)
           and (not z.IsFilled() or z.NeedRefill()) for z in zones):
        raise ValueError('Unfilled/stale copper zone; measure a verified saved refill')
    outline = p.SHAPE_POLY_SET()
    if not board.GetBoardPolygonOutlines(outline, False) or outline.Area() <= 0:
        raise ValueError('A valid closed Edge.Cuts outline is required')
    bounds = outline.BBox()
    left, top, right, bottom = bounds.GetLeft(), bounds.GetTop(), bounds.GetRight(), bounds.GetBottom()

    def box(x0, y0, x1, y1):
        poly = p.SHAPE_POLY_SET()
        poly.NewOutline()
        for x, y in ((x0,y0), (x1,y0), (x1,y1), (x0,y1)):
            poly.Append(x,y)
        return poly

    def clip(poly, window):
        out = p.SHAPE_POLY_SET(poly)
        out.BooleanIntersection(window)
        return out

    # Clip rows first so hundreds of small windows need not re-clip a large plane.
    rows, tiles = [], []
    for y in range(top, bottom, step):
        y1 = min(y + step, bottom)
        strip = box(left,y,right,y1)
        outline_row = clip(outline,strip)
        cells = []
        for x in range(left, right, step):
            x1 = min(x + step, right)
            cell = box(x,y,x1,y1)
            area = clip(outline_row,cell).Area()
            if area > 0:
                cells.append((cell,area))
                tiles.append({'xy_mm': [p.ToMM(x),p.ToMM(y)], 'in_board_mm2': round(area/1e12,8)})
        rows.append((strip,cells))

    by_layer = {}
    for i, layer in enumerate(layers,1):
        copper = p.SHAPE_POLY_SET()
        board.ConvertBrdLayerToPolygonalContours(layer,copper)
        copper.Simplify()  # union overlapping zones, tracks/arcs, flashed lands and graphics
        copper.BooleanIntersection(outline)
        areas, density = [], []
        for strip, cells in rows:
            copper_row = clip(copper,strip)
            for cell,area in cells:
                cu = clip(copper_row,cell).Area()
                areas.append(cu)
                density.append(round(100*cu/area,4))
        if abs(sum(areas)-copper.Area()) > 1e-6*outline.Area():
            raise ValueError(f'L{i}: tiled and whole-layer areas disagree')
        by_layer[i] = {'name': board.GetLayerName(layer), 'copper_mm2': round(copper.Area()/1e12,6),
                       'pct': round(100*copper.Area()/outline.Area(),4), 'tile_pct': density}
    pairs = {}
    for i in range(1,len(layers)//2+1):
        j = len(layers)+1-i
        a,b = by_layer[i],by_layer[j]
        delta = [x-y for x,y in zip(a['tile_pct'],b['tile_pct'])]
        k = max(range(len(tiles)),key=lambda t: abs(delta[t]))
        pairs[f'L{i}-L{j}'] = dict(global_pp=round(a['pct']-b['pct'],4),
                                   peak_abs_pp=round(abs(delta[k]),4), peak_xy_mm=tiles[k]['xy_mm'])
    if sha() != baseline:
        raise RuntimeError('Board changed during measurement')
    return dict(board_sha256=baseline, kicad=p.GetBuildVersion(), window_mm=window_mm,
                outline_area_mm2=round(outline.Area()/1e12,6), outline_bbox_mm=[p.ToMM(v) for v in
                (left,top,right,bottom)], board_polygon_error_mm=p.ToMM(board.GetDesignSettings().m_MaxError),
                tiles=tiles, layers=by_layer, mirror_pairs=pairs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',required=True,type=Path)
    ap.add_argument('--window-mm',required=True,type=float,help='Side of a square analysis window (not a fabrication limit)')
    args = ap.parse_args()
    import wx
    app = wx.App(False)
    log = wx.LogNull()
    print(json.dumps(measure(args.board.resolve(),args.window_mm),separators=(',',':')))


if __name__ == '__main__':
    main()
