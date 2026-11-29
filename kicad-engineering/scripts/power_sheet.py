"""Read-only, single-layer DC heatmap from native filled copper. KiCad Python.

Config: pitch_mm, thickness_mm, rho_ohm_m, source {xy_mm, radius_mm,
voltage_v}, loads [{xy_mm, radius_mm, current_a}]. Contact disks model ideal
electrical landings, not pad/via resistance. Outputs JSON, NPZ and SVG.
"""
import argparse
import hashlib
import html
import json
import math
from pathlib import Path
import numpy as np
from quick_models import positive, solve_sheet


def heatmap(path, values, mask, pitch, origin, title, units):
    vals = values[mask]; lo, hi = float(np.min(vals)), float(np.max(vals))
    ny, nx = mask.shape
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 850">',
             '<rect width="1100" height="850" fill="white"/>',
             '<text x="20" y="25" font-size="17">'+html.escape(title)+'</text>',
             '<text x="20" y="49" font-size="14">'+html.escape(f'{lo:.6g} .. {hi:.6g} {units}; blue=low, red=high; pitch={pitch:g} mm; origin={origin}')+'</text>']
    scale = min(1020/nx, 730/ny)
    for y, x in zip(*np.nonzero(mask)):
        t = (values[y, x]-lo)/(hi-lo) if hi > lo else 0
        color = f'rgb({round(255*t)},70,{round(255*(1-t))})'
        parts.append(f'<rect x="{30+x*scale:.2f}" y="{75+y*scale:.2f}" width="{scale+.01:.2f}" height="{scale+.01:.2f}" fill="{color}"/>')
    parts.append('</svg>'); path.write_text('\n'.join(parts))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board', type=Path, required=True)
    ap.add_argument('--net', required=True); ap.add_argument('--layer', required=True)
    ap.add_argument('--config', type=Path, required=True); ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args(); cfg = json.loads(a.config.read_text())
    pitch = positive(cfg['pitch_mm'], 'pitch'); thickness = positive(cfg['thickness_mm'], 'thickness')
    import wx
    import pcbnew as p
    app = wx.App(False); before = hashlib.sha256(a.board.read_bytes()).hexdigest()
    b = p.LoadBoard(str(a.board)); layers = {p.LayerName(l): l for l in b.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    layer = layers[a.layer]
    zones = [z for z in b.Zones() if z.GetNetname() == a.net and z.IsOnLayer(layer) and not z.GetIsRuleArea()]
    fills = [z.GetFilledPolysList(layer) for z in zones]
    if any(not z.IsFilled() for z in zones): raise ValueError('Refill this board externally before analysis')
    items = [q for f in b.GetFootprints() for q in f.Pads() if q.GetNetname() == a.net and q.IsOnLayer(layer)]
    items += [t for t in b.GetTracks() if t.GetNetname() == a.net and t.IsOnLayer(layer)]
    if not zones and not items: raise ValueError('No copper for this net/layer')
    boxes = [q.GetBoundingBox() for q in zones+items]
    bounds = cfg.get('bounds_mm', [min(p.ToMM(q.GetLeft()) for q in boxes), min(p.ToMM(q.GetTop()) for q in boxes), max(p.ToMM(q.GetRight()) for q in boxes), max(p.ToMM(q.GetBottom()) for q in boxes)])
    x0, y0, x1, y1 = bounds
    if not all(math.isfinite(c) for c in bounds) or x1 <= x0 or y1 <= y0: raise ValueError('Invalid bounds')
    # Bounds are an insulating crop boundary; report this explicitly when used.
    nx, ny = math.ceil((x1-x0)/pitch), math.ceil((y1-y0)/pitch)
    if nx*ny > int(cfg.get('max_cells', 120000)): raise ValueError('Mesh exceeds max_cells; use a reviewed crop or coarser pitch')
    shapes = [q.GetEffectiveShape(layer) for q in items]
    holes = [(q.GetPosition(), p.ToMM(q.GetDrillValue())/2) for q in items if isinstance(q, p.PCB_VIA)]
    if any(isinstance(q, p.PAD) and q.GetDrillSize().x for q in items):
        raise ValueError('Drilled pads need a separate barrel/contact model; use a reviewed crop/layer')
    def contains(x, y):
        v = p.VECTOR2I(p.FromMM(float(x)), p.FromMM(float(y)))
        if any(math.hypot(x-p.ToMM(pos.x), y-p.ToMM(pos.y)) < radius for pos, radius in holes): return False
        return any(f.Contains(v) for f in fills) or any(s.Collide(v, 0) for s in shapes)
    xs = x0+(np.arange(nx)+.5)*pitch; ys = y0+(np.arange(ny)+.5)*pitch
    mask = np.array([[contains(x,y) for x in xs] for y in ys])
    horizontal = np.array([[all(contains((xs[x]+xs[x+1])/2+t*pitch, y) for t in [-.25,0,.25]) for x in range(nx-1)] for y in ys], dtype=bool)
    vertical = np.array([[all(contains(x, (ys[y]+ys[y+1])/2+t*pitch) for t in [-.25,0,.25]) for x in xs] for y in range(ny-1)], dtype=bool)
    def contacts(spec):
        radius = positive(spec['radius_mm'], 'contact radius'); px, py = spec['xy_mm']
        selected = mask & ((xs[None,:]-px)**2+(ys[:,None]-py)**2 <= radius**2)
        cells = np.flatnonzero(selected)
        if len(cells) < 2: raise ValueError('Terminal has fewer than two copper cells; refine mesh/contact definition')
        return cells
    source = cfg['source']; source_cells = contacts(source)
    voltage = positive(source['voltage_v'], 'source voltage')
    fixed = {int(k): voltage for k in source_cells}; loads = {}; terminals = []
    if not cfg['loads']: raise ValueError('Specify at least one load')
    for spec in cfg['loads']:
        cells = contacts(spec); current = positive(spec['current_a'], 'load current')
        for k in cells: loads[int(k)] = loads.get(int(k),0)+current/len(cells)
        terminals.append((spec, cells))
    result = solve_sheet(mask, fixed, loads, pitch, thickness, cfg.get('rho_ohm_m', 1.724e-8), horizontal, vertical, timeout_s=cfg.get('solve_timeout_s',30))
    supplied = result['supplied']; v = result['voltage']; j = result['current_density']
    report = {k:value for k,value in result.items() if not isinstance(value,np.ndarray)}
    report.update(board_sha256=before, net=a.net, layer=a.layer, config=cfg, bounds_mm=bounds,
                  cells=int(mask.sum()), minimum_voltage_v=float(np.nanmin(v)),
                  maximum_drop_v=float(voltage-np.nanmin(v)),
                  max_sampled_current_density_a_mm2=float(j[supplied].max()),
                  p95_current_density_a_mm2=float(np.percentile(j[supplied],95)),
                  loads=[dict(spec=spec, mean_voltage_v=float(np.mean(v.ravel()[cells]))) for spec,cells in terminals],
                  limitations=['Single uniform-thickness layer; ideal disk contacts; no via-barrel, component, return-net or thermal model.',
                               'Staircase finite-volume mesh; sub-cell necks/gaps and corner peaks are not resolved. Compare pitch and pitch/2 before interpreting hotspots.',
                               'Cropped bounds, when provided, are insulating; parallel paths outside the crop are omitted.',
                               'Density is the magnitude of averaged signed face-current components divided by pitch*thickness, not a temperature or ampacity rating.'])
    if hashlib.sha256(a.board.read_bytes()).hexdigest() != before: raise RuntimeError('Board changed during extraction')
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    np.savez_compressed(a.output/'fields.npz', voltage_v=v,current_density_a_mm2=j,max_face_density_a_mm2=result['max_face_density'],mask=mask,supplied=supplied,x_mm=xs,y_mm=ys)
    heatmap(a.output/'current_density.svg',j,supplied,pitch,[x0,y0],a.net+' / '+a.layer+' sampled DC current density','A/mm²')
    heatmap(a.output/'voltage_drop.svg',(voltage-v)*1000,supplied,pitch,[x0,y0],a.net+' / '+a.layer+' DC voltage drop','mV')
    print(json.dumps({k:report[k] for k in ['cells','maximum_drop_v','copper_loss_w','max_sampled_current_density_a_mm2','kcl_error_a','solve_seconds']},indent=2))


if __name__ == '__main__': main()
