"""Checked, zero-copy binding for slow_astar. Only the Python stdlib is required."""
import ctypes as C
from array import array
import math
from pathlib import Path
from operator import index

EDGE = C.CFUNCTYPE(C.c_int, C.c_int, C.c_int, C.c_void_p)

def require_slow(net, allowed_slow_nets, routing_class, controlled_impedance):
    if (not isinstance(net,str) or not net or isinstance(allowed_slow_nets,str) or
            routing_class != 'slow_signal' or controlled_impedance is not False or net not in allowed_slow_nets):
        raise ValueError('requires an explicitly allowlisted non-impedance slow signal')


def c_int_value(value):
    value = index(value)
    if not -(2**31) <= value < 2**31:
        raise ValueError('argument exceeds the 32-bit grid ABI')
    return value


def buffer_arg(data, code, count):
    view = memoryview(data)
    if (not view.c_contiguous or view.readonly or view.format != code or
            view.nbytes != count * {'h': 2, 'B': 1, 'd': 8, 'i': 4}[code]):
        raise ValueError(f'expected a writable native contiguous buffer of {count} {code} elements')
    return C.c_void_p(C.addressof(C.c_char.from_buffer(view)))


class Backend:
    def __init__(self, library):
        self.lib = C.CDLL(str(Path(library).resolve()))
        i, ptr = C.c_int, C.c_void_p
        self.lib.slow_route.argtypes = [i,i,i,ptr,ptr,ptr,i,i,i,i,ptr,i,i,i,i,ptr,i]
        self.lib.slow_route.restype = i
        if hasattr(self.lib,'slow_route_groups'):
            self.lib.slow_route_groups.argtypes=[i,i,i,ptr,ptr,ptr,i,ptr,i,ptr,i,i,ptr,i,i,i,i,ptr,i,ptr]
            self.lib.slow_route_groups.restype=i
        if hasattr(self.lib,'slow_route_cost'):
            self.lib.slow_route_cost.argtypes=self.lib.slow_route.argtypes+[ptr]
            self.lib.slow_route_cost.restype=i
        self.lib.slow_window.argtypes = [i,i,ptr,i,i,i,C.c_double,EDGE,ptr,ptr,i,C.POINTER(i)]
        self.lib.slow_window.restype = i
        if hasattr(self.lib,'slow_wave'):
            self.lib.slow_wave.argtypes=[i,i,i,ptr,ptr,ptr,ptr,ptr,i,ptr,i,ptr,i,i,ptr,i,C.POINTER(i)];self.lib.slow_wave.restype=i
        self.lib.slow_paint.argtypes = [ptr,i,i,ptr,i,ptr,i,i]
        self.lib.slow_paint.restype = i

    def window(self, start, goal, w, h, edge_ok, budget, max_steps, occ=None):
        """Geometry primitive for one layer, physical-length pruning and optional swept-edge test."""
        w,h,budget=map(c_int_value,(w,h,budget))
        if min(w,h,budget)<1 or w*h>=2**31 or not math.isfinite(max_steps) or max_steps<0:
            raise ValueError('invalid window or search budget')
        def key(point):
            x,y=map(index,point)
            return y*w+x if 0<=x<w and 0<=y<h else -1
        a,b=key(start),key(goal)
        if min(a,b)<0:return {'status':'blocked_endpoint'}
        def point(k):return (k%w,k//w)
        error=[]
        def check(u,v,_):
            try:return int(bool(edge_ok(point(u),point(v))))
            except BaseException as exc:
                error.append(exc);return -1
        cb=EDGE(check) if edge_ok is not None else EDGE()
        if occ is None:occ=array('h',[0])*(w*h)
        path=array('i',[0])*min(w*h,budget+1);expanded=C.c_int()
        rc=self.lib.slow_window(w,h,buffer_arg(occ,'h',w*h),a,b,budget,max_steps,cb,None,
                                buffer_arg(path,'i',len(path)),len(path),C.byref(expanded))
        if error:raise error[0]
        if rc==-7:return {'status':'blocked_endpoint'}
        if rc in (-1,-2):return {'status': 'budget' if rc==-2 else 'no_path_in_window','expanded':expanded.value}
        if rc<1:raise RuntimeError(f'native window search error {rc}')
        pts=[point(k) for k in path[:rc]]
        return {'status':'proposal','points':pts,'length_steps':sum(math.dist(u,v) for u,v in zip(pts,pts[1:])),
                'expanded':expanded.value}

    def paint(self, mask, w, h, xy, ends, label):
        w,h,label=map(c_int_value,(w,h,label))
        n = memoryview(xy).nbytes // 16
        rc = self.lib.slow_paint(buffer_arg(mask,'h',w*h),w,h,buffer_arg(xy,'d',2*n),n,
                                 buffer_arg(ends,'i',len(ends)),len(ends),label)
        if rc: raise ValueError(f'invalid polygon or mask (code {rc})')

    def wave(self, *, net, allowed_slow_nets, routing_class, controlled_impedance,
             w,h,costs,occ,via,penalty,via_penalty,via_cost,groups,budget,output):
        """Minimum integer-cost proposal. 0 = free; via mask includes returns."""
        require_slow(net,allowed_slow_nets,routing_class,controlled_impedance)
        w,h,via_cost,budget=map(c_int_value,(w,h,via_cost,budget));layers=len(costs);p=w*h;n=p*layers
        if min(w,h,layers,budget)<=0 or n>=2**31:raise ValueError('invalid wave dimensions')
        aa,bb=(array('i',(c_int_value(i) for i in row)) for row in groups);used=C.c_int();cap=c_int_value(len(output))
        if not aa or not bb or min(min(aa),min(bb))<0 or max(max(aa),max(bb))>=n:raise ValueError('invalid multiport groups')
        rc=self.lib.slow_wave(w,h,layers,buffer_arg(occ,'h',n),buffer_arg(via,'h',p),buffer_arg(penalty,'B',n),buffer_arg(via_penalty,'B',p),(C.c_int*layers)(*map(c_int_value,costs)),via_cost,buffer_arg(aa,'i',len(aa)),len(aa),buffer_arg(bb,'i',len(bb)),len(bb),budget,buffer_arg(output,'i',cap),cap,C.byref(used))
        if rc<-3:raise RuntimeError(f'native weighted wave error {rc}')
        return rc,used.value

    def route(self, *, net, allowed_slow_nets, routing_class, controlled_impedance,
              w, h, costs, occ, via, returns, net_id, start, goal, allow_via,
              via_cost, weight, budget, margin, output, penalty=None, groups=None):
        """Return positive path count in output or -1/-2/-3 (see header).

        Caller applies physical length/via limits before accepting any proposal.
        start/goal are flat grid indices, not board coordinates or net IDs.
        """
        require_slow(net, allowed_slow_nets, routing_class, controlled_impedance)
        w,h,net_id,start,goal,via_cost,weight,budget,margin=map(c_int_value,(w,h,net_id,start,goal,via_cost,weight,budget,margin))
        costs=tuple(map(c_int_value,costs));l=len(costs)
        if not (w>0 and h>0 and 0 < w*h*l <= 2**31-1 and 0 <= start < w*h*l and 0 <= goal < w*h*l):
            raise ValueError('invalid dimensions or endpoints')
        fn=self.lib.slow_route if penalty is None else self.lib.slow_route_cost
        tail=[] if penalty is None else [buffer_arg(penalty,'B',w*h*l)]
        ends=[start,goal]
        if groups is not None:
            aa,bb=(array('i',(c_int_value(i) for i in group)) for group in groups)
            if not aa or not bb or any(not 0<=k<w*h*l for group in (aa,bb) for k in group):raise ValueError('invalid endpoint groups')
            fn=self.lib.slow_route_groups;ends=[buffer_arg(aa,'i',len(aa)),len(aa),buffer_arg(bb,'i',len(bb)),len(bb)];tail=tail or [None]
        rc = fn(w,h,l,buffer_arg(occ,'h',w*h*l),buffer_arg(via,'h',w*h),
                buffer_arg(returns,'B',w*h),net_id,*ends,int(allow_via),
                (C.c_int*l)(*costs),via_cost,weight,budget,margin,buffer_arg(output,'i',len(output)),len(output),*tail)
        if rc < -3: raise RuntimeError(f'native search error {rc}')
        return rc
