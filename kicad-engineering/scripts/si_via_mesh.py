"""Deterministic geometry-aware Cartesian coupon mesh, without CAD/solver I/O."""
import math
import numpy as np


def copper_bounds(coupon):
    origin=coupon['stack_z_origin_mm']
    return {s['name']:(s['z0_mm']-origin,s['z1_mm']-origin)
            for s in coupon['stack'] if s['copper']}


def port_layout(coupon):
    cfg=coupon['settings'];bounds=copper_bounds(coupon);kind=cfg.get('coupon_kind','via')
    if kind=='native':return coupon['native_model']['ports']
    layers=[coupon['from_layer'],coupon['to_layer']]
    if kind=='through_from':layers=[layers[0]]*2
    elif kind=='through_to':layers=[layers[1]]*2
    elif kind!='via':raise ValueError('Unknown coupon kind')
    ports=[];length=cfg.get('port_length_mm',.05)
    for end,layer in enumerate(layers):
        center=sum(bounds[layer])/2
        plane=min(coupon['planes'],key=lambda p:abs(p['z_mm']-center))
        refbounds=bounds[plane['layer']]
        # Ports terminate on metal surfaces facing the dielectric gap.
        reference=refbounds[0] if plane['z_mm']>center else refbounds[1]
        signal=bounds[layer][1] if plane['z_mm']>center else bounds[layer][0]
        for v in coupon['signal_vias']:
            y=v['xy_mm'][1];width=cfg['trace_width_mm']
            x=cfg['launch_mm']*(-1 if kind!='via' and end==0 else 1)
            inner=x+length if x<0 else x-length
            ports.append(dict(layer=layer,reference_layer=plane['layer'],
                              start=[inner,y-width/2,reference],stop=[x,y+width/2,signal]))
    return ports


def graded_axis(features,lo,hi,local_regions,pitch,far_pitch,ratio=1.3):
    """Preserve required lines, fill near metal, grade outward without slivers.

    Region boundaries are sizing requests, not mandatory grid lines. Distinct
    required features closer than 0.2*pitch are refused rather than silently moved.
    """
    features=sorted(set(round(float(x),10) for x in [lo,hi]+list(features)))
    if features[0]<lo-1e-9 or features[-1]>hi+1e-9:raise ValueError('Mesh feature outside domain')
    if np.min(np.diff(features))<.2*pitch:raise ValueError('Required grid features create a sliver')
    def size(x):
        distance=min(max(a-x,0,x-b) for a,b in local_regions)
        return min(far_pitch,pitch+distance*(ratio-1)/ratio)
    lengths=np.diff(features)
    anchor=[min(size(x),lengths[max(0,i-1)],lengths[min(i,len(lengths)-1)]) for i,x in enumerate(features)]
    result=[features[0]]
    for i,(a,b) in enumerate(zip(features,features[1:])):
        samples=np.linspace(a,b,max(4,math.ceil((b-a)/(pitch/5)))+1)
        requested=np.array([min(size(x),anchor[i]+(x-a)*(ratio-1),anchor[i+1]+(b-x)*(ratio-1)) for x in samples])
        density=1/requested
        integral=np.r_[0,np.cumsum(np.diff(samples)*(density[:-1]+density[1:])/2)]
        count=max(1,math.ceil(integral[-1]-1e-10))
        result.extend(np.interp(np.linspace(0,integral[-1],count+1)[1:],integral,samples))
    return np.asarray(result)


def build_mesh(coupon,pitch):
    if not math.isfinite(pitch) or pitch<=0:raise ValueError('Invalid local pitch')
    if coupon['settings'].get('coupon_kind')=='native':
        from si_via_native import mesh
        return mesh(coupon,pitch)
    cfg=coupon['settings'];radius=float(cfg['radius_mm']);bounds=copper_bounds(coupon)
    ports=port_layout(coupon);far=float(cfg.get('far_mesh_mm',.15));kind=cfg.get('coupon_kind','via')
    xfeatures=[0.];yfeatures=[]
    # Fixed port edges AND measurement centres prevent grid-dependent port shifts.
    for port in ports:
        a,b=port['start'],port['stop'];xfeatures.extend([a[0],(a[0]+b[0])/2,b[0]])
    xregions=[];yregions=[]
    for v in coupon['signal_vias']+coupon['return_vias']:
        x,y=v['xy_mm'];reach=max(v['pads_mm'].values())/2+.1
        xregions.append((x-reach,x+reach));yregions.append((y-reach,y+reach))
    for v in coupon['signal_vias']:
        y=v['xy_mm'][1];half=cfg['trace_width_mm']/2
        # Standard openEMS thin-edge 1/3-in, 2/3-out rule, at native trace width.
        yfeatures.extend([y,y-half-2*pitch/3,y-half+pitch/3,y+half-pitch/3,y+half+2*pitch/3])
    xregions.extend((min(p['start'][0],p['stop'][0])-.05,max(p['start'][0],p['stop'][0])+.05) for p in ports)
    x=graded_axis(xfeatures,-radius,radius,xregions,pitch,far)
    y=graded_axis(yfeatures,-radius,radius,yregions,pitch,far)
    top=min(a for a,b in bounds.values());bottom=max(b for a,b in bounds.values())
    zfeatures=[v for pair in bounds.values() for v in pair]
    origin=coupon['stack_z_origin_mm']
    for s in coupon['stack']:
        if not s['copper']:
            zfeatures.extend(v-origin for d in s['sections'] for v in [d['z0_mm'],d['z1_mm']])
    # One native copper-thickness cell; no extra centre node halves the timestep.
    z=graded_axis(zfeatures,top-cfg['air_mm'],bottom+cfg['air_mm'],[(top,bottom)],
                  float(cfg.get('z_mesh_mm',.04)),far)
    nodes=len(x)*len(y)*len(z)
    if nodes>cfg.get('max_grid_nodes',3000000):raise ValueError('Coupon exceeds grid-node budget: %d'%nodes)
    return dict(x=x,y=y,z=z),dict(nodes=nodes,dimensions=[len(x),len(y),len(z)],
                                 minimum_cell_mm=[float(np.min(np.diff(a))) for a in [x,y,z]],
                                 maximum_adjacent_ratio=[float(max(np.max(np.diff(a)[1:]/np.diff(a)[:-1]),np.max(np.diff(a)[:-1]/np.diff(a)[1:]))) for a in [x,y,z]],
                                 kind=kind,ports=ports)
