"""Native local copper coupon export; all CAD access is read-only.

Signal ports are explicit cuts through native pads/tracks. Exact polygonized
tracks/pads, flashed via pads/barrels and rasterized filled zones are retained.
Other nets are truncated PEC conductors, with no implicit circuit termination.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from si_via_mesh import copper_bounds,graded_axis

VERSION=1


def merge_soft_features(required,soft,distance):
    """Keep fixed measurement centres; cluster conflicting edge-sizing hints."""
    required=sorted(set(round(float(v),10) for v in required))
    if len(required)>1 and np.min(np.diff(required))<distance:
        raise ValueError('Fixed measurement lines create an unresolved sliver')
    soft=sorted(v for v in soft if not any(abs(v-r)<distance for r in required))
    groups=[]
    for v in soft:
        if groups and v-groups[-1][0]<distance:groups[-1].append(v)
        else:groups.append([v])
    merged=[float(np.mean(g)) for g in groups]
    return sorted(required+merged)


def mesh(coupon,pitch):
    cfg=coupon['settings'];native=coupon['native_model'];radius=cfg.get('domain_radius_mm',cfg['radius_mm'])
    if radius<cfg['radius_mm']:raise ValueError('Simulation domain cannot be smaller than native copper crop')
    ports=native['ports'];bounds=copper_bounds(coupon)
    if 'mesh_axes_mm' in cfg:
        axes={name:np.asarray(cfg['mesh_axes_mm'][name],float) for name in ['x','y','z']}
        for name,a in axes.items():
            if a.ndim!=1 or len(a)<3 or not np.isfinite(a).all() or np.any(np.diff(a)<=0):
                raise ValueError('Explicit mesh axes must be finite and strictly increasing: '+name)
        top=min(a for a,b in bounds.values());bottom=max(b for a,b in bounds.values())
        for name,ends in [('x',[-radius,radius]),('y',[-radius,radius]),
                          ('z',[top-cfg['air_mm'],bottom+cfg['air_mm']])]:
            if not np.allclose(axes[name][[0,-1]],ends,rtol=0,atol=1e-9):
                raise ValueError('Explicit mesh does not match declared domain: '+name)
        required={'x':[],'y':[],'z':[v for pair in bounds.values() for v in pair]}
        for port in ports:
            a,b=port['start'],port['stop']
            required['x'].extend([a[0],(a[0]+b[0])/2,b[0]])
            required['y'].append((a[1]+b[1])/2)
        origin=coupon['stack_z_origin_mm']
        for s in coupon['stack']:
            if not s['copper']:required['z'].extend(v-origin for d in s['sections'] for v in [d['z0_mm'],d['z1_mm']])
        for name,values in required.items():
            if any(np.min(abs(axes[name]-v))>1e-9 for v in values):
                raise ValueError('Explicit mesh misses a fixed port/material reference: '+name)
        nodes=math.prod(len(a) for a in axes.values())
        if nodes>cfg.get('max_grid_nodes',3000000):raise ValueError('Native coupon exceeds node budget: %d'%nodes)
        return axes,dict(nodes=nodes,dimensions=[len(a) for a in axes.values()],
            minimum_cell_mm=[float(np.diff(a).min()) for a in axes.values()],
            maximum_adjacent_ratio=[float(max(np.max(np.diff(a)[1:]/np.diff(a)[:-1]),np.max(np.diff(a)[:-1]/np.diff(a)[1:]))) for a in axes.values()],
            kind='native',ports=ports,explicit_mesh=True,
            mesh_axes_sha256=hashlib.sha256(json.dumps({k:v.tolist() for k,v in axes.items()},sort_keys=True).encode()).hexdigest())
    xfixed=[0.];yfixed=[];soft=[];xr=[];yr=[]
    for port in ports:
        a,b=port['start'],port['stop'];xc=(a[0]+b[0])/2;yc=(a[1]+b[1])/2
        xfixed.extend([a[0],xc,b[0]]);yfixed.append(yc)
        soft.extend([a[1]-2*pitch/3,a[1]+pitch/3,b[1]-pitch/3,b[1]+2*pitch/3])
        xr.append((min(a[0],b[0])-.1,max(a[0],b[0])+.1));yr.append((a[1]-.1,b[1]+.1))
    for v in native['vias']:
        x,y=v['xy_mm'];r=max(v['pads_mm'].values())/2+.1
        xr.append((x-r,x+r));yr.append((y-r,y+r))
    for polygon in native['polygons']:
        if polygon['net'] not in native['signal_nets']:continue
        points=np.array(polygon['points_mm']);xr.append((points[:,0].min()-.05,points[:,0].max()+.05))
        yr.append((points[:,1].min()-.05,points[:,1].max()+.05))
    x=graded_axis(xfixed,-radius,radius,xr,pitch,cfg.get('far_mesh_mm',.15))
    yfeatures=merge_soft_features(yfixed,soft,.2*pitch)
    y=graded_axis(yfeatures,-radius,radius,yr,pitch,cfg.get('far_mesh_mm',.15))
    top=min(a for a,b in bounds.values());bottom=max(b for a,b in bounds.values())
    zfeatures=[v for pair in bounds.values() for v in pair];origin=coupon['stack_z_origin_mm']
    for s in coupon['stack']:
        if not s['copper']:zfeatures.extend(v-origin for d in s['sections'] for v in [d['z0_mm'],d['z1_mm']])
    z=graded_axis(zfeatures,top-cfg['air_mm'],bottom+cfg['air_mm'],[(top,bottom)],
                  cfg.get('z_mesh_mm',.04),cfg.get('far_mesh_mm',.15))
    nodes=len(x)*len(y)*len(z)
    if nodes>cfg.get('max_grid_nodes',3000000):raise ValueError('Native coupon exceeds node budget: %d'%nodes)
    return dict(x=x,y=y,z=z),dict(nodes=nodes,dimensions=[len(x),len(y),len(z)],
        minimum_cell_mm=[float(np.diff(a).min()) for a in [x,y,z]],
        maximum_adjacent_ratio=[float(max(np.max(np.diff(a)[1:]/np.diff(a)[:-1]),np.max(np.diff(a)[:-1]/np.diff(a)[1:]))) for a in [x,y,z]],
        kind='native',ports=ports,soft_y_features_merged=len(soft)+len(set(yfixed))-len(yfeatures))


def add_copper(metal,coupon):
    native=coupon['native_model'];bounds=copper_bounds(coupon)
    for fill in native['fills']:
        z0,z1=bounds[fill['layer']]
        for x0,x1,y0,y1 in fill['rectangles_mm']:metal.AddBox([x0,y0,z0],[x1,y1,z1],priority=10)
    for polygon in native['polygons']:
        z0,z1=bounds[polygon['layer']]
        metal.AddLinPoly(points=np.array(polygon['points_mm']).T,norm_dir=2,elevation=z0,length=z1-z0,priority=20)
    for v in native['vias']:
        x,y=v['xy_mm'];radius=v['drill_mm']/2+coupon['settings']['plating_mm']
        metal.AddCylinder([x,y,bounds['F.Cu'][0]],[x,y,bounds['B.Cu'][1]],radius=radius,priority=20)
        for layer in v['flashed_layers']:
            z0,z1=bounds[layer]
            metal.AddCylinder([x,y,z0],[x,y,z1],radius=v['pads_mm'][layer]/2,priority=20)


def export(board_path,base_path,settings):
    import wx
    import pcbnew as p
    from si_via import rectangles
    app=wx.App(False);raw=board_path.read_bytes();sha=hashlib.sha256(raw).hexdigest()
    c=json.loads(base_path.read_text())
    if c['board_sha256']!=sha:raise ValueError('Base coupon and native board differ')
    c['settings'].update(settings);c['settings']['coupon_kind']='native'
    cfg=c['settings'];radius=cfg['radius_mm'];ox,oy=c['origin_xy_mm'];b=p.LoadBoard(str(board_path))
    layers={p.LayerName(l):l for l in b.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    bounds=copper_bounds(c);tracks={t.m_Uuid.AsString():t for t in b.GetTracks()}
    signalnets=[tracks[v['uuid']].GetNetname() for v in c['signal_vias']]
    expected=[(c['from_layer'],0),(c['from_layer'],1),(c['to_layer'],0),(c['to_layer'],1)]
    if [(v['layer'],v['conductor']) for v in settings['native_ports']]!=expected:
        raise ValueError('Native ports must follow input 1,2 then output 1,2 and the selected transition layers')
    ports=[];cutoffs={};checks=[]
    for spec in settings['native_ports']:
        layer=spec['layer'];net=signalnets[spec['conductor']];x,y=spec['center_xy_mm'];width=spec['width_mm']
        ref=spec['reference_layer'];center=sum(bounds[layer])/2;refcenter=sum(bounds[ref])/2
        if ref==layer or width<=0:raise ValueError('Invalid native port width/reference layer')
        reference=bounds[ref][0] if refcenter>center else bounds[ref][1]
        signal=bounds[layer][1] if refcenter>center else bounds[layer][0]
        length=cfg['port_length_mm'];cutoffs[(net,layer)]=x+length/2
        reference_fills=[z.GetFilledPolysList(layers[ref]) for z in b.Zones()
            if z.IsOnLayer(layers[ref]) and z.GetNetname()==cfg['reference_net'] and not z.GetIsRuleArea()]
        shapes=[t.GetEffectiveShape(layers[layer]) for t in list(b.GetTracks())+list(b.GetPads())
            if t.GetNetname()==net and t.IsOnLayer(layers[layer])]
        for px in np.linspace(x-length/2,x+length/2,5):
            for py in np.linspace(y-width*.49,y+width*.49,5):
                q=p.VECTOR2I(p.FromMM(ox+float(px)),p.FromMM(oy+float(py)))
                if not any(s.Collide(q,0) for s in shapes):raise ValueError('Port leaves native signal copper')
                if not any(f.Contains(q) for f in reference_fills):raise ValueError('Port reference has a native GND gap')
            for py in [y-width/2-.001,y+width/2+.001]:
                q=p.VECTOR2I(p.FromMM(ox+float(px)),p.FromMM(oy+float(py)))
                if any(s.Collide(q,0) for s in shapes):raise ValueError('Port does not span the full native conductor width')
        ports.append(dict(layer=layer,reference_layer=ref,net=net,
            start=[x-length/2,y-width/2,reference],stop=[x+length/2,y+width/2,signal]))
        checks.append(dict(layer=layer,net=net,signal_and_reference_sample_points=25,passed=True))
    if len(ports)!=4:raise ValueError('Four ports required in input 1,2 output 1,2 order')
    def clip_shape(net,layer):
        xmax=cutoffs.get((net,layer),radius);poly=p.SHAPE_POLY_SET();poly.NewOutline()
        for x,y in [(-radius,-radius),(xmax,-radius),(xmax,radius),(-radius,radius)]:
            poly.Append(p.FromMM(ox+x),p.FromMM(oy+y))
        return poly
    def overlaps(item):
        box=item.GetBoundingBox()
        return not (p.ToMM(box.GetRight())<ox-radius or p.ToMM(box.GetLeft())>ox+radius or
                    p.ToMM(box.GetBottom())<oy-radius or p.ToMM(box.GetTop())>oy+radius)
    polygons=[];vias=[];inventory=[]
    for item in list(b.GetTracks())+list(b.GetPads()):
        if not overlaps(item):continue
        uid=item.m_Uuid.AsString();net=item.GetNetname()
        if isinstance(item,p.PCB_VIA):
            if item.GetViaType()!=p.VIATYPE_THROUGH:raise ValueError('Unsupported non-through local via')
            q=item.GetPosition();xy=[p.ToMM(q.x)-ox,p.ToMM(q.y)-oy]
            extent=max(p.ToMM(item.GetWidth(l)) for l in layers.values())/2
            if max(abs(v) for v in xy)+extent>radius:
                raise ValueError('Via %s at %s, pad radius %.4g mm intersects crop %.4g mm'%(uid,xy,extent,radius))
            vias.append(dict(uuid=uid,net=net,xy_mm=xy,drill_mm=p.ToMM(item.GetDrillValue()),
                pads_mm={name:p.ToMM(item.GetWidth(l)) for name,l in layers.items()},
                flashed_layers=[name for name,l in layers.items() if item.FlashLayer(l)]))
            inventory.append(dict(uuid=uid,net=net,kind='via'));continue
        for name,layer in layers.items():
            if not item.IsOnLayer(layer):continue
            if isinstance(item,p.PAD) and item.GetAttribute()!=p.PAD_ATTRIB_SMD:
                raise ValueError('Through-hole/native mechanical pad needs an explicit barrel/void model')
            poly=p.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(poly,layer,0,p.FromMM(cfg.get('polygon_error_mm',.002)),p.ERROR_INSIDE)
            poly.BooleanIntersection(clip_shape(net,name))
            for i in range(poly.OutlineCount()):
                if poly.HoleCount(i):raise ValueError('Copper polygon with hole needs explicit fracture/raster treatment')
                outline=poly.COutline(i)
                points=[[p.ToMM(outline.CPoint(j).x)-ox,p.ToMM(outline.CPoint(j).y)-oy] for j in range(outline.PointCount())]
                if len(points)>=3:polygons.append(dict(uuid=uid,net=net,layer=name,points_mm=points))
        inventory.append(dict(uuid=uid,net=net,kind='pad' if isinstance(item,p.PAD) else 'track'))
    print('Native solids exported:',len(polygons),'polygons,',len(vias),'vias',flush=True)
    fills=[];pitch=cfg['plane_pitch_mm'];n=math.ceil(2*radius/pitch);axis=np.linspace(-radius,radius,n+1)
    coords=[p.VECTOR2I(p.FromMM(ox+float(x)),p.FromMM(oy+float(y))) for y in (axis[:-1]+axis[1:])/2 for x in (axis[:-1]+axis[1:])/2]
    for name,layer in layers.items():
        bynet={}
        for zone in b.Zones():
            if zone.GetIsRuleArea() or not zone.IsOnLayer(layer):continue
            if not zone.IsFilled():raise ValueError('Native zones must already be filled')
            poly=p.SHAPE_POLY_SET(zone.GetFilledPolysList(layer))
            poly.BooleanIntersection(clip_shape(zone.GetNetname(),name))
            if poly.OutlineCount():bynet.setdefault(zone.GetNetname(),[]).append(poly)
        for net,polys in bynet.items():
            if net in signalnets:raise ValueError('Signal-net fill requires explicit clipping at port cuts')
            mask=np.array([any(poly.Contains(q) for poly in polys) for q in coords]).reshape(n,n)
            if mask.any():fills.append(dict(layer=name,net=net,rectangles_mm=rectangles(mask,axis,axis),filled_fraction=float(mask.mean())))
        print('Rasterized',name,'local nets:',len(bynet),flush=True)
    c['planes']=[dict(layer=f['layer'],z_mm=sum(bounds[f['layer']])/2,rectangles_mm=f['rectangles_mm'],filled_fraction=f['filled_fraction'])
        for f in fills if f['net']==cfg['reference_net']]
    c['native_model']=dict(version=VERSION,signal_nets=signalnets,ports=ports,port_checks=checks,
        polygons=polygons,vias=vias,fills=fills,inventory=inventory,
        model_description='Native copper with explicit terminal cuts; neighboring conductors are truncated PEC with no external loads.')
    c['limitations']=['Native track/pad polygons use bounded inside approximation; filled zones use a declared raster.',
        'Signal copper ends at explicit port outer faces. Port centres on pads/tracks are reference-plane assumptions.',
        'All local copper is retained, but other nets and planes are cropped and have no external circuits or loads.',
        'PEC solid exterior barrels, assumed plating/resin, real dielectric Dk; package and component bodies are absent.',
        'Mesh, port fixtures, raster, crop/boundary and global field energy require independent verification.']
    if hashlib.sha256(board_path.read_bytes()).hexdigest()!=sha:raise RuntimeError('Source changed during export')
    return c


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--board',type=Path,required=True)
    ap.add_argument('--base-coupon',type=Path,required=True);ap.add_argument('--settings',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True);args=ap.parse_args()
    result=export(args.board,args.base_coupon,json.loads(args.settings.read_text()))
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:len(result['native_model'][k]) for k in ['ports','polygons','vias','fills','inventory']},indent=2))
