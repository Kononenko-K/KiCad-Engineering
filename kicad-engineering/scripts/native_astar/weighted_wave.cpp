// Two exact Dijkstra wavefronts on frozen, already clearance-qualified masks.
// Bounded integer edge costs -> circular Dial queues, no heap/comparator calls.
// Inputs are generic layers, costs and multiport groups; no CAD or Python ABI.
#include <algorithm>
#include <cstdint>
#include <limits>
#include <vector>

namespace {
using std::vector;
using Cost=int64_t;
constexpr Cost INF=std::numeric_limits<Cost>::max()/4;
struct Wave {
    vector<Cost> d;
    vector<int> pred;
    vector<vector<int>> buckets;
    size_t pending=0;
    Cost min=0;
    Wave(int n,int period):d(n,INF),pred(n,-1),buckets(period){}
    void update(int k,Cost cost,int prev){
        if(cost>=d[k])return;
        d[k]=cost;pred[k]=prev;buckets[cost%buckets.size()].push_back(k);++pending;
    }
    int head(){
        while(pending){
            auto &q=buckets[min%buckets.size()];
            while(!q.empty()){
                int k=q.back();if(d[k]==min)return k;q.pop_back();--pending;
            }
            ++min;
        }
        return -1;
    }
    void pop(){buckets[min%buckets.size()].pop_back();--pending;}
};
}

extern "C" int slow_wave(int w,int h,int layers,const int16_t* occ,const int16_t* via,
    const uint8_t* price,const uint8_t* via_price,const int* layer_cost,int via_cost,
    const int* src,int ns,const int* dst,int nd,int budget,int* out,int cap,int* used) try {
    if(w<=0||h<=0||layers<=0||w>INT32_MAX/h/layers||!occ||!via||!price||!via_price||
       !layer_cost||!src||!dst||!out||!used||budget<1||cap<1||ns<1||nd<1||via_cost<1||via_cost>65535)return -4;
    int maxstep=via_cost+255;
    for(int i=0;i<layers;++i){if(layer_cost[i]<1||layer_cost[i]>256)return -4;maxstep=std::max(maxstep,14*layer_cost[i]+255);}
    const int p=w*h,n=p*layers;Wave a(n,maxstep+1),b(n,maxstep+1);*used=0;
    for(int j=0;j<ns;++j){int k=src[j];if(k<0||k>=n)return -4;if(!occ[k])a.update(k,0,-1);}
    for(int j=0;j<nd;++j){int k=dst[j];if(k<0||k>=n)return -4;if(!occ[k]){if(a.d[k]==0){out[0]=k;return 1;}b.update(k,0,-1);}}
    int join=-1;Cost best=INF;
    while(true){
        int ah=a.head(),bh=b.head();if(ah<0||bh<0||a.min+b.min>=best)break;
        bool forward=a.min<b.min||(a.min==b.min&&a.pending<=b.pending);
        Wave &side=forward?a:b,&other=forward?b:a;int k=forward?ah:bh;
        if(*used>=budget)return -2;side.pop();++*used;
        int j=k%p,l=k/p,x=j%w,y=j/w;
        auto step=[&](int v,int cost){
            if(occ[v]!=0)return;
            Cost d=side.min+cost;if(d<side.d[v])side.update(v,d,k);
            if(side.d[v]+other.d[v]<best){best=side.d[v]+other.d[v];join=v;}
        };
        for(int dy=-1;dy<=1;dy++)for(int dx=-1;dx<=1;dx++){
            if((!dx&&!dy)||x+dx<0||x+dx>=w||y+dy<0||y+dy>=h)continue;
            if(dx&&dy&&(occ[k+dx]||occ[k+dy*w]))continue;
            int v=k+dx+dy*w;step(v,(dx&&dy?14:10)*layer_cost[l]+(price[k]+price[v]+1)/2);
        }
        if(!via[j])for(int ll=0;ll<layers;++ll)if(ll!=l)step(ll*p+j,via_cost+via_price[j]);
    }
    if(join<0)return -1;
    int size=0;for(int k=join;k>=0;k=a.pred[k]){if(size>=cap)return -3;out[size++]=k;}
    std::reverse(out,out+size);for(int k=b.pred[join];k>=0;k=b.pred[k]){if(size>=cap)return -3;out[size++]=k;}return size;
} catch(...){return -5;}
