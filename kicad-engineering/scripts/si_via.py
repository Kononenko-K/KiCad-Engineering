"""Read-only via coupon export and cached openEMS 4-port experiment.

Export uses KiCad Python. Solve uses a separate openEMS Python environment.
The coupon retains native stack, local reference-fill raster, signal/return
via positions and pad diameters. Straight test launches, plating and boundary
extent are explicit assumptions. This is not extraction of the entire launch.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import time
import numpy as np
from si_cross_section import parse_stack
from si_via_mesh import copper_bounds,port_layout,build_mesh

VERSION=5


def mixed_mode(s):
    """Equal-real-reference power waves: d_in,d_out,c_in,c_out."""
    transform=np.array([[1,-1,0,0],[0,0,1,-1],[1,1,0,0],[0,0,1,1]])/math.sqrt(2)
    return np.einsum('ij,fjk,lk->fil',transform,s,transform)


def touchstone(frequency,s,reference):
    lines=['! Prototype via coupon; input conductor 1,2 then output conductor 1,2',
           '# Hz S RI R %.12g'%reference]
    for f,network in zip(frequency,s):
        # Touchstone N>=3 uses matrix row order (two-port exception is irrelevant).
        values=['%.12g %.12g'%(v.real,v.imag) for v in network.ravel()]
        # Four physical lines per frequency for portable Touchstone 1.x readers.
        for row in range(4):lines.append(('%.12g '%f if row==0 else '  ')+' '.join(values[4*row:4*row+4]))
    return '\n'.join(lines)+'\n'


def rectangles(mask,x,y):
    active={};out=[]
    for row in range(len(y)-1):
        intervals=[];start=None
        for col,on in enumerate(list(mask[row])+[False]):
            if on and start is None:start=col
            if not on and start is not None:intervals.append((start,col));start=None
        current={}
        for interval in intervals:
            current[interval]=active.pop(interval,[x[interval[0]],x[interval[1]],y[row],y[row+1]])
            current[interval][3]=y[row+1]
        out.extend(active.values());active=current
    out.extend(active.values());return out


def export(board_path,geometry_path,settings):
    import wx
    import pcbnew as p
    app=wx.App(False);raw=board_path.read_bytes();sha=hashlib.sha256(raw).hexdigest()
    report=json.loads(geometry_path.read_text())
    if sha!=report['board_sha256']:raise ValueError('Geometry and PCB hashes differ')
    b=p.LoadBoard(str(board_path));tracks={t.m_Uuid.AsString():t for t in b.GetTracks()}
    selected=[next(e for e in path['path'] if e['kind']=='via') for path in report['paths']]
    if any(e['start_layer']!=selected[0]['start_layer'] or e['end_layer']!=selected[0]['end_layer'] for e in selected):
        raise ValueError('Pair via transitions differ')
    origin=np.mean([e['start_xy_mm'] for e in selected],axis=0)
    stack=parse_stack(raw.decode());copper=[s for s in stack if s['copper']]
    depths={s['name']:(s['z0_mm']+s['z1_mm'])/2 for s in copper}
    zorigin=depths['F.Cu'];depths={k:v-zorigin for k,v in depths.items()}
    layers={p.LayerName(l):l for l in b.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    radius=float(settings['radius_mm']);pitch=float(settings['plane_pitch_mm'])
    n=math.ceil(2*radius/pitch);x=np.linspace(-radius,radius,n+1);y=x.copy()
    planes=[]
    for name in settings['reference_layers']:
        layer=layers[name];zones=[z for z in b.Zones() if z.IsOnLayer(layer) and z.GetNetname()==settings['reference_net'] and not z.GetIsRuleArea()]
        if any(not z.IsFilled() for z in zones):raise ValueError('Reference zones require external refill')
        fills=[z.GetFilledPolysList(layer) for z in zones]
        mask=np.zeros((n,n),bool)
        for iy in range(n):
            for ix in range(n):
                q=p.VECTOR2I(p.FromMM(float(origin[0]+(x[ix]+x[ix+1])/2)),p.FromMM(float(origin[1]+(y[iy]+y[iy+1])/2)))
                mask[iy,ix]=any(poly.Contains(q) for poly in fills)
        if not mask.any():raise ValueError('Reference plane has no local copper: '+name)
        planes.append(dict(layer=name,z_mm=depths[name],rectangles_mm=rectangles(mask,x,y),
                           filled_fraction=float(mask.mean())))
    def via(t):
        if t.GetViaType()!=p.VIATYPE_THROUGH:raise ValueError('Prototype requires through vias')
        q=t.GetPosition()
        return dict(uuid=t.m_Uuid.AsString(),xy_mm=[p.ToMM(q.x)-origin[0],p.ToMM(q.y)-origin[1]],
                    drill_mm=p.ToMM(t.GetDrillValue()),pads_mm={name:p.ToMM(t.GetWidth(layer)) for name,layer in layers.items()},
                    flashed_layers=[name for name,layer in layers.items() if t.FlashLayer(layer)],
                    remove_unconnected=bool(t.GetRemoveUnconnected()))
    signal=[via(tracks[e['uuid']]) for e in selected]
    grounds=[via(t) for t in b.GetTracks() if isinstance(t,p.PCB_VIA) and t.GetNetname()==settings['reference_net']
             and np.linalg.norm(np.array([p.ToMM(t.GetPosition().x),p.ToMM(t.GetPosition().y)])-origin)<settings['return_via_radius_mm']]
    if not grounds:raise ValueError('No local return vias')
    # A crop boundary or unrelated conductor may require a larger model. Retain
    # the omitted-object inventory so this coupon cannot masquerade as full CAD.
    omitted=[]
    signalnets={path['net'] for path in report['paths']}
    for t in b.GetTracks():
        if t.GetNetname() in signalnets or t.GetNetname()==settings['reference_net']:continue
        box=t.GetBoundingBox()
        if p.ToMM(box.GetRight())>=origin[0]-radius and p.ToMM(box.GetLeft())<=origin[0]+radius and p.ToMM(box.GetBottom())>=origin[1]-radius and p.ToMM(box.GetTop())<=origin[1]+radius:
            omitted.append(dict(uuid=t.m_Uuid.AsString(),net=t.GetNetname()))
    result=dict(version=VERSION,board_sha256=sha,origin_xy_mm=origin.tolist(),settings=settings,
                stack=stack,copper_z_mm=depths,stack_z_origin_mm=zorigin,planes=planes,
                signal_vias=signal,return_vias=grounds,from_layer=selected[0]['start_layer'],to_layer=selected[0]['end_layer'],
                omitted_other_tracks_vias=omitted,
                limitations=['Native GND fills rasterized at declared pitch. Unrelated tracks/pads/power copper and original signal escapes are omitted.',
                             'Straight same-side test launches and lumped ports are assumed. No de-embedding; model includes launches and port discontinuities.',
                             'PEC conductors; barrel exterior uses assumed plating thickness. Solid PEC barrel is an exterior-field approximation, not a resistance model.',
                             'Dielectrics use native real Dk; 3D coupon is lossless-material. Plane crop/boundary and mesh must be checked before reuse.'])
    if hashlib.sha256(board_path.read_bytes()).hexdigest()!=sha:raise RuntimeError('PCB changed during export')
    return result


def probe_health(values,maximum_amplitude=100.):
    """Reject nonfinite/runaway one-volt-driven port probes, not just S ratios."""
    values=np.asarray(values)
    if not np.all(np.isfinite(values)):raise ValueError('Nonfinite raw port probe')
    peak=float(np.max(abs(values)))
    if peak>maximum_amplitude:raise ValueError('Runaway raw port probe amplitude: %g'%peak)
    total=float(np.sum(values**2))
    return dict(peak=peak,tail_energy_fraction=float(np.sum(values[int(.9*len(values)):]**2)/total) if total else 0.)


def solve_coupon(coupon,output,mesh_mm=.05,threads=4):
    import openEMS as package
    import CSXCAD
    from openEMS import openEMS
    from CSXCAD import ContinuousStructure
    started=time.monotonic();cfg=coupon['settings']
    diagnostic_ports=cfg.get('diagnostic_excited_ports')
    if diagnostic_ports is not None and (not diagnostic_ports or len(set(diagnostic_ports))!=len(diagnostic_ports) or any(p not in [1,2,3,4] for p in diagnostic_ports)):
        raise ValueError('Diagnostic ports must be distinct values from 1 through 4')
    if not math.isfinite(mesh_mm) or mesh_mm<=0:raise ValueError('Invalid mesh pitch')
    identity=dict(version=VERSION,coupon=coupon,mesh_mm=mesh_mm,backend=package.__version__,
                   csxcad=getattr(CSXCAD,'__version__','unknown'))
    if cfg.get('coupon_kind')=='native':
        from si_via_native import VERSION as native_version
        identity['native_solver_version']=native_version
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
    directory=output.resolve()/key
    report_name='diagnostic_report.json' if diagnostic_ports is not None else 'report.json'
    if (directory/report_name).exists():
        for probe in directory.glob('port*/port_ut_*'):
            probe_health(np.loadtxt(probe,comments='%')[:,1])
        r=json.loads((directory/report_name).read_text());r['cache_hit']=True;return r
    directory.mkdir(parents=True,exist_ok=True)
    (directory/'identity.json').write_text(json.dumps(identity,indent=2)+'\n')
    depths=coupon['copper_z_mm'];height=depths['B.Cu'];radius=cfg.get('domain_radius_mm',cfg['radius_mm']);fmax=cfg['fmax_hz']
    bounds=copper_bounds(coupon);layout=port_layout(coupon);kind=cfg.get('coupon_kind','via')
    axes,mesh_info=build_mesh(coupon,mesh_mm)
    frequency=np.r_[1e6,np.linspace(1e8,fmax,int(cfg.get('frequency_points',401)))]
    s=np.zeros((len(frequency),4,4),complex);diagnostics=[]
    for excited in ([p-1 for p in diagnostic_ports] if diagnostic_ports is not None else range(4)):
        time_options={}
        if 'time_step_method' in cfg:time_options['TimeStepMethod']=int(cfg['time_step_method'])
        if 'time_step_factor' in cfg:time_options['TimeStepFactor']=float(cfg['time_step_factor'])
        fdtd=openEMS(NrTS=int(cfg.get('timesteps',1000000)),EndCriteria=cfg.get('end_criteria',1e-5),
                     MaxTime=float(cfg.get('max_time_s',2e-9)),**time_options)
        fdtd.SetGaussExcite(cfg.get('excitation_center_hz',fmax/2),cfg.get('excitation_bandwidth_hz',fmax/2))
        boundary=cfg.get('boundary','MUR')
        boundaries=[boundary]*6 if isinstance(boundary,str) else boundary
        if len(boundaries)!=6:raise ValueError('Expected six boundary conditions')
        fdtd.SetBoundaryCond(boundaries)
        csx=ContinuousStructure();fdtd.SetCSX(csx);grid=csx.GetGrid();grid.SetDeltaUnit(1e-3)
        for name,axis in axes.items():grid.AddLine(name,axis)
        # Native stackup leaves the etched portion of copper layers unspecified.
        # Fill internal copper-layer gaps with declared resin, then overwrite
        # the measured dielectric slabs and PEC conductors by priority.
        resin=csx.AddMaterial('copper_layer_resin_assumption',epsilon=cfg.get('copper_layer_resin_dk',4.1))
        resin.AddBox([-radius,-radius,bounds['F.Cu'][1]],[radius,radius,bounds['B.Cu'][0]],priority=0)
        for i,item in enumerate(coupon['stack']):
            if item['copper']:continue
            for j,layer in enumerate(item['sections']):
                material=csx.AddMaterial('d_%d_%d'%(i,j),epsilon=layer['epsilon_r'])
                material.AddBox([-radius,-radius,layer['z0_mm']-coupon['stack_z_origin_mm']],
                                [radius,radius,layer['z1_mm']-coupon['stack_z_origin_mm']],priority=1)
        metal=csx.AddMetal('copper_PEC')
        if kind=='native':
            from si_via_native import add_copper
            add_copper(metal,coupon)
        for plane in (coupon['planes'] if kind!='native' else []):
            rects=plane['rectangles_mm'] if kind=='via' else [[-radius,radius,-radius,radius]]
            z0,z1=bounds[plane['layer']]
            for x0,x1,y0,y1 in rects:
                metal.AddBox([x0,y0,z0],[x1,y1,z1],priority=10)
        for v in (coupon['signal_vias']+coupon['return_vias'] if kind=='via' else []):
            x,y=v['xy_mm'];r=v['drill_mm']/2+cfg['plating_mm']
            metal.AddCylinder([x,y,bounds['F.Cu'][0]],[x,y,bounds['B.Cu'][1]],radius=r,priority=20)
            for name,diameter in v['pads_mm'].items():
                if name not in v.get('flashed_layers',v['pads_mm']):continue
                metal.AddCylinder([x,y,bounds[name][0]],[x,y,bounds[name][1]],radius=diameter/2,priority=20)
        ports=[]
        for number,description in enumerate(layout):
            v=coupon['signal_vias'][number%2];x,y=v['xy_mm'];layer=description['layer']
            z0,z1=bounds[layer];launch=cfg['launch_mm'];width=cfg['trace_width_mm']
            if kind=='via':metal.AddBox([x,y-width/2,z0],[launch,y+width/2,z1],priority=20)
            elif kind!='native' and number<2:metal.AddBox([-launch,y-width/2,z0],[launch,y+width/2,z1],priority=20)
            ports.append(fdtd.AddLumpedPort(number+1,cfg['port_ohm'],description['start'],description['stop'],
                                            'z',1. if number==excited else 0.,priority=30))
        run=directory/('port%d'%(excited+1));csx.Write2XML(str(directory/('geometry_port%d.xml'%(excited+1))))
        previous=Path.cwd()
        try:fdtd.Run(str(run),numThreads=threads,verbose=0)
        finally:os.chdir(previous)
        try:
            for number in range(1,5):
                for probe in ['port_ut_%d'%number,'port_it_%d'%number]:
                    probe_health(np.loadtxt(run/probe,comments='%')[:,1])
        except ValueError as error:
            (directory/'failure.json').write_text(json.dumps(dict(excited_port=excited+1,error=str(error),
                validated_for_channel_use=False),indent=2)+'\n')
            raise
        for port in ports:port.CalcPort(str(run),frequency,ref_impedance=cfg['port_ohm'])
        incident=ports[excited].uf_inc
        if np.min(np.abs(incident))<1e-5*np.max(np.abs(incident)):raise ValueError('Insufficient incident spectrum')
        for receiving in range(4):s[:,receiving,excited]=ports[receiving].uf_ref/incident
        tail=[]
        for number in range(1,5):
            voltage=np.loadtxt(run/('port_ut_%d'%number),comments='%')
            values=voltage[:,1];total=float(np.sum(values**2))
            tail.append(float(np.sum(values[int(.9*len(values)):]**2)/total) if total else 0.)
        diagnostics.append(dict(excited_port=excited+1,grid_nodes=mesh_info['nodes'],physical_duration_s=float(voltage[-1,0]),
                                port_voltage_tail_fraction=tail,
                                 minimum_incident_relative=float(np.min(abs(incident))/np.max(abs(incident)))))
    if diagnostic_ports is not None:
        report=dict(key=key,directory=str(directory),status='partial_excitation_diagnostic_only',
            elapsed_seconds=time.monotonic()-started,cache_hit=False,mesh=mesh_info,diagnostics=diagnostics,
            validated_for_channel_use=False,network_written=False)
        (directory/report_name).write_text(json.dumps(report,indent=2)+'\n');return report
    if not np.all(np.isfinite(s)):raise ValueError('Nonfinite S parameters')
    # Orthonormal power-wave transform: d_input,d_output,c_input,c_output.
    mixed=mixed_mode(s)
    singular=np.linalg.svd(s,compute_uv=False)[:,0];reciprocity=np.max(abs(s-s.transpose(0,2,1)),axis=(1,2))
    np.savez_compressed(directory/'network.npz',frequency_hz=frequency,s=s,mixed_mode_s=mixed)
    (directory/'network.s4p').write_text(touchstone(frequency,s,cfg['port_ohm']))
    samples=[]
    for f in [1e8,1e9,5e9,10e9]:
        index=int(np.argmin(abs(frequency-f)))
        samples.append(dict(frequency_hz=float(frequency[index]),sdd11_abs=float(abs(mixed[index,0,0])),
                            sdd21_db=float(20*np.log10(abs(mixed[index,1,0]))),scd21_abs=float(abs(mixed[index,3,0]))))
    report=dict(key=key,backend=package.__version__,mesh_mm=mesh_mm,board_sha256=coupon['board_sha256'],
                directory=str(directory.resolve()),elapsed_seconds=time.monotonic()-started,cache_hit=False,
                maximum_singular_value=float(singular.max()),maximum_reciprocity_error=float(reciprocity.max()),
                samples=samples,diagnostics=diagnostics,mesh=mesh_info,coupon_kind=kind,validated_for_channel_use=False,
                status='prototype_requires_mesh_boundary_and_port_validation',limitations=coupon['limitations'])
    (directory/'identity.json').write_text(json.dumps(identity,indent=2)+'\n')
    (directory/'report.json').write_text(json.dumps(report,indent=2)+'\n');return report


def main():
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='command',required=True)
    ex=sub.add_parser('export');ex.add_argument('--board',type=Path,required=True);ex.add_argument('--geometry',type=Path,required=True)
    ex.add_argument('--settings',type=Path,required=True);ex.add_argument('--output',type=Path,required=True)
    so=sub.add_parser('solve');so.add_argument('--coupon',type=Path,required=True);so.add_argument('--output',type=Path,required=True)
    so.add_argument('--mesh-mm',type=float,default=.05);so.add_argument('--threads',type=int,default=4)
    a=ap.parse_args()
    if a.command=='export':
        result=export(a.board,a.geometry,json.loads(a.settings.read_text()));a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(result,indent=2)+'\n');print('Exported',len(result['return_vias']),'return vias and',len(result['planes']),'reference planes')
    else:print(json.dumps(solve_coupon(json.loads(a.coupon.read_text()),a.output,a.mesh_mm,a.threads),indent=2))


if __name__=='__main__':main()
