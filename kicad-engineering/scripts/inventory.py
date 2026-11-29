"""Read-only KiCad geometry/connectivity inventory; no routing or board saves.

Run with KiCad Python: --board FILE --baseline FILE --output DIRECTORY.
Writes geometry.json and summary.json only, outside the design input directory.
Connectivity groups below use pads/tracks/vias, not filled-zone islands.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path

import pcbnew as p
import wx


def uid(item):
    return item.m_Uuid.AsString()


def mm(point):
    return [p.ToMM(point.x), p.ToMM(point.y)]


def footprint(f):
    return dict(uuid=uid(f), ref=f.GetReference(), value=f.GetValue(),
                library=str(f.GetFPID().GetLibNickname()), name=str(f.GetFPID().GetLibItemName()),
                xy=mm(f.GetPosition()), angle=f.GetOrientationDegrees(), layer=int(f.GetLayer()))


def track(t):
    via=isinstance(t,p.PCB_VIA)
    d=dict(uuid=uid(t), net=t.GetNetname(), layer=int(t.GetLayer()),
           start=mm(t.GetStart()), end=mm(t.GetEnd()),
           width=p.ToMM(t.GetWidth(p.F_Cu) if via else t.GetWidth()),
           kind='via' if via else 'arc' if isinstance(t,p.PCB_ARC) else 'track')
    if via:
        d.update(drill=p.ToMM(t.GetDrillValue()),via_type=int(t.GetViaType()),
                 through_via=t.GetViaType()==p.VIATYPE_THROUGH)
    else:
        d['length']=p.ToMM(t.GetLength())
        if isinstance(t,p.PCB_ARC):d['mid']=mm(t.GetMid())
    return d


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',type=Path,required=True)
    ap.add_argument('--baseline',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();app=wx.App(False)
    before=hashlib.sha256(a.board.read_bytes()).hexdigest()
    b=p.LoadBoard(str(a.board));old=p.LoadBoard(str(a.baseline));b.BuildConnectivity()
    pro=a.board.with_suffix('.kicad_pro')
    classes=json.loads(pro.read_text()).get('net_settings',{}).get('netclass_assignments',{}) if pro.exists() else {}
    # Explicit assignments are report labels only; KiCad DRC resolves pattern rules.
    oldtracks={uid(t):track(t) for t in old.GetTracks()}
    tracks=[track(t) for t in b.GetTracks()]
    for t in tracks:t['change']='added' if t['uuid'] not in oldtracks else 'same' if t==oldtracks[t['uuid']] else 'modified'
    fps=[footprint(f) for f in b.GetFootprints()];oldfps={f.GetReference():footprint(f) for f in old.GetFootprints()}
    moved=[dict(before=oldfps[f['ref']],after=f) for f in fps if f['ref'] in oldfps and f!=oldfps[f['ref']]]
    pads=[];netpads=defaultdict(list);objects={uid(t):t for t in b.GetTracks()}
    for f in b.GetFootprints():
        for q in f.Pads():
            bb=q.GetBoundingBox()
            pads.append(dict(uuid=uid(q),ref=f.GetReference(),number=q.GetNumber(),net=q.GetNetname(),
                             xy=mm(q.GetPosition()),size=mm(q.GetSize()),angle=q.GetOrientationDegrees(),
                             layer=int(f.GetLayer()),bbox=[p.ToMM(bb.GetX()),p.ToMM(bb.GetY()),p.ToMM(bb.GetRight()),p.ToMM(bb.GetBottom())]))
            netpads[q.GetNetname()].append(q);objects[uid(q)]=q
    bynet=defaultdict(list)
    for t in tracks:bynet[t['net']].append(t)
    conn=b.GetConnectivity();nets=[]
    for net,qs in sorted(netpads.items()):
        if not net:continue
        groups=[];seen=set()
        for q in qs:
            if uid(q) in seen:continue
            todo=[q];group=[]
            while todo:
                obj=todo.pop();key=uid(obj)
                if key in seen:continue
                seen.add(key)
                if isinstance(obj,p.PAD):group.append(obj.GetParentFootprint().GetReference()+'.'+obj.GetNumber())
                todo.extend(objects[uid(x)] for x in list(conn.GetConnectedPads(obj))+list(conn.GetConnectedTracks(obj)) if uid(x) in objects and x.GetNetname()==net)
            groups.append(sorted(group))
        ts=bynet[net];layers=defaultdict(float)
        for t in ts:
            if t['kind']!='via':layers[str(t['layer'])]+=t['length']
        assigned=classes.get(net,['Default'])
        netclass=assigned if isinstance(assigned,str) else assigned[0] if assigned else 'Default'
        nets.append(dict(net=net,netclass=netclass,groups=groups,connected=len(groups)==1,
                         pads=len(qs),length_mm=sum(layers.values()),layers=dict(layers),
                         vias=sum(t['kind']=='via' for t in ts),segments=sum(t['kind']!='via' for t in ts)))
    vip=[]
    for t in b.GetTracks():
        if not isinstance(t,p.PCB_VIA):continue
        for q in netpads[t.GetNetname()]:
            if q.HitTest(t.GetPosition()):
                f=q.GetParentFootprint()
                vip.append(dict(via=uid(t),net=t.GetNetname(),ref=f.GetReference(),pad=q.GetNumber(),
                                footprint=str(f.GetFPID().GetLibItemName()),xy=mm(t.GetPosition()),
                                inherited=uid(t) in oldtracks))
    geometry=dict(board_sha256=before,footprints=fps,pads=pads,tracks=tracks,nets=nets,
                  layers={str(l):b.GetLayerName(l) for l in b.GetEnabledLayers().Seq() if p.IsCopperLayer(l)},
                  via_centers_in_pads=vip)
    stats=defaultdict(lambda:dict(total=0,connected=0,partial=0,untouched=0,layers=defaultdict(float)))
    for n in nets:
        if n['netclass']=='Default':continue
        s=stats[n['netclass']];s['total']+=1;s['connected']+=n['connected']
        s['partial']+=not n['connected'] and n['length_mm']>5
        s['untouched']+=not n['connected'] and n['length_mm']<=5
        for l,x in n['layers'].items():s['layers'][l]+=x
    summary=dict(board_sha256=before,baseline_sha256=hashlib.sha256(a.baseline.read_bytes()).hexdigest(),
                 tracks=len(tracks),vias=sum(t['kind']=='via' for t in tracks),footprints=len(fps),zones=len(list(b.Zones())),
                 native_unconnected=conn.GetUnconnectedCount(False),class_stats=dict(stats),
                 track_changes=dict(Counter((t['kind']+'_'+t['change']) for t in tracks)),
                 removed_tracks=dict(Counter(t['kind'] for k,t in oldtracks.items() if k not in {x['uuid'] for x in tracks})),
                 changed_footprints=moved,via_centers_in_pads=vip)
    a.output.mkdir(parents=True,exist_ok=True)
    for name,data in [('geometry',geometry),('summary',summary)]:
        (a.output/(name+'.json')).write_text(json.dumps(data,indent=2)+'\n')
    if hashlib.sha256(a.board.read_bytes()).hexdigest()!=before:raise RuntimeError('Input changed during analysis')
    print(json.dumps({k:v for k,v in summary.items() if k not in ['changed_footprints','via_centers_in_pads']},indent=2))
    print('Changed footprints:',[(r['after']['ref'],r['before']['xy'],r['after']['xy']) for r in moved])


if __name__=='__main__':main()
