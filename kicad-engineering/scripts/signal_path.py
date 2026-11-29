"""Read-only physical-pin path measurement for straight, track-routed nets.

KiCad Python. Splits centreline T junctions/intersections; includes endpoint
vias and optional layer propagation/depth. Refuses cycles instead of silently
choosing their shortest path. Does not traverse components or filled zones.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from quick_models import unique_path, positive


def measure(board, net, source, sink, model):
    import pcbnew as p
    def xy(v): return (p.ToMM(v.x), p.ToMM(v.y))
    def uid(q): return q.m_Uuid.AsString()
    def key(q,l): return (round(q[0],6),round(q[1],6),int(l))
    def point(q): return p.VECTOR2I(p.FromMM(q[0]),p.FromMM(q[1]))
    tracks=[t for t in board.GetTracks() if t.GetNetname()==net and not isinstance(t,p.PCB_VIA)]
    vias=[t for t in board.GetTracks() if t.GetNetname()==net and isinstance(t,p.PCB_VIA)]
    pads={f.GetReference()+'.'+q.GetNumber():q for f in board.GetFootprints() for q in f.Pads() if q.GetNetname()==net}
    if source not in pads or sink not in pads: raise ValueError('Endpoints are not on the requested net')
    if source==sink: raise ValueError('Source and sink must differ')
    if any(isinstance(t,p.PCB_ARC) for t in tracks): raise ValueError('Arc geometry is not supported by this path extractor')
    if any(z.GetNetname()==net and not z.GetIsRuleArea() for z in board.Zones()): raise ValueError('Net contains zones; a centreline signal-path model is inappropriate')
    segments=[(xy(t.GetStart()),xy(t.GetEnd()),int(t.GetLayer()),t) for t in tracks]
    splits=[{0.,1.} for _ in segments]
    def projection(q,a,b):
        d=(b[0]-a[0],b[1]-a[1]);length2=d[0]**2+d[1]**2
        if not length2: raise ValueError('Zero-length track')
        t=((q[0]-a[0])*d[0]+(q[1]-a[1])*d[1])/length2
        distance=math.dist(q,(a[0]+t*d[0],a[1]+t*d[1]))
        return t,distance
    candidates={}
    for a,b,l,_ in segments: candidates.setdefault(l,[]).extend([a,b])
    for l in candidates:
        candidates[l].extend(xy(v.GetPosition()) for v in vias if v.IsOnLayer(l))
        candidates[l].extend(xy(q.GetPosition()) for q in pads.values() if q.IsOnLayer(l))
    for i,(a,b,l,_) in enumerate(segments):
        for q in candidates[l]:
            t,d=projection(q,a,b)
            if -1e-7<=t<=1+1e-7 and d<=1e-6: splits[i].add(max(0,min(1,t)))
        for j,(c,d,ll,_) in enumerate(segments[:i]):
            if ll!=l: continue
            u=(b[0]-a[0],b[1]-a[1]);v=(d[0]-c[0],d[1]-c[1]);cross=lambda x,y:x[0]*y[1]-x[1]*y[0]
            den=cross(u,v)
            if abs(den)<1e-14: continue
            ca=(c[0]-a[0],c[1]-a[1]);t=cross(ca,v)/den;s=cross(ca,u)/den
            if 0<=t<=1 and 0<=s<=1: splits[i].add(t);splits[j].add(s)
    edges=[];nodes=set();geometric_contacts={}
    for (a,b,l,t),ts in zip(segments,splits):
        ts=sorted(ts)
        for start,end in zip(ts,ts[1:]):
            u=key([a[k]+start*(b[k]-a[k]) for k in range(2)],l)
            v=key([a[k]+end*(b[k]-a[k]) for k in range(2)],l)
            if u==v: continue
            length=math.dist(u[:2],v[:2]);layer=p.LayerName(l)
            speed=model.get('layers',{}).get(layer,{}).get('ps_per_mm')
            delay=None if speed is None else length*positive(speed,'propagation')
            edges.append((u,v,dict(kind='track',uuid=uid(t),layer=layer,length_mm=length,delay_ps=delay)))
            nodes.update([u,v]);geometric_contacts.setdefault(u,set()).add(uid(t));geometric_contacts.setdefault(v,set()).add(uid(t))
    # A native side-touch without a centreline junction is not assigned a false
    # centreline length. Stop and require explicit cleanup/reference points.
    conn=board.GetConnectivity()
    track_ids={uid(t) for t in tracks}
    for t in tracks:
        # Connectivity returns base-class SWIG wrappers, including for vias.
        neighbours={uid(q) for q in conn.GetConnectedTracks(t) if uid(q) in track_ids}
        represented=set().union(*(ids for ids in geometric_contacts.values() if uid(t) in ids))
        if neighbours-represented: raise ValueError('Off-centre copper contact needs explicit path modelling: '+uid(t))
    stub_reports=[]
    # A via centred in a same-net SMD pad is a real layer landing even without
    # a zero-length or redundant outer-layer track. Retain the pad contact as
    # the reference point and include the barrel to the internal trace layer.
    # Off-centre annular side contacts still require explicit modelling.
    for via in vias:
        q=xy(via.GetPosition())
        for pad in pads.values():
            if not pad.HitTest(point(q)):continue
            for layer in pad.GetLayerSet().Seq():
                if p.IsCopperLayer(layer) and via.IsOnLayer(layer) and conn.IsConnectedOnLayer(via,layer):
                    nodes.add(key(q,layer))
    for via in vias:
        def layer_order(n):
            name=p.LayerName(n[2])
            return 0 if name=='F.Cu' else 1000 if name=='B.Cu' else int(name[2:].split('.')[0])
        q=xy(via.GetPosition());landings=sorted([n for n in nodes if n[:2]==key(q,0)[:2] and via.IsOnLayer(n[2])],key=layer_order)
        # Use declared stack positions, never infer depth from KiCad layer IDs.
        depths=model.get('layers',{});known=all('z_mm' in depths.get(p.LayerName(n[2]),{}) for n in landings)
        if known: landings.sort(key=lambda n:depths[p.LayerName(n[2])]['z_mm'])
        used=[]
        for u,v in zip(landings,landings[1:]):
            length=abs(depths[p.LayerName(u[2])]['z_mm']-depths[p.LayerName(v[2])]['z_mm']) if known else None
            speed=model.get('via_ps_per_mm');delay=None if length is None or speed is None else length*positive(speed,'via propagation')
            edges.append((u,v,dict(kind='via',uuid=uid(via),from_layer=p.LayerName(u[2]),to_layer=p.LayerName(v[2]),length_mm=length,delay_ps=delay)))
            if length is not None: used.append(length)
        span=model.get('board_copper_span_mm')
        stub_reports.append(dict(uuid=uid(via),landings=[p.LayerName(n[2]) for n in landings],unused_barrel_mm=max(0,span-sum(used)) if span is not None and known and len(landings)>1 else None))
    endpoint_nodes={};pad_references=[]
    declared=model.get('pad_reference_points',{})
    if set(declared)-set(pads):raise ValueError('Declared reference pad is not on the requested net')
    for name,pad in pads.items():
        contacts=[n for n in nodes if pad.IsOnLayer(n[2]) and pad.HitTest(point(n[:2]))]
        contact_count=len(contacts)
        if name in declared:
            ref=declared[name]
            selected=[n for n in contacts if list(n[:2])==[round(float(c),6) for c in ref['xy_mm']] and p.LayerName(n[2])==ref['layer']]
            if len(selected)!=1:raise ValueError('Declared pad reference is not a real centreline contact: '+name)
            contacts=selected
        elif len(contacts)>1: raise ValueError('Multiple centreline contacts within pad '+name+'; select an explicit reference plane')
        if contacts:
            endpoint_nodes[name]=contacts[0]
            pad_references.append(dict(pad=name,track_reference_xy_mm=list(contacts[0][:2]),pad_center_xy_mm=list(xy(pad.GetPosition())),at_pad_center=math.dist(contacts[0][:2],xy(pad.GetPosition()))<1e-6,
                                       explicitly_selected=name in declared,centreline_contact_count=contact_count))
    if source not in endpoint_nodes or sink not in endpoint_nodes: raise ValueError('Unrouted endpoint')
    topology=unique_path(edges,endpoint_nodes[source],endpoint_nodes[sink]);path=topology.pop('path')
    result=dict(net=net,source=source,sink=sink,topology=topology,pad_references=pad_references,via_stubs=stub_reports,
                metric='Track centreline between reported pad contact points; barrel distance separate; no pad/package field solution')
    if path is None: return dict(result,status='ambiguous_cycle',tuning_ready=False)
    selected=[];cursor=endpoint_nodes[source]
    for i in path:
        u,v,metadata=edges[i]
        end=v if cursor==u else u
        selected.append(dict(metadata,start_xy_mm=list(cursor[:2]),end_xy_mm=list(end[:2]),
                             start_layer=p.LayerName(cursor[2]),end_layer=p.LayerName(end[2])))
        cursor=end
    ts=[e for e in selected if e['kind']=='track'];vs=[e for e in selected if e['kind']=='via']
    planar=sum(e['length_mm'] for e in ts)
    barrel=sum(e['length_mm'] for e in vs) if all(e['length_mm'] is not None for e in vs) else None
    delay=sum(e['delay_ps'] for e in selected) if all(e['delay_ps'] is not None for e in selected) else None
    package=model.get('package_delay_ps',{})
    total=None if delay is None or source not in package or sink not in package else delay+positive(package[source],'source package delay',True)+positive(package[sink],'sink package delay',True)
    result.update(status='measured',path=selected,planar_length_mm=planar,barrel_length_mm=barrel,board_delay_ps=delay,total_delay_ps=total,
                  tuning_ready=not topology['branches'] and not topology['off_path_edges'] and total is not None)
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',type=Path,required=True);ap.add_argument('--net',required=True)
    ap.add_argument('--source',required=True);ap.add_argument('--sink',required=True)
    ap.add_argument('--model',type=Path);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();import wx;import pcbnew as p
    app=wx.App(False);h=hashlib.sha256(a.board.read_bytes()).hexdigest();b=p.LoadBoard(str(a.board));b.BuildConnectivity()
    model=json.loads(a.model.read_text()) if a.model else {}
    report=measure(b,a.net,a.source,a.sink,model);report.update(board_sha256=h,model=model)
    if hashlib.sha256(a.board.read_bytes()).hexdigest()!=h: raise RuntimeError('Board changed during measurement')
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['path','model','via_stubs','pad_references']},indent=2))
    if report['status']!='measured': raise SystemExit(2)


if __name__=='__main__':main()
