"""Immutable integer contour packets; the sheet solver below needs no pcbnew imports.

One Scene reader per native thread, one frozen Packet per board. No native board
pointer, refcounted SWIG view or serialized CAD file is used as a cache entry.
"""
import ctypes as C
import math, threading
from array import array
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

I=C.c_int; V=C.c_void_p; P=C.POINTER(I)
def library(path):
    dll=C.CDLL(str(path)); dll.copper_error.restype=C.c_char_p
    dll.copper_pack.argtypes=[C.c_char_p,I,V,I,I,I];dll.copper_pack.restype=I
    dll.copper_scene.restype=V;dll.copper_free.argtypes=[V];dll.copper_free.restype=None
    dll.copper_add.argtypes=[V,C.c_char_p,I];dll.copper_add.restype=I
    dll.copper_wkb.argtypes=[C.c_char_p,I,C.POINTER(V)];dll.copper_wkb.restype=I
    dll.copper_sheet.argtypes=[V,C.c_char_p,I,C.c_char_p,I,C.c_char_p,I,C.POINTER(P)];dll.copper_sheet.restype=I
    dll.copper_cuts.argtypes=[I,C.c_char_p,I,C.c_char_p,I,V,V,V];dll.copper_cuts.restype=I
    return dll

def checked(dll,rc):
    if rc<0:raise ValueError(dll.copper_error().decode())
    return rc

