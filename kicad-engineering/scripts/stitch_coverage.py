"""Compare XY distance to ground via centres on exactly the same qualified probes. Read-only."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def coordinates(rows):
    pts=[]
    for row in rows:
        if len(row)!=2 or not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in row):
            raise ValueError('Expected finite numeric [x, y] coordinates in mm')
        pts.append(tuple(map(float,row)))
    if not pts: raise ValueError('Empty point set')
    return pts


def coverage(probes, before, after):
    """Inputs in mm. Probe order is canonical for reproducible extrema/tie handling."""
    probes=sorted(coordinates(probes),key=lambda p:(p[1],p[0]))
    if len(set(probes))!=len(probes): raise ValueError('Repeated probe; use identical, unweighted unique XY sites')
    def one(centres):
        centres=coordinates(centres)
        ds=[math.sqrt(min((x-u)**2+(y-v)**2 for u,v in centres)) for x,y in probes]
        ranked=sorted(ds)
        def quantile(q):
            k=(len(ranked)-1)*q; lo=math.floor(k); hi=math.ceil(k)
            return round(ranked[lo]+(k-lo)*(ranked[hi]-ranked[lo]),6)
        return dict(via_count=len(centres),median_mm=quantile(.5),p95_mm=quantile(.95),
                    max_mm=round(max(ds),6),worst_xy_mm=list(probes[ds.index(max(ds))]))
    key=hashlib.sha256(json.dumps(probes,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return dict(probes=len(probes),probes_sha256=key,before=one(before),after=one(after))


def read_board(path,net):
    import pcbnew as p
    digest=lambda:hashlib.sha256(path.read_bytes()).hexdigest()
    h=digest();board=p.LoadBoard(str(path));board.BuildConnectivity()
    centres=[tuple(p.ToMM(v) for v in item.GetPosition()) for item in board.GetTracks()
             if isinstance(item,p.PCB_VIA) and item.GetViaType()==p.VIATYPE_THROUGH and item.GetNetname()==net]
    if not centres:raise ValueError(f'{path}: no through vias assigned to {net!r}')
    if digest()!=h:raise RuntimeError(f'Board changed while being measured: {path}')
    return h,centres


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--before',type=Path,required=True);ap.add_argument('--after',type=Path,required=True)
    ap.add_argument('--probes',type=Path,required=True,help='JSON {"units":"mm","points":[[x,y],...]} in native board coordinates')
    ap.add_argument('--net',required=True,help='Exact reference net name as saved in both boards')
    args=ap.parse_args();probe=json.loads(args.probes.read_text())
    if probe.get('units')!='mm':ap.error('Probe file must explicitly use mm')
    import wx
    app=wx.App(False);quiet=wx.LogNull()
    a,old=read_board(args.before,args.net);b,new=read_board(args.after,args.net)
    print(json.dumps(dict(net=args.net,before_sha256=a,after_sha256=b,**coverage(probe['points'],old,new)),indent=2,allow_nan=False))
