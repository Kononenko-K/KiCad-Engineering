"""Read-only PCB pair -> cached stripline sections -> conditional scalar channel.

Supported extraction: equal-width parallel internal traces between immediately
adjacent ground planes. All other regions require explicit scenario fallbacks;
their lengths, coordinates and reasons remain visible in the output.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import time
import numpy as np
from signal_path import measure
from si_cross_section import parse_stack, stripline_spec, coated_spec, solve
from si_losses import attach
from quick_models import positive


def extract(board, board_text, cfg, cache):
    import pcbnew as p
    started=time.monotonic(); stack=parse_stack(board_text)
    copper={s['name']:s for s in stack if s['copper']}
    depths={name:dict(z_mm=(s['z0_mm']+s['z1_mm'])/2) for name,s in copper.items()}
    span=max(s['z_mm'] for s in depths.values())-min(s['z_mm'] for s in depths.values())
    pathmodel=dict(layers=depths,board_copper_span_mm=span)
    paths=[measure(board,c['net'],c['source'],c['sink'],pathmodel) for c in cfg['conductors']]
    if len(paths)!=2 or cfg['conductors'][0]['net']==cfg['conductors'][1]['net']:
        raise ValueError('Two distinct pair conductors are required')
    for path in paths:
        if path['status']!='measured' or path['topology']['branches'] or path['topology']['off_path_edges']:
            raise ValueError('Pair paths must be unique and branch-free')
    pitch=positive(cfg.get('sample_pitch_mm',.1),'longitudinal sampling')
    guard=positive(cfg.get('discontinuity_guard_mm',.3),'discontinuity guard')
    for f in cfg['fallback'].values():
        positive(f['z_diff_ohm'],'fallback impedance'); positive(f['ps_per_mm'],'fallback delay')
    if sum(e['length_mm']/pitch for e in paths[0]['path'] if e['kind']=='track')>20000:
        raise ValueError('Longitudinal sample budget exceeds 20000')
    native={t.m_Uuid.AsString():t for t in board.GetTracks()}
    layers={p.LayerName(l):l for l in board.GetEnabledLayers().Seq() if p.IsCopperLayer(l)}
    pairnets={c['net'] for c in cfg['conductors']}; ground=cfg['reference_net']
    fills={}; obstacles={}; pair_shapes={}
    for name,layer in layers.items():
        zones=[z for z in board.Zones() if z.IsOnLayer(layer) and not z.GetIsRuleArea()]
        if any(not z.IsFilled() for z in zones): raise ValueError('Refill board externally before extraction')
        fills[name]=[z.GetFilledPolysList(layer) for z in zones if z.GetNetname()==ground]
        # Filled polygons and effective native shapes include foreign pads/vias.
        objects=[t for t in board.GetTracks() if t.IsOnLayer(layer) and t.GetNetname() not in pairnets]
        objects += [pad for f in board.GetFootprints() for pad in f.Pads()
                    if pad.IsOnLayer(layer) and pad.GetNetname() not in pairnets]
        entries=[]
        for q in objects:
            box=q.GetBoundingBox()
            entries.append((p.ToMM(box.GetLeft()),p.ToMM(box.GetTop()),p.ToMM(box.GetRight()),
                            p.ToMM(box.GetBottom()),q.GetEffectiveShape(layer),q.m_Uuid.AsString()))
        obstacles[name]=(entries,[(z.GetFilledPolysList(layer),z.m_Uuid.AsString()) for z in zones])
        pair_items=[t for t in board.GetTracks() if t.IsOnLayer(layer) and t.GetNetname() in pairnets]
        pair_items += [pad for f in board.GetFootprints() for pad in f.Pads()
                       if pad.IsOnLayer(layer) and pad.GetNetname() in pairnets]
        pair_shapes[name]=[(q.GetEffectiveShape(layer),q.m_Uuid.AsString()) for q in pair_items]
    def point(q): return p.VECTOR2I(p.FromMM(float(q[0])),p.FromMM(float(q[1])))
    def coverage(name, q): return any(f.Contains(point(q)) for f in fills[name])
    def nearby(name, q, radius):
        entries,zones=obstacles[name]; v=point(q)
        return ([uid for x0,y0,x1,y1,shape,uid in entries
                 if x0-radius<=q[0]<=x1+radius and y0-radius<=q[1]<=y1+radius
                 and shape.Collide(v,p.FromMM(float(radius)))]+
                [uid for poly,uid in zones if poly.Contains(v)])
    def geometry(edge):
        a=np.array(edge['start_xy_mm']); b=np.array(edge['end_xy_mm']); length=np.linalg.norm(b-a)
        return a,b,(b-a)/length,float(length)
    partner=[e for e in paths[1]['path'] if e['kind']=='track']
    # Pad/via regions and every polyline vertex are marked; a bend is not a
    # uniform section even if its local tangent happens to have a partner.
    landmarks={name:[] for name in layers}
    for path in paths:
        for e in path['path']:
            if e['kind']=='track':
                landmarks[e['layer']].extend([np.array(e['start_xy_mm']),np.array(e['end_xy_mm'])])
    sections={}; samples=[]; elements=[]; reason_lengths=Counter(); modeled=0.; fallback=0.
    fallback_cfg=cfg['fallback']; total_delay=0.
    def append(element, provenance):
        nonlocal total_delay
        element=dict(element,provenance=provenance); total_delay+=element.get('delay_ps',0)
        # Merge identical adjacent line sections to keep FFT cascade small.
        if elements and element['type']=='line' and elements[-1]['provenance']==provenance and elements[-1]['z0_ohm']==element['z0_ohm']:
            for field in ['delay_ps','r_ohm','length_mm']: elements[-1][field]+=element.get(field,0)
        else: elements.append(element)
    via_inventory=[]
    for e in paths[0]['path']:
        if e['kind']=='via':
            t=native[e['uuid']]; length=e['length_mm']; f=fallback_cfg['via']
            if length is None: raise ValueError('Via depth unavailable')
            append(dict(type='line',z0_ohm=float(f['z_diff_ohm']),delay_ps=length*float(f['ps_per_mm']),
                        r_ohm=0.,length_mm=length),'assumed_via:'+e['uuid'])
            via_inventory.append(dict(uuid=e['uuid'],used_barrel_mm=length,drill_mm=p.ToMM(t.GetDrillValue()),
                                      diameter_mm=p.ToMM(t.GetWidth(p.F_Cu)),model='explicit assumed differential line; no pad/antipad/stub parasitics'))
            continue
        name=e['layer']; a,b,direction,length=geometry(e); normal=np.array([-direction[1],direction[0]])
        width=p.ToMM(native[e['uuid']].GetWidth()); count=max(1,math.ceil(length/pitch)); ds=length/count
        for index in range(count):
            q=a+(index+.5)*ds*direction; reasons=[]; candidates=[]
            for other in partner:
                if other['layer']!=name: continue
                aa,bb,dd,ll=geometry(other)
                if abs(float(np.dot(dd,direction)))<.999999: continue
                u=float(np.dot(q-aa,dd))
                if 0<=u<=ll:
                    qp=aa+u*dd; distance=float(np.linalg.norm(q-qp))
                    candidates.append((distance,other,qp))
            spec=None; partner_uuid=None; gap=None; obstructions=[]; reference_misses=[]
            if not candidates: reasons.append('no_parallel_partner')
            else:
                distance,other,qp=min(candidates,key=lambda x:x[0]); partner_uuid=other['uuid']
                other_width=p.ToMM(native[partner_uuid].GetWidth()); gap=distance-(width+other_width)/2
                if gap<=0 or gap>float(cfg.get('maximum_pair_gap_mm',.4)): reasons.append('gap_outside_supported_range')
                elif abs(width-other_width)>1e-6: reasons.append('unequal_widths')
                else:
                    try: spec=stripline_spec(stack,name,round(width,6),round(gap,4))
                    except ValueError:
                        if name=='F.Cu' and cfg.get('soldermask'):
                            spec=coated_spec(stack,name,round(width,6),round(gap,4),cfg['soldermask'])
                        else: reasons.append('outer_layer')
            if any(float(np.linalg.norm(q-v))<guard for v in landmarks[name]): reasons.append('bend_pad_or_via_region')
            if spec:
                # Screen a transverse window, not only the track centre. This
                # detects sampled plane holes and nearby copper; it is not an
                # AC return-path or interplane-connectivity proof.
                radius=3*spec.get('screen_height_mm',spec['height_mm']); center=(q+qp)/2
                extra=[uid for shape,uid in pair_shapes[name] if uid not in [e['uuid'],partner_uuid]
                       and shape.Collide(point(center),p.FromMM(float(radius+distance/2)))]
                if extra: reasons.append('additional_pair_copper'); obstructions.extend(extra)
                halfspan=distance/2+width/2+radius
                for offset in np.linspace(-halfspan,halfspan,max(3,math.ceil(2*halfspan/pitch)+1)):
                    probe=center+offset*normal
                    for ref in spec['references']:
                        if not coverage(ref,probe): reference_misses.append(ref)
                    obstructions.extend(nearby(name,probe,pitch/2))
                if reference_misses: reasons.append('sampled_reference_gap')
                if obstructions: reasons.append('nearby_copper')
            if not reasons:
                key=json.dumps(spec,sort_keys=True)
                if key not in sections:
                    sections[key]=solve(spec,float(cfg.get('section_pitch_mm',.008)),cache=cache)
                result=sections[key]; impedance=result['z_diff_ohm']; delay=ds*result['delay_ps_mm']
                resistance=2*1.724e-8*ds/(width*spec['thickness_mm'])*1000
                provenance='section:'+result['key']; modeled+=ds
            else:
                f=fallback_cfg['planar']; impedance=float(f['z_diff_ohm']); delay=ds*float(f['ps_per_mm'])
                resistance=0.; provenance='assumed_planar:'+name; fallback+=ds
                for reason in set(reasons): reason_lengths[reason]+=ds
            element=dict(type='line',z0_ohm=impedance,delay_ps=delay,r_ohm=resistance,length_mm=ds)
            if not reasons and cfg.get('losses'):
                element['loss_model']=attach(result,cfg['losses'])
                element['r_ohm']=0. # DC is included in the causal metal model.
            append(element,provenance)
            samples.append(dict(uuid=e['uuid'],partner_uuid=partner_uuid,layer=name,xy_mm=q.tolist(),length_mm=ds,
                                start_xy_mm=(q-ds*direction/2).tolist(),end_xy_mm=(q+ds*direction/2).tolist(),
                                width_mm=width,gap_mm=gap,reasons=reasons,
                                reference_misses=sorted(set(reference_misses)),nearby_objects=sorted(set(obstructions)),
                                section=provenance))
    channel=dict(cfg['electrical']); channel['mode']='differential'; channel['elements']=elements
    report=dict(stackup=stack,paths=paths,sections=list(sections.values()),samples=samples,
                geometry_modeled_planar_mm=modeled,assumed_planar_mm=fallback,
                geometry_modeled_planar_fraction=modeled/(modeled+fallback),
                reason_lengths_mm=dict(reason_lengths),via_inventory=via_inventory,
                planar_skew_mm=paths[1]['planar_length_mm']-paths[0]['planar_length_mm'],
                channel_delay_ps=total_delay,elapsed_seconds=time.monotonic()-started,
                limitations=['Channel uses ordered first-conductor path length; second path establishes gap and reports skew. Scalar reduction does not simulate skew-to-common-mode conversion.',
                             'Only equal-width parallel internal striplines are extracted. Plane coverage and foreign-copper screens are sampled, and do not prove plane connectivity or AC return quality.',
                             'Outer escapes, bends, near pads/vias, plane gaps and nearby copper use explicitly declared fallback lines. Lengths and reasons are retained; fallback results are sensitivity scenarios.',
                             'Via barrel geometry and unused stubs are inventoried; via impedance/delay are scenario inputs. Pad/antipad capacitance, stub resonances and return inductance are not extracted.',
                             'Optional causal dielectric and surface-current loss models apply only to extracted sections; fallback lines do not inherit these losses. Mask profile/material inputs are explicit assumptions. No roughness, all-frequency MQS, package models, nonlinear clamps or crosstalk.'])
    report['loss_model_enabled']=bool(cfg.get('losses'))
    report['mask_model_enabled']=bool(cfg.get('soldermask'))
    return report,channel


def coverage_svg(path,report):
    """Physical XY coverage map, not an impedance field or a board render."""
    points=[e[k] for pth in report['paths'] for e in pth['path'] for k in ['start_xy_mm','end_xy_mm']]
    xmin,ymin=np.min(points,axis=0); xmax,ymax=np.max(points,axis=0)
    scale=min(1080/max(xmax-xmin,.1),510/max(ymax-ymin,.1))
    def xy(q): return (60+(q[0]-xmin)*scale,100+(q[1]-ymin)*scale)
    parts=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 700">',
           '<rect width="1200" height="700" fill="white"/>',
           '<text x="35" y="28" font-size="20">Physical path: geometry coverage of scalar SI model</text>',
           '<text x="35" y="54" font-size="16">Green: extracted stripline; orange: explicit fallback; grey: partner; blue circles: assumed vias</text>',
           f'<text x="35" y="675" font-size="15">Extracted planar length: {report["geometry_modeled_planar_fraction"]:.1%}; coordinates in PCB XY orientation; not a field heatmap</text>']
    for edge in report['paths'][1]['path']:
        a=xy(edge['start_xy_mm']); b=xy(edge['end_xy_mm'])
        parts.append(f'<path d="M {a[0]} {a[1]} L {b[0]} {b[1]}" fill="none" stroke="#aaa" stroke-width="2"/>')
    for s in report['samples']:
        a=xy(s['start_xy_mm']); b=xy(s['end_xy_mm']); color='#d78014' if s['reasons'] else '#168c50'
        parts.append(f'<path d="M {a[0]} {a[1]} L {b[0]} {b[1]}" stroke="{color}" stroke-width="4"/>')
    for edge in report['paths'][0]['path']:
        if edge['kind']=='via':
            x,y=xy(edge['start_xy_mm']);parts.append(f'<circle cx="{x}" cy="{y}" r="7" fill="none" stroke="#186bbc" stroke-width="2"/>')
    parts.append('</svg>');path.write_text('\n'.join(parts))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',type=Path,required=True); ap.add_argument('--config',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True); ap.add_argument('--cache',type=Path,required=True)
    args=ap.parse_args(); started=time.monotonic(); import wx; import pcbnew as p
    app=wx.App(False); raw=args.board.read_bytes(); before=hashlib.sha256(raw).hexdigest()
    cfg=json.loads(args.config.read_text()); board=p.LoadBoard(str(args.board)); board.BuildConnectivity()
    report,channel=extract(board,raw.decode(),cfg,args.cache)
    if hashlib.sha256(args.board.read_bytes()).hexdigest()!=before: raise RuntimeError('PCB changed during extraction')
    report.update(board_sha256=before,config=cfg,config_sha256=hashlib.sha256(args.config.read_bytes()).hexdigest(),
                  total_seconds_including_load=time.monotonic()-started)
    channel['geometry_provenance']=dict(board_sha256=before,report='geometry.json',
        extracted_planar_fraction=report['geometry_modeled_planar_fraction'],conditional_fallbacks=True)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'geometry.json').write_text(json.dumps(report,indent=2)+'\n')
    (args.output/'channel.json').write_text(json.dumps(channel,indent=2)+'\n')
    coverage_svg(args.output/'coverage.svg',report)
    print(json.dumps({k:report[k] for k in ['board_sha256','geometry_modeled_planar_fraction','reason_lengths_mm','channel_delay_ps','elapsed_seconds']},indent=2))


if __name__=='__main__': main()