def wkb(dll,data):
    ptr=V();n=checked(dll,dll.copper_wkb(data,len(data)//4,C.byref(ptr)));return C.string_at(ptr,n)

def pack(dll,poly):
    if poly.ArcCount():raise ValueError('Native contour contains arcs; use the reference verifier')
    n=poly.TotalVertices();count=poly.OutlineCount()
    if not count:return b''
    s=poly.Format(False).encode('ascii');cap=3*n;buf=(I*cap)();size=checked(dll,dll.copper_pack(s,len(s),buf,cap,count,n))
    return C.string_at(buf,size*4)

class Packet:
    def __init__(self,board,roots,dll):
        import pcbnew as p
        self.layers=list(board.GetEnabledLayers().CuStack()); self.raw=[];intern={};self.box=[]
        self.holes=defaultdict(list);self.fills=defaultdict(list);self.lands=defaultdict(list);self.items={n:{} for n in roots};self.unfractured=0
        def store(g):
            data=pack(dll,g)
            if not data:return None
            ix=intern.get(data)
            if ix is None:
                ix=len(self.raw);intern[data]=ix;self.raw.append(data);bb=g.BBox();self.box.append((bb.GetLeft(),bb.GetTop(),bb.GetRight(),bb.GetBottom()))
            return ix
        zones=list(board.Zones());items=list(board.GetTracks())+list(board.GetDrawings());self.fp_count=0
        for fp in board.GetFootprints():
            self.fp_count+=1;items.extend(fp.Pads());items.extend(fp.GraphicalItems());zones.extend(fp.Zones())
        for t in items:
            pad=isinstance(t,p.PAD);via=isinstance(t,p.PCB_VIA);drilled=via or pad
            if not hasattr(t,'GetNetname'):continue
            n=t.GetNetname();uid=t.m_Uuid.AsString()
            if drilled:
                hole=t.GetEffectiveHoleShape()
                if hole and hole.GetWidth()>0:
                    g=p.SHAPE_POLY_SET();hole.TransformToPolygon(g,1,p.ERROR_OUTSIDE);ix=store(g)
                    if ix is None:raise ValueError('empty drill')
                    for ll in self.layers:
                        if pad or t.IsOnLayer(ll):self.holes[ll].append(ix)
            if n not in roots or not (pad or isinstance(t,(p.PCB_TRACK,p.PCB_SHAPE))):continue
            pos=t.GetPosition();row=dict(xy=[p.ToMM(pos.x),p.ToMM(pos.y)],barrel=via or bool(pad and t.GetDrillSize().x and t.GetAttribute()==p.PAD_ATTRIB_PTH),via=via)
            if pad:
                f=t.GetParentFootprint();row.update(ref=f.GetReference(),pad=f.GetReference()+'.'+t.GetNumber(),mounting=f.GetLayer())
            self.items[n][uid]=row
            # NORMAL padstacks share their shape across flashed layers. Flashing
            # itself is layer-dependent even for NORMAL. Never treat an unflashed
            # layer as a land. Non-normal/custom pads use the layer-specific API.
            common=via and t.Padstack().Mode()==p.PADSTACK.MODE_NORMAL;prev=None
            for ll in self.layers:
                if not t.IsOnLayer(ll) or (drilled and not t.FlashLayer(ll)):continue
                if not common or prev is None:
                    g=p.SHAPE_POLY_SET();t.TransformShapeToPolygon(g,ll,0,1,p.ERROR_INSIDE);prev=store(g)
                if prev is not None:self.lands[n,ll].append((uid,prev))
        for z in zones:
            n=z.GetNetname()
            if n not in roots or z.GetIsRuleArea():continue
            if not z.IsFilled():raise ValueError('unfilled zone '+z.m_Uuid.AsString())
            for ll in self.layers:
                if not z.IsOnLayer(ll):continue
                g=p.SHAPE_POLY_SET(z.GetFilledPolysList(ll));area=g.Area();g.Unfracture();self.unfractured+=1
                per=sum(g.COutline(i).Length() for i in range(g.OutlineCount()))
                if abs(g.Area()-area)>max(1e4,per*2+2):raise ValueError('unfracture area changed')
                ix=store(g)
                if ix is not None:self.fills[n,ll].append(ix)

class Worker:
    def __init__(self,dll):
        self.dll=dll;self.scene=dll.copper_scene();self.handles={}
        if not self.scene:raise MemoryError()
    def close(self):
        if self.scene:self.dll.copper_free(self.scene);self.scene=None
    def ids(self,raw):
        vals=array('i');assert vals.itemsize==4
        for g in raw:
            k=self.handles.get(g)
            if k is None:k=checked(self.dll,self.dll.copper_add(self.scene,g,len(g)//4));self.handles[g]=k
            vals.append(k)
        return vals.tobytes()
    def sheet(self,holes,fill,lands):
        ptr=P();args=[]
        for rows in (holes,fill,lands):args.extend([self.ids(rows),len(rows)])
        n=checked(self.dll,self.dll.copper_sheet(self.scene,*args,C.byref(ptr)));v=list(ptr[:n]);k=v[0];assert n>=1+k and (n-k-1)%2==0
        return tuple(v[1:k+1]),tuple(zip(v[k+1::2],v[k+2::2]))

class Offline:
    def __init__(self,dll,threads=4):
        self.dll=dll;self.threads=threads;self.cache={};self.timings={}
    def analyze(self,packet,roots):
        import time
        start=time.perf_counter();jobs=[];self.hits=0
        for net in roots:
            for layer in packet.layers:
                f=packet.fills[net,layer];rows=packet.lands[net,layer];v=[ix for _,ix in rows];obs=f+v
                if not obs:continue
                boxes=[packet.box[ix] for ix in obs];x=min(q[0] for q in boxes);y=min(q[1] for q in boxes);xx=max(q[2] for q in boxes);yy=max(q[3] for q in boxes)
                h=[i for i in packet.holes[layer] if (lambda b:b[2]>=x and b[0]<=xx and b[3]>=y and b[1]<=yy)(packet.box[i])];key=tuple(tuple(packet.raw[i] for i in l) for l in (h,f,v));jobs.append((net,layer,rows,key));self.hits+=key in self.cache
        # Heavy layers first; no GEOS objects cross contexts or threads. Completed
        # sheet reports are pure integer incidence tables, safe to reuse by bytes.
        todo=sorted({j[-1] for j in jobs if j[-1] not in self.cache},key=lambda k:-sum(map(len,k[1]+k[2])));local=threading.local();workers=[]
        def solve(k):
            if not hasattr(local,'worker'):local.worker=Worker(self.dll);workers.append(local.worker)
            return local.worker.sheet(*k)
        try:
            with ThreadPoolExecutor(max_workers=self.threads) as ex:self.cache.update(zip(todo,ex.map(solve,todo)))
        finally:
            for wk in workers:wk.close()
        self.timings['sheets_s']=time.perf_counter()-start;start=time.perf_counter();bridges={};unfed={};mount={};self.contacts={};self.components={};self.groups={}
        for net,root in roots.items():
            items=packet.items[net];graph={};edges=array('i');node=lambda k:graph.setdefault(k,len(graph));regions=set();by=defaultdict(set);on={};allparts=[]
            for n,l,rows,key in jobs:
                if n!=net:continue
                regs,inc=self.cache[key];group=[[] for _ in regs];[node((l,i)) for i in range(len(regs))];regions.update((l,i) for i,v in enumerate(regs) if v)
                for j,i in inc:
                    u=rows[j][0];cc=(l,i);by[u].add(cc);on.setdefault((u,l),set()).add(cc);group[i].append(u)
                allparts.extend((l,tuple(sorted(row)),bool(v)) for row,v in zip(group,regs))
            rootid,=[u for u,t in items.items() if t.get('pad')==root];source=node('source');[edges.extend((source,node(k))) for k in by[rootid]]
            for u,t in items.items():
                if t['barrel']:
                    v=node(u);[edges.extend((v,node(k))) for k in by[u]]
            count=len(graph);ff=(C.c_uint8*count)();cut=(C.c_uint8*count)();cc=(I*count)();checked(self.dll,self.dll.copper_cuts(count,edges.tobytes(),len(edges)//2,bytes(k in regions for k in graph),source,ff,cut,cc));fed={k for k,v in graph.items() if ff[v]};bridges[net]=[];self.components[net]=allparts
            gs=defaultdict(set)
            for u in items:
                for k in by[u]:gs[cc[graph[k]]].add(u)
            self.groups[net]=list(gs.values())
            for u,v in graph.items():
                if cut[v] and u in items:
                    t=items[u];bridges[net].append(dict(uuid=u,xy=t['xy'],pad=t.get('pad')))
            unfed[net]=sorted(t['pad'] for u,t in items.items() if 'pad'in t and not by[u]&fed)
            # Independent point-to-root evidence for tracks, shapes and vias too.
            self.contacts[net]={u for u in items if by[u]&fed}
            if net=='GND':
                vias=[(u,t['xy']) for u,t in items.items() if t['via'] and u in fed]
                for u,t in items.items():
                    if not t.get('ref','').startswith('C'):continue
                    l=t['mounting'];cs=on.get((u,l),set())&fed;arr=[]
                    for v,xy in vias:
                        d=math.dist(t['xy'],xy)
                        if d<=2.5 and cs&on.get((v,l),set()):arr.append(dict(uuid=v,xy=xy,d=round(d,6)))
                    mount[t['pad']]=sorted(arr,key=lambda a:(a['d'],a['uuid']))
        self.timings['graph_s']=time.perf_counter()-start
        return dict(bridges=bridges,mount=mount,unfed=unfed)
