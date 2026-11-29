"""Multilayer resistive sheet/barrel diagnostic, not a thermal/AC PDN solver.

NumPy/SciPy/Shapely/pyamg. Stored native copper is meshed without cropping.
Full face-centre segments must lie in copper. Flashed annular lands are ideal
equipotential contacts; each physical barrel has finite resistance between
successive contacted copper layers. This omits annulus spreading resistance.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time
import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import cg
import shapely as sh
from pdn_geometry import build


def solve_network(n, u, v, g, fixed, loads, timeout_s=180):
    """Zero-volt source, positive current sinks; solve positive voltage drop."""
    started=time.monotonic()
    u=np.asarray(u,dtype=np.int64); v=np.asarray(v,dtype=np.int64); g=np.asarray(g,dtype=float)
    if not np.all(np.isfinite(g)) or np.any(g<=0):
        raise ValueError('Invalid conductance')
    fixed=np.unique(np.asarray(fixed,dtype=np.int64)); loads=np.asarray(loads,dtype=float)
    if loads.shape!=(n,) or not np.all(np.isfinite(loads)) or np.any(loads<0) or not loads.sum()>0:
        raise ValueError('Invalid current loads')
    if not len(fixed) or np.any(loads[fixed]):
        raise ValueError('Missing source or source/load overlap')
    adjacency=sp.coo_matrix((np.ones(len(u)),(u,v)),shape=(n,n)).tocsr()
    _,labels=connected_components(adjacency,directed=False)
    fed=np.isin(labels,labels[fixed])
    if np.any(loads[~fed]>0):
        raise ValueError('Load disconnected from source in resistor mesh')
    diagonal=np.bincount(np.r_[u,v],weights=np.r_[g,g],minlength=n)
    mat=sp.diags(diagonal)-sp.coo_matrix((np.r_[g,g],(np.r_[u,v],np.r_[v,u])),shape=(n,n)).tocsr()
    free=fed.copy(); free[fixed]=False
    a=mat[free][:,free].tocsr(); rhs=loads[free]
    import pyamg
    pre=pyamg.smoothed_aggregation_solver(a,symmetry='symmetric').aspreconditioner()
    iterations=[0]
    def tick(x):
        iterations[0]+=1
        if time.monotonic()-started>timeout_s:
            raise TimeoutError('PDN solve budget exceeded')
    x,info=cg(a,rhs,M=pre,rtol=1e-10,atol=1e-13,maxiter=4000,callback=tick)
    if info:
        raise RuntimeError('PDN CG did not converge: '+str(info))
    drop=np.zeros(n); drop[free]=x
    current=g*(drop[v]-drop[u])
    residual=mat@drop-loads
    kcl=float(np.max(np.abs(residual[free])))
    source=float(-np.sum((mat@drop)[fixed])); load=float(loads.sum())
    power=float(np.sum(current**2/g)); work=float(np.dot(drop,loads))
    if kcl>max(1e-9,load*1e-8) or abs(source-load)>max(1e-8,load*1e-7) or abs(power-work)>max(1e-12,work*1e-7):
        raise RuntimeError('KCL or power balance failed')
    drop[~fed]=np.nan
    return dict(drop=drop,edge_current=current,fed=fed,kcl_error_a=kcl,source_current_a=source,
                load_current_a=load,copper_loss_w=power,load_drop_power_w=work,
                energy_relative_error=abs(power-work)/max(work,1e-30),
                iterations=iterations[0],solve_seconds=time.monotonic()-started)


def mesh(native,rail,model,cfg):
    pitch=float(cfg['pitch_mm']); rho=float(cfg.get('rho_ohm_m',1.724e-8))
    plating=float(cfg['barrel_plating_mm'])
    if not all(math.isfinite(x) and x>0 for x in [pitch,rho,plating]):
        raise ValueError('Invalid physical mesh/material inputs')
    phase=np.asarray(cfg.get('grid_phase',[0,0]))*pitch
    if phase.shape!=(2,) or not np.all(np.isfinite(phase)):
        raise ValueError('Invalid mesh phase')
    grids={}; u=[]; v=[]; conductance=[]; face_rows=[]; count=0
    for spec in native['layers']:
        name=spec['name']; copper=model['copper'][name]
        if copper.is_empty:
            continue
        sh.prepare(copper)
        x0,y0,x1,y1=copper.bounds
        origin=np.floor((np.array([x0,y0])-phase)/pitch)*pitch+phase-pitch
        nx,ny=np.ceil((np.array([x1,y1])-origin)/pitch).astype(int)+1
        if nx*ny>int(cfg.get('max_layer_pixels',15000000)):
            raise ValueError('Layer mesh exceeds configured budget')
        xs=origin[0]+(np.arange(nx)+.5)*pitch; ys=origin[1]+(np.arange(ny)+.5)*pitch
        mask=sh.contains_xy(copper,xs[None,:],ys[:,None])
        iy,ix=np.nonzero(mask); n=len(ix)
        ids=np.full(mask.shape,-1,dtype=np.int64); ids[iy,ix]=np.arange(count,count+n)
        grids[name]=dict(ids=ids,x=xs,y=ys,ix=ix,iy=iy,offset=count,thickness_mm=spec['thickness_mm'])
        count+=n
        for axis in [0,1]:
            ok=(mask[:,:-1]&mask[:,1:]) if axis==0 else (mask[:-1,:]&mask[1:,:])
            yy,xx=np.nonzero(ok)
            ex=xx+(axis==0); ey=yy+(axis==1)
            # Entire dual-edge segment, not endpoint or midpoint-only checks.
            points=np.stack([np.column_stack([xs[xx],ys[yy]]),np.column_stack([xs[ex],ys[ey]])],axis=1)
            keep=sh.covers(copper,sh.linestrings(points))
            aa=ids[yy[keep],xx[keep]]; bb=ids[ey[keep],ex[keep]]
            start=sum(len(q) for q in u)
            u.append(aa);v.append(bb);conductance.append(np.full(len(aa),spec['thickness_mm']*.001/rho))
            face_rows.append(dict(layer=name,axis=axis,start=start,count=len(aa),u=aa,v=bb))
        print(name,'cells',n,flush=True)
    if count>int(cfg.get('max_nodes',3000000)):
        raise ValueError('Net mesh exceeds node budget')
    parent=np.arange(count)
    def find(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]]; k=parent[k]
        return k
    def cells(g,layer):
        grid=grids.get(layer)
        if grid is None or g.is_empty:
            return np.array([],dtype=np.int64)
        x0,y0,x1,y1=g.bounds
        xx=np.flatnonzero((grid['x']>=x0)&(grid['x']<=x1)); yy=np.flatnonzero((grid['y']>=y0)&(grid['y']<=y1))
        ids=grid['ids'][np.ix_(yy,xx)]
        selected=sh.contains_xy(g,grid['x'][xx][None,:],grid['y'][yy][:,None]) & (ids>=0)
        return np.unique(ids[selected])
    landcells={}
    for item in rail['items']:
        for layer in item['lands']:
            cc=cells(model['lands'][item['uuid'],layer],layer)
            landcells[item['uuid'],layer]=cc
            if item.get('barrel'):
                if item.get('slotted'):
                    raise ValueError('Slotted plated pad requires a separate barrel model')
                if len(cc)<2:
                    raise ValueError('Unresolved annulus: '+item['uuid']+' '+layer+'; refine mesh')
                first=find(cc[0])
                for k in cc[1:]:
                    parent[find(k)]=first
    for k in range(count):
        parent[k]=find(k)
    _,mapping=np.unique(parent,return_inverse=True)
    n=int(mapping.max())+1
    sheet_u=np.concatenate(u); sheet_v=np.concatenate(v)
    u=[mapping[sheet_u]]; v=[mapping[sheet_v]]
    barrel_rows=[]
    layers={s['name']:s for s in native['layers']}
    for item in rail['items']:
        if not item.get('barrel'):
            continue
        lands=sorted(item['lands'],key=lambda l:layers[l]['z_mm'])
        area=math.pi*plating*(item['drill_mm']+plating)
        for la,lb in zip(lands,lands[1:]):
            length=layers[lb]['z_mm']-layers[la]['z_mm']
            resistance=rho*length*1000/area
            aa=int(mapping[landcells[item['uuid'],la][0]]); bb=int(mapping[landcells[item['uuid'],lb][0]])
            edge=sum(len(q) for q in u)
            u.append(np.array([aa]));v.append(np.array([bb]));conductance.append(np.array([1/resistance]))
            barrel_rows.append(dict(uuid=item['uuid'],xy_mm=item['xy_mm'],layers=[la,lb],length_mm=length,
                                    resistance_ohm=resistance,edge=edge,barrel_area_mm2=area))
    bypad={}
    for item in rail['items']:
        if 'pad' in item:
            bypad.setdefault(item['pad'],[]).append(item)
    def terminal(spec):
        if spec['pad'] not in bypad:
            raise ValueError('Terminal absent or wrong net: '+spec['pad'])
        cc=[]
        for item in bypad[spec['pad']]:
            layer=spec.get('layer',item['mounting'])
            cc.extend(landcells.get((item['uuid'],layer),[]))
        cc=np.unique(cc).astype(int)
        if len(cc)<2:
            raise ValueError('Unresolved terminal '+str(spec))
        return cc
    source=terminal(cfg.get('source',dict(pad=rail['root'])))
    loads=np.zeros(n); terminals=[]
    for spec in cfg['loads']:
        current=float(spec['current_a'])
        if not math.isfinite(current) or current<=0:
            raise ValueError('Invalid terminal current')
        cc=terminal(spec)
        np.add.at(loads,mapping[cc],current/len(cc))
        terminals.append((spec,cc))
    return dict(n=n,u=np.concatenate(u),v=np.concatenate(v),g=np.concatenate(conductance),
                fixed=np.unique(mapping[source]),loads=loads,grids=grids,mapping=mapping,
                terminals=terminals,barrels=barrel_rows,faces=face_rows,cell_count=count)


def run(native,rail,cfg,output,model=None):
    if model is None:
        model=build(native,rail)
    m=mesh(native,rail,model,cfg)
    result=solve_network(m['n'],m['u'],m['v'],m['g'],m['fixed'],m['loads'],cfg.get('timeout_s',180))
    output.mkdir(parents=True,exist_ok=True)
    arrays={}; fields={};pitch=cfg['pitch_mm']
    for name,grid in m['grids'].items():
        ids=grid['ids']; valid=ids>=0
        field=np.full(ids.shape,np.nan)
        field[valid]=result['drop'][m['mapping'][ids[valid]]]*1000
        n=len(grid['ix']); jx=np.zeros(n);jy=np.zeros(n);maxface=np.zeros(n)
        for row in m['faces']:
            if row['layer']!=name:
                continue
            current=result['edge_current'][row['start']:row['start']+row['count']]
            density=current/(pitch*grid['thickness_mm'])
            target=jx if row['axis']==0 else jy
            for endpoints in [row['u'],row['v']]:
                local=endpoints-grid['offset']
                np.add.at(target,local,density*.5)
                np.maximum.at(maxface,local,abs(density))
        j=np.full(ids.shape,np.nan);j[valid]=np.hypot(jx,jy)
        peak=np.full(ids.shape,np.nan);peak[valid]=maxface
        j[~np.isfinite(field)]=np.nan;peak[~np.isfinite(field)]=np.nan
        prefix=name.replace('.','_')
        arrays.update({prefix+'_drop_mv':field,prefix+'_j_a_mm2':j,prefix+'_max_face_a_mm2':peak,
                       prefix+'_x_mm':grid['x'],prefix+'_y_mm':grid['y']})
        fields[name]=dict(max_drop_mv=float(np.nanmax(field)) if np.isfinite(field).any() else None,
                          max_face_density_a_mm2=float(np.nanmax(peak)) if np.isfinite(peak).any() else None,
                          cells=int(valid.sum()),floating_cells=int(np.sum(valid&~np.isfinite(field))))
    barrels=[]
    for row in m['barrels']:
        current=float(result['edge_current'][row['edge']])
        barrels.append(dict(row,current_a=current,drop_mv=current*row['resistance_ohm']*1000,
                            density_a_mm2=abs(current)/row['barrel_area_mm2']))
    terminals=[dict(spec,mean_drop_mv=float(np.mean(result['drop'][m['mapping'][cc]])*1000)) for spec,cc in m['terminals']]
    report={k:v for k,v in result.items() if not isinstance(v,np.ndarray)}
    report.update(board_sha256=native['board_sha256'],net=rail['net'],config=cfg,fields=fields,
                  nodes=m['n'],cells=m['cell_count'],loads=terminals,barrels=barrels,
                  equivalent_resistance_mohm=1000*result['copper_loss_w']/result['load_current_a']**2,
                  limitations=['Normalized DC scenario, not actual current or temperature.',
                               'Full net geometry, insulating copper boundary; no artificial crop.',
                               'Copper thickness from CAD stack; plating is an explicit unconfirmed assumption.',
                               'Ideal equipotential annular contacts omit local annulus spreading resistance.',
                               'Uniform per-pad current injection; no package, regulator, return-net or thermal impedance.',
                               'Staircase finite-volume sheet; corner peaks are mesh-dependent.'])
    np.savez_compressed(output/'fields.npz',**arrays)
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('RESULT',rail['net'],report['equivalent_resistance_mohm'],'mOhm',flush=True)
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--native',type=Path,required=True);ap.add_argument('--net',required=True)
    ap.add_argument('--config',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();native=json.loads(a.native.read_text());cfg=json.loads(a.config.read_text())
    cfg['export_sha256']=hashlib.sha256(a.native.read_bytes()).hexdigest()
    rail=next(r for r in native['rails'] if r['net']==a.net)
    run(native,rail,cfg,a.output)


if __name__=='__main__':
    main()
