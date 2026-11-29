#include "slow_astar.h"
#include <algorithm>
#include <cmath>
#include <functional>
#include <limits>
#include <queue>
#include <vector>

using namespace std;
namespace {
thread_local int last_expanded=0;
bool grid_ok(int w,int h,int l){
    return w>0 && h>0 && l>0 && w<=numeric_limits<int>::max()/h/l;
}
template<class Score> struct Workspace {
    vector<Score> dist;
    vector<int> parent;
    vector<unsigned> seen;
    unsigned generation=0;
    void prepare(int n){
        dist.resize(n); parent.resize(n); seen.resize(n);
        if (++generation==0){fill(seen.begin(),seen.end(),0);generation=1;}
    }
};
struct CallbackAbort {};
template<bool bounded,class Score>
int search(Workspace<Score>& s,int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,int start,int goal,int allow_via,
    const int *cost,int via_cost,int weight,int budget,int margin,int *path,int cap,
    double max_steps,slow_edge_fn edge,void *context,int& expanded,const uint8_t *penalty=nullptr,
    const int *starts=nullptr,int ns=0,const int *goals=nullptr,int ng=0) {
    if (!grid_ok(w,h,layers)||!occ||(!bounded&&(!via||!returns))||!cost||!path||cap<1||
        net<1||net>32767||via_cost<1||weight<1||weight>16||budget<1||margin<0) return -4;
    const int plane=w*h,n=plane*layers;
    if (start<0||goal<0||start>=n||goal>=n) return -4;
    for(int l=0;l<layers;l++) if(cost[l]<1||cost[l]>1000000) return -4;
    auto free=[&](int k){return occ[k]==0 || occ[k]==net;};
    if(!starts&&(!free(start)||!free(goal)))return bounded?-7:-1;
    if constexpr(bounded){
        if(!isfinite(max_steps)||max_steps<0)return -4;
        if(edge)for(int k:{start,goal}){int ok=edge(k,k,context);if(ok<=0)return ok<0?-6:-7;}
    }
    int sx=start%w,sy=start%plane/w,ex=goal%w,ey=goal%plane/w;
    int x0=max(0,min(sx,ex)-margin),y0=max(0,min(sy,ey)-margin);
    int x1=max(sx,ex)+min(margin,w-1-max(sx,ex)),y1=max(sy,ey)+min(margin,h-1-max(sy,ey));
    int gx0=ex,gx1=ex,gy0=ey,gy1=ey;
    vector<int> ends;
    if(starts){
        if(!goals||ns<1||ng<1||ns>n||ng>n)return -4;
        for(int pass=0;pass<2;pass++)for(int i=0;i<(pass?ng:ns);i++){
            const int k=pass?goals[i]:starts[i];if(k<0||k>=n)return -4;
            int x=k%w,y=k%plane/w;
            x0=min(x0,max(0,x-margin));y0=min(y0,max(0,y-margin));
            x1=max(x1,x+min(margin,w-1-x));y1=max(y1,y+min(margin,h-1-y));
            if(pass&&free(k)){ends.push_back(k);gx0=min(gx0,x);gx1=max(gx1,x);gy0=min(gy0,y);gy1=max(gy1,y);}
        }
        sort(ends.begin(),ends.end());if(ends.empty())return -1;
    }
    auto estimate=[&](int x,int y,int l)->Score{
        int dx=abs(x-ex),dy=abs(y-ey);
        if constexpr(bounded)return max(dx,dy)+(sqrt(2.)-1.)*min(dx,dy);
        if(starts){dx=max({0,gx0-x,x-gx1});dy=max({0,gy0-y,y-gy1});return weight*(10LL*max(dx,dy)+4LL*min(dx,dy));}
        return weight*(10LL*max(dx,dy)+4LL*min(dx,dy)+(l!=goal/plane?via_cost:0));
    };
    s.prepare(n);
    using Entry=pair<Score,int>;
    priority_queue<Entry,vector<Entry>,greater<Entry>> todo;
    auto seed=[&](int k){if(!free(k)||s.seen[k]==s.generation)return;s.seen[k]=s.generation;s.dist[k]=0;s.parent[k]=-1;todo.emplace(estimate(k%w,k%plane/w,k/plane),k);};
    if(starts){for(int i=0;i<ns;i++)seed(starts[i]);}else seed(start);
    if constexpr(bounded)if(todo.top().first>max_steps+1e-9)return -1;
    while(!todo.empty()){
        auto entry=todo.top();todo.pop();int k=entry.second,l=k/plane,j=k%plane,x=j%w,y=j/w;
        if(entry.first!=s.dist[k]+estimate(x,y,l))continue;
        if(starts?binary_search(ends.begin(),ends.end(),k):k==goal){
            int count=0;
            for(int t=k;t!=-1;t=s.parent[t]){if(count==cap)return -3;path[count++]=t;}
            reverse(path,path+count);return count;
        }
        if(expanded>=budget)return -2;
        ++expanded;
        auto add=[&](int q,int xx,int yy,int ll,Score price){
            Score ng=s.dist[k]+price+(penalty?penalty[q]:0);
            if(free(q)&&(s.seen[q]!=s.generation||ng<s.dist[q])){
                if constexpr(bounded){
                    if(ng+estimate(xx,yy,ll)>max_steps+1e-9)return;
                    if(edge){int ok=edge(k,q,context);if(ok<0)throw CallbackAbort{};if(!ok)return;}
                }
                s.seen[q]=s.generation;s.dist[q]=ng;s.parent[q]=k;
                todo.emplace(ng+estimate(xx,yy,ll),q);
            }
        };
        for(int dy=-1;dy<=1;dy++)for(int dx=-1;dx<=1;dx++){
            int xx=x+dx,yy=y+dy;
            if((!dx&&!dy)||xx<x0||xx>x1||yy<y0||yy>y1)continue;
            if(dx&&dy&&(!free(k+dx)||!free(k+dy*w)))continue;
            if constexpr(bounded)add(k+dy*w+dx,xx,yy,l,dx&&dy?sqrt(2.):1.);
            else add(k+dy*w+dx,xx,yy,l,(dx&&dy?14:10)*cost[l]);
        }
        if(allow_via&&(via[j]==0||via[j]==net)&&returns[j])
            for(int ll=0;ll<layers;ll++)if(ll!=l)add(ll*plane+j,x,y,ll,via_cost);
    }
    return -1;
}
}

