"""Analytical island/drill cases and an independent removal oracle for barrel cuts."""
import ctypes as C,itertools,random,sys
from array import array
from scene import library,Worker,checked

def rect(x,y,X,Y):
    return array('i',[4,*(v*1000 for v in (x,y,X,y,X,Y,x,Y))]).tobytes()

def run(path):
    dll=library(path);wk=Worker(dll)
    try:
        fill=rect(0,0,1100,1000);lands=[rect(50,50,100,100),rect(1000,50,1050,100)]
        def analyze(holes):
            flags,pairs=wk.sheet(holes,[fill],lands);return flags,dict(pairs)
        a,g=analyze([rect(200,200,400,400)]);assert a==(1,) and g[0]==g[1]
        # A boundary-to-boundary void severs the sheet; overlapping holes in
        # aggregate may cut it even when neither drill alone spans the sheet.
        for ds in ([rect(400,-10,500,1010)],[rect(400,-10,500,600),rect(450,550,550,1010)]):
            a,g=analyze(ds);assert a==(1,1) and g[0]!=g[1]
        # Land inside an interior hole and point contact cannot feed a terminal.
        _,g=analyze([rect(40,40,110,110)]);assert 0 not in g and 1 in g
        for touch,joined in ((rect(1000,1000,2000,2000),False),(rect(1000,500,2000,1000),True)):
            _,pp=wk.sheet([],[],[rect(0,0,1000,1000),touch]);g=dict(pp);assert (g[0]==g[1])==joined
    finally:wk.close()
    rng=random.Random(83112)
    for n in range(2,22):
        for _ in range(20):
            edges=[(u,v) for u,v in itertools.combinations(range(n),2) if rng.random()<.17];adj=[set() for k in range(n)];marked={v for v in range(n) if rng.random()<.34}
            for u,v in edges:adj[u].add(v);adj[v].add(u)
            def reach(seed,omit):
                seen={seed};stack=[seed]
                while stack:
                    todo=adj[stack.pop()]-seen-{omit};stack.extend(todo);seen.update(todo)
                return seen
            src=rng.randrange(n);ff=(C.c_uint8*n)();cut=(C.c_uint8*n)();cc=(C.c_int*n)();checked(dll,dll.copper_cuts(n,array('i',itertools.chain.from_iterable(edges)).tobytes(),len(edges),bytes(v in marked for v in range(n)),src,ff,cut,cc));assert {j for j in range(n) if ff[j]}==reach(src,None)
            for i in range(n):
                room=reach(i,None);assert room=={j for j in range(n) if cc[i]==cc[j]};rem=(room&marked)-{i};split=bool(rem and not rem<=reach(next(iter(rem)),i));assert bool(cut[i])==split
    print('drill/land fixtures and 400 independent multi-component removal comparisons passed')
if __name__=='__main__':run(sys.argv[1])
