"""Compare weighted multiport proposals with a single-ended heap oracle."""
from array import array
import heapq
import random
import sys
from backend import Backend


def check(path):
    backend=Backend(path);rng=random.Random(5317)
    for case in range(180):
        w,h,l=rng.randint(3,12),rng.randint(2,8),rng.randint(1,4);p=w*h;n=l*p
        occ=array('h',(-1 if rng.random()<.23 else 0 for _ in range(n)))
        via=array('h',(0 if rng.random()<.24 else -1 for _ in range(p)))
        price=bytearray(rng.randrange(256) for _ in range(n));vp=bytearray(rng.randrange(256) for _ in range(p))
        mult=[rng.randint(1,6) for _ in range(l)];cv=rng.randint(1,600);groups=[rng.sample(range(n),rng.randint(1,min(n,7))) for _ in range(2)]
        def neighbors(k):
            idx=k%p;z=k//p;x=idx%w;y=idx//w
            for j in range(max(0,y-1),min(h,y+2)):
                for i in range(max(0,x-1),min(w,x+2)):
                    a=z*p+j*w+i;diagonal=x!=i and y!=j
                    if a==k or occ[a] or diagonal and (occ[z*p+y*w+i] or occ[z*p+j*w+x]):continue
                    yield a,(14 if diagonal else 10)*mult[z]+(price[k]+price[a]+1)//2
            if not via[idx]:
                for a in range(idx,n,p):
                    if k!=a and not occ[a]:yield a,cv+vp[idx]
        q=[(0,k) for k in groups[0] if not occ[k]];heapq.heapify(q);dist={k:0 for d,k in q};shortest=None
        while q:
            d,k=heapq.heappop(q)
            if d!=dist[k]:continue
            if k in groups[1]:shortest=d;break
            for a,c in neighbors(k):
                if d+c<dist.get(a,1<<60):dist[a]=d+c;heapq.heappush(q,(d+c,a))
        out=array('i',[0])*n;kw=dict(net='EN',allowed_slow_nets={'EN'},routing_class='slow_signal',controlled_impedance=False,w=w,h=h,costs=mult,occ=occ,via=via,penalty=price,via_penalty=vp,via_cost=cv,groups=groups,budget=2*n,output=out)
        rc,used=backend.wave(**kw);assert used<=2*n
        if shortest is None:assert rc==-1;continue
        assert rc>0 and out[0] in groups[0] and out[rc-1] in groups[1] and not any(occ[k] for k in out[:rc])
        assert sum(dict(neighbors(k))[a] for k,a in zip(out[:rc-1],out[1:rc]))==shortest
        if rc>1:assert backend.wave(**dict(kw,output=array('i',[0])))[0]==-3
        if used>1:assert backend.wave(**dict(kw,budget=used-1))[0]==-2
    try:backend.wave(**dict(kw,controlled_impedance=True))
    except ValueError:pass
    else:raise AssertionError('impedance policy')
    print('180 weighted windows: legal moves, exact cost, unreachable groups, capacity and budget: OK')

if __name__=='__main__':check(sys.argv[1])