int slow_last_expanded(void){return last_expanded;}
int slow_route(int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,int start,int goal,int allow_via,
    const int *cost,int via_cost,int weight,int budget,int margin,int *path,int cap) try {
    static thread_local Workspace<int64_t> s;
    int &expanded=last_expanded;expanded=0;
    return search<false>(s,w,h,layers,occ,via,returns,net,start,goal,allow_via,cost,
        via_cost,weight,budget,margin,path,cap,0,nullptr,nullptr,expanded);
} catch (...) {return -5;}

int slow_route_cost(int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,int start,int goal,int allow_via,
    const int *cost,int via_cost,int weight,int budget,int margin,int *path,int cap,const uint8_t *penalty) try {
    static thread_local Workspace<int64_t> s;int &expanded=last_expanded;expanded=0;
    return search<false>(s,w,h,layers,occ,via,returns,net,start,goal,allow_via,cost,via_cost,weight,budget,margin,path,cap,0,nullptr,nullptr,expanded,penalty);
} catch (...) {return -5;}

int slow_route_groups(int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,const int *starts,int ns,const int *goals,int ng,
    int allow_via,const int *cost,int via_cost,int weight,int budget,int margin,
    int *path,int cap,const uint8_t *penalty) try {
    int &expanded=last_expanded;expanded=0;if(!starts||!goals||ns<=0||ng<=0)return -4;
    static thread_local Workspace<int64_t> s;
    return search<false>(s,w,h,layers,occ,via,returns,net,starts[0],goals[0],allow_via,
        cost,via_cost,weight,budget,margin,path,cap,0,nullptr,nullptr,expanded,penalty,starts,ns,goals,ng);
} catch (...) {return -5;}

int slow_window(int w,int h,const int16_t *occ,int start,int goal,int budget,
    double max_steps,slow_edge_fn edge,void *context,int *path,int cap,int *expanded) try {
    if(!expanded)return -4;
    *expanded=0;int cost=1;Workspace<double> s; // callback may re-enter search
    return search<true>(s,w,h,1,occ,nullptr,nullptr,1,start,goal,0,&cost,1,1,budget,
        max(w,h),path,cap,max_steps,edge,context,*expanded);
} catch (const CallbackAbort&) {return -6;} catch (...) {return -5;}

int slow_paint(int16_t *mask,int w,int h,const double *xy,int n,const int *ends,int rings,int label) try {
    if(!grid_ok(w,h,1)||!mask||!xy||!ends||n<3||n>100000000||rings<1||rings>n/3||
       ends[rings-1]!=n||label==0||label< -1||label>32767)return -4;
    for(int r=0,a=0;r<rings;a=ends[r++])if(ends[r]>n||int64_t(ends[r])-a<3)return -4;
    double lo=xy[1],hi=lo;
    for(int i=0;i<n;i++){
        if(!isfinite(xy[2*i])||!isfinite(xy[2*i+1])||abs(xy[2*i])>1e12||abs(xy[2*i+1])>1e12)return -4;
        lo=min(lo,xy[2*i+1]);hi=max(hi,xy[2*i+1]);
    }
    vector<double> xs;
    for(int y=int(clamp(ceil(lo),0.,double(h)));y<=clamp(floor(hi),-1.,double(h-1));y++){
        xs.clear();int a=0;
        for(int r=0;r<rings;r++){
            int e=ends[r];
            for(int i=a,j=e-1;i<e;j=i++){
                double vi=xy[2*i+1],vj=xy[2*j+1];if((vi>y)==(vj>y))continue;
                xs.push_back(xy[2*i]+(y-vi)*(xy[2*j]-xy[2*i])/(vj-vi));
            }
            a=e;
        }
        sort(xs.begin(),xs.end());
        for(size_t z=0;z+1<xs.size();z+=2){
            int first=int(clamp(ceil(xs[z]),0.,double(w)));
            for(int x=first;x<=min(double(w-1),floor(xs[z+1]));x++){
                auto &v=mask[y*w+x];v=(v==0||v==label)?label:-1;
            }
        }
    }
    return 0;
} catch (...) {return -5;}
