"""Multi-source track routing between exact points or land polygons on a frozen face.

All distances in mm. `field` is the *legal centreline field*, already eroded
for track half-width, electrical clearance and reference. No CAD bindings.
Returns only a swept, simple witness (never an unverified grid diagonal).
"""
import math
import numpy as np,shapely as sh
from scipy import ndimage
from shapely.geometry import Point,LineString
from backend import require_slow

class FaceGrid:
    def __init__(self,engine,bounds,pitch):
        self.engine=engine;self.dt=pitch;x,y,xx,yy=bounds;self.xs=xs=np.arange(x,xx+pitch*.01,pitch);self.ys=ys=np.arange(y,yy+pitch*.01,pitch);self.w=len(xs);self.h=len(ys);self.X,self.Y=np.meshgrid(xs,ys);self.zeros=np.zeros((len(ys),len(xs)),np.uint8);self.via=np.full_like(self.zeros,-1,dtype=np.int16)
    def route(self,field,ends,net,policy,*,soft=None,cap=200000,trim=.10):
        require_slow(net,policy,'slow_signal',False);assert len(ends)==2;W,H=self.w,self.h;dt=self.dt;X,Y=self.X,self.Y;pt=lambda k:(round(float(X.flat[k]),6),round(float(Y.flat[k]),6));sh.prepare(field);ok=sh.contains_xy(field,X,Y);occ=np.where(ok,0,-1).astype(np.int16);ends0=[]
        for geom in ends:
            if geom.geom_type=='Point':
                p=geom.coords[0];keys=[int(k) for k in np.flatnonzero(ok&((X-p[0])**2+(Y-p[1])**2<=(2.4*dt)**2)) if field.covers(LineString([p,pt(k)]))]
            else:
                sh.prepare(geom);keys=np.flatnonzero(ok&sh.contains_xy(geom,X,Y)).tolist()
            if not keys:return None
            ends0.append(keys)
        if set(ends0[0])&set(ends0[1]):return None
        # A soft clearance cost keeps the detailed walk off the edges before
        # path compression; a true neck narrower than the preference is legal.
        budget=min(cap,H*W*2);dist=ndimage.distance_transform_edt(ok)*dt;penalty=np.clip(np.rint(5*(1-np.minimum(1,dist/.15))),0,250).astype(np.uint8)
        if soft is not None:penalty=np.minimum(250,penalty.astype(np.int16)+soft).astype(np.uint8)
        output=np.empty(W*H,np.int32)
        for _ in range(5):
            rc,_=self.engine.wave(net=net,allowed_slow_nets=policy,routing_class='slow_signal',controlled_impedance=False,w=W,h=H,costs=[1],occ=occ,via=self.via,penalty=penalty,via_penalty=self.zeros,via_cost=200,groups=ends0,budget=budget,output=output)
            if rc<2:return None
            ks=output[:rc];ps=[pt(k) for k in ks];short=LineString(ps).simplify(1.e-7)
            if field.covers(short):break
            bad=next(((int(i),int(j)) for i,j in zip(ks,ks[1:]) if not field.covers(LineString([pt(i),pt(j)]))),None)
            if not bad:return None
            block=bad[0] if bad[0] not in ends0[0] else bad[1];occ.flat[block]=-1
        else:return None
        points=[p for p in short.coords];
        if ends[0].geom_type=='Point':points.insert(0,ends[0].coords[0])
        if ends[1].geom_type=='Point':points.append(ends[1].coords[0])
        line=LineString(points).simplify(1.e-7);limit=field.intersection(line.buffer(trim));sh.prepare(limit);points=list(line.coords);out=[points[0]];i=0
        while i<len(points)-1:
            j=next((j for j in range(len(points)-1,i,-1) if limit.covers(LineString([points[i],points[j]]))),i+1);out.append(points[j]);i=j
        result=LineString(out);return result if result.is_simple and field.covers(result) and all(g.covers(Point(q)) for g,q in zip(ends,[out[0],out[-1]])) else None
