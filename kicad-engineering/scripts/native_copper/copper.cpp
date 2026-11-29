// Native topology on immutable KiCad integer contours. Uses only GEOS's public C ABI.
// Solids within one plane are joined by area or a common edge, never by a point.
#include <geos_c.h>
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <map>
#include <memory>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {
using std::vector;
void require(bool b,const char*msg){if(!b)throw std::runtime_error(msg);}
// Copy at the public Format() boundary. No SWIG ABI pointers, structs, or borrowed arrays.
// Stream: (signed ring length, x0,y0,...), outer positive, holes negative; native int32.
int parse(std::string_view s,int32_t*out,int cap,int contours,int vertices){
 using SV=std::string_view;int n=0,v=0,no=0;
 auto put=[&](int a){require(n<cap,"ring buffer overflow");out[n++]=a;};
 auto ws=[&]{while(!s.empty() && (s.front()==' '||s.front()=='\n'||s.front()=='\r'||s.front()=='\t'))s.remove_prefix(1);};
 auto take=[&](SV tag){ws();require(s.substr(0,tag.size())==tag,"unsupported native polygon grammar");s.remove_prefix(tag.size());};
 auto num=[&]{ws();int32_t x;auto r=std::from_chars(s.data(),s.data()+s.size(),x);require(r.ec==std::errc(),"invalid integer coordinate");s.remove_prefix(r.ptr-s.data());return x;};
 take("SHAPE_LINE_CHAIN poly;");ws();while(!s.empty()){
  take("{ auto tmp = SHAPE_LINE_CHAIN( {");int j=n;put(0);int count=0;
  for(;;){take("VECTOR2I(");put(num());take(",");put(num());take(")");++count;ws();if(s.empty()||s.front()!=',')break;s.remove_prefix(1);}
  take("}, true );;");ws();bool outer=s.substr(0,15)=="poly.AddOutline";
  take(outer?"poly.AddOutline(tmp);":"poly.AddHole(tmp);");take("}");ws();
  require(count>=3 && (outer||no),"malformed native contour");out[j]=outer?count:-count;no+=outer;v+=count;
 }require(no==contours&&v==vertices,"native contour count mismatch");return n;
}
using G=GEOSGeometry;using PG=GEOSPreparedGeometry;
struct Box{double x,y,X,Y;bool hits(const Box&b)const{return x<=b.X&&X>=b.x&&y<=b.Y&&Y>=b.y;}};
struct DSU{vector<int> p;int add(){int i=p.size();p.push_back(i);return i;}int find(int i){while(i!=p[i])i=p[i]=p[p[i]];return i;}void join(int a,int b){p[find(a)]=find(b);}};
struct Context{
 GEOSContextHandle_t h=GEOS_init_r();vector<G*>arena;vector<const PG*>pa;std::string error;
 Context(){require(h,"GEOS init");GEOSContext_setErrorMessageHandler_r(h,[](const char*s,void*u){static_cast<Context*>(u)->error=s;},this);}
 ~Context(){trim(0,0);GEOS_finish_r(h);}
 void trim(size_t a,size_t p){while(pa.size()>p){GEOSPreparedGeom_destroy_r(h,pa.back());pa.pop_back();}while(arena.size()>a){GEOSGeom_destroy_r(h,arena.back());arena.pop_back();}}
 G* own(G*g){require(g,"GEOS operation failed");arena.push_back(g);return g;}
 const PG* prep(const G*g){auto*p=GEOSPrepare_r(h,g);require(p,"GEOS prepare");pa.push_back(p);return p;}
 bool yes(char v){require(v==0||v==1,"GEOS predicate failed");return v==1;}
 double area(const G*g){double a;require(GEOSArea_r(h,g,&a),"GEOS area");return a;}
 Box bounds(const G*g){Box b;require(GEOSGeom_getExtent_r(h,g,&b.x,&b.y,&b.X,&b.Y),"GEOS bounds");return b;}
 void polygons(const G*g,vector<const G*>&out){int t=GEOSGeomTypeId_r(h,g);if(t==GEOS_POLYGON){if(!yes(GEOSisEmpty_r(h,g)))out.push_back(g);}else if(t==GEOS_MULTIPOLYGON||t==GEOS_GEOMETRYCOLLECTION){int n=GEOSGetNumGeometries_r(h,g);for(int i=0;i<n;++i)polygons(GEOSGetGeometryN_r(h,g,i),out);} }
 const G* combine(const vector<const G*>&v){require(!v.empty(),"empty operand list");if(v.size()==1)return v.front();vector<G*>cl;for(auto*g:v){auto*q=GEOSGeom_clone_r(h,g);require(q,"clone");cl.push_back(q);}G*c=GEOSGeom_createCollection_r(h,GEOS_GEOMETRYCOLLECTION,cl.data(),cl.size());require(c,"collection");auto*g=GEOSUnaryUnion_r(h,c);GEOSGeom_destroy_r(h,c);return own(g);}
 const G* diff(const G*g,const vector<const G*>&cuts){return cuts.empty()?g:own(GEOSDifference_r(h,g,combine(cuts)));}
 G* ring(const int32_t*x,int n){vector<double>xy(2*(n+1));for(int i=0;i<n*2;i++)xy[i]=double(x[i])/1e6;xy[2*n]=xy[0];xy[2*n+1]=xy[1];auto*s=GEOSCoordSeq_copyFromBuffer_r(h,xy.data(),n+1,0,0);require(s,"coordinates");auto*r=GEOSGeom_createLinearRing_r(h,s);require(r,"linear ring");return r;}
 const G* unpack(const int32_t*x,int n){vector<const G*>parts;int i=0;while(i<n){int k=x[i++];require(k>=3&&k<=(n-i)/2,"invalid outer");auto*outer=ring(x+i,k);i+=2*k;vector<G*>holes;
   while(i<n&&x[i]<0){require(x[i]!=INT32_MIN,"ring length");k=-x[i++];require(k>=3&&k<=(n-i)/2,"invalid hole");holes.push_back(ring(x+i,k));i+=2*k;}
   auto*g=own(GEOSGeom_createPolygon_r(h,outer,holes.data(),holes.size()));if(yes(GEOSisValid_r(h,g)))parts.push_back(g);else{double a=area(g);auto*r=own(GEOSMakeValid_r(h,g));require(std::abs(a-area(r))<=std::max(1e-8,a*1e-10),"polygon validity repair changes area");polygons(r,parts);}
  }require(!parts.empty(),"no polygonal geometry");return combine(parts);}
};
struct Geom{const G*g;Box b;double a;};
struct Scene:Context{
 vector<Geom> geom;std::set<vector<int>> disjoint_sets;
 // Bounds check every public handle. An empty shape is omitted at extraction.
 Geom at(int i){return geom.at(i);}int add(const int32_t*x,int n){auto*g=unpack(x,n);geom.push_back({g,bounds(g),area(g)});return int(geom.size())-1;}
 // Disjoint simple drill voids strictly inside a planar polygon punch holes but
 // cannot split it. Keep boundary cuts explicit. Overlapping/touching drills
 // use the general (all intersecting cuts) branch.
 bool isolated(const vector<int>&d){if(disjoint_sets.count(d))return true;for(size_t i=0;i<d.size();++i){auto a=at(d[i]);if(GEOSGeomTypeId_r(h,a.g)!=GEOS_POLYGON || GEOSGetNumInteriorRings_r(h,a.g))return false;for(size_t j=0;j<i;++j){auto b=at(d[j]);if(a.b.hits(b.b)&&yes(GEOSIntersects_r(h,a.g,b.g)))return false;}}disjoint_sets.insert(d);return true;}
 struct Node{const G*g;const PG*prep;Box b;double a;int owner;};
 vector<int> report;
 void sheet(const int*hs,int nh,const int*fs,int nf,const int*ls,int nl){
  report.clear();vector<int>holes(hs,hs+nh);bool dis=isolated(holes);vector<const G*>f;for(int i=0;i<nf;++i)f.push_back(at(fs[i]).g);
  vector<Node>nodes;DSU ds;auto append=[&](const G*g,int owner){vector<const G*>ps;polygons(g,ps);for(auto*q:ps){double a=area(q);if(a>0){ds.add();nodes.push_back({q,prep(q),bounds(q),a,owner});}}};
  if(!f.empty()){
   vector<const G*>fills;polygons(combine(f),fills);for(auto*g:fills){Box bb=bounds(g);auto*pr=prep(g);vector<const G*>cut;
    for(int id:holes){auto z=at(id);if(!bb.hits(z.b))continue;if(dis&&yes(GEOSPreparedContainsProperly_r(h,pr,z.g)))continue;if(yes(GEOSPreparedIntersects_r(h,pr,z.g)))cut.push_back(z.g);}
    append(diff(g,cut),-1);
   }
  }
  int nfill=nodes.size();
  for(int i=0;i<nl;++i){auto land=at(ls[i]);vector<const G*>cut;for(int id:holes){auto z=at(id);if(land.b.hits(z.b)&&yes(GEOSIntersects_r(h,land.g,z.g)))cut.push_back(z.g);}append(diff(land.g,cut),i);}
  // All lands now have *actual voids*. Thus intersections with reduced fill
  // cannot secretly connect through an omitted interior drill. Distinct pieces
  // of the fill union never need edges between them.
  vector<int>order(nodes.size());for(size_t i=0;i<nodes.size();++i)order[i]=i;
  std::sort(order.begin(),order.end(),[&](int a,int b){return nodes[a].b.x<nodes[b].b.x;});
  for(size_t u=0;u<order.size();++u){int i=order[u];auto&a=nodes[i];for(size_t v=u+1;v<order.size();++v){int j=order[v];auto&b=nodes[j];if(b.b.x>a.b.X)break;if((i<nfill&&j<nfill)||!a.b.hits(b.b)||ds.find(i)==ds.find(j))continue;
    auto&big=a.a>b.a?a:b;auto&small=a.a>b.a?b:a;if(!yes(GEOSPreparedIntersects_r(h,big.prep,small.g)))continue;
    if(yes(GEOSPreparedCovers_r(h,big.prep,small.g))||!yes(GEOSPreparedTouches_r(h,big.prep,small.g))||yes(GEOSRelatePattern_r(h,big.g,small.g,"****1****")))ds.join(i,j);
  }}
  // A component counts as a region only for >1e-6 mm² of fill outside lands
  // and drill voids. A conservative lower bound avoids most expensive overlays.
  std::map<int,double>bare;for(int i=0;i<nfill;++i){int k=ds.find(i);if(bare[k]>1e-6)continue;auto&a=nodes[i];double lower=a.a;vector<const G*>cuts;
   for(int id:holes){auto z=at(id);if(a.b.hits(z.b)){lower-=z.a;cuts.push_back(z.g);}}
   for(int j=nfill;j<int(nodes.size());++j)if(ds.find(j)==k&&a.b.hits(nodes[j].b)){lower-=nodes[j].a;cuts.push_back(nodes[j].g);}
   if(lower>1.000001e-6){bare[k]=lower;continue;}bare[k]+=area(diff(a.g,cuts));
  }
  std::map<std::pair<int,int>,double>land_area;std::map<int,int>comps;for(int i=0;i<int(nodes.size());++i){int k=ds.find(i);comps.emplace(k,comps.size());if(i>=nfill)land_area[{nodes[i].owner,k}]+=nodes[i].a;}
  report.push_back(comps.size());for(size_t i=0;i<comps.size();++i)report.push_back(0);for(auto [k,id]:comps)report[1+id]=bare[k]>1e-6;
  for(auto [key,a]:land_area)if(a>1e-12){report.push_back(key.first);report.push_back(comps.at(key.second));}
 }
};
thread_local std::string failure;
}
extern "C" {
const char* copper_error(){return failure.c_str();}
// Ordinary ISO MultiPolygon WKB (little endian). Avoid instantiating millions of
// Python integer/point wrappers when the routing overlay consumer is GEOS.
int copper_wkb(const int32_t*x,int n,const uint8_t**out){try{static thread_local vector<uint8_t>b;b.clear();
 auto word=[&](uint32_t w){for(int j=0;j<4;++j)b.push_back(uint8_t(w>>(8*j)));};auto patch=[&](size_t off,uint32_t w){for(int j=0;j<4;++j)b[off+j]=uint8_t(w>>(8*j));};
 auto point=[&](const int32_t*q){for(int i=0;i<2;i++){double v=double(q[i])/1e6;uint64_t u;memcpy(&u,&v,8);for(int j=0;j<8;++j)b.push_back(uint8_t(u>>(8*j)));}};
 b.push_back(1);word(6);word(0);int i=0,npoly=0;while(i<n){int nr=0;size_t off;b.push_back(1);word(3);off=b.size();word(0);do{int v=x[i++];require((nr==0?v>0:v<0)&&v!=INT32_MIN,"bad WKB ring");int sz=std::abs(v);require(sz>=3&&sz<=(n-i)/2,"bad WKB coordinates");word(sz+1);for(int j=0;j<sz;++j)point(x+i+2*j);point(x+i);i+=2*sz;++nr;}while(i<n&&x[i]<0);patch(off,nr);++npoly;}patch(5,npoly);*out=b.data();return int(b.size());}catch(const std::exception&e){failure=e.what();return -1;}}
int copper_pack(const char*s,int bytes,int32_t*out,int cap,int rings,int vertices){try{return parse({s,size_t(bytes)},out,cap,rings,vertices);}catch(const std::exception&e){failure=e.what();return -1;}}
void* copper_scene(){try{return new Scene;}catch(...){return nullptr;}}
void copper_free(void*s){delete static_cast<Scene*>(s);}
int copper_add(Scene*s,const int32_t*x,int n){try{return s->add(x,n);}catch(const std::exception&e){failure=std::string(e.what())+" / "+s->error;return -1;}}
int copper_sheet(Scene*s,const int*holes,int nh,const int*fills,int nf,const int*lands,int nl,const int**out){auto a=s->arena.size(),p=s->pa.size();try{s->sheet(holes,nh,fills,nf,lands,nl);s->trim(a,p);*out=s->report.data();return int(s->report.size());}catch(const std::exception&e){failure=std::string(e.what())+" / "+s->error;s->trim(a,p);return -1;}}
// Iterative low-link pass. For each vertex count the cut-off DFS subtrees
// containing marked (real fill) regions, and the remaining parent side once.
int copper_cuts(int n,const int*edges,int m,const uint8_t*region,int root,uint8_t*fed,uint8_t*cut,int*cc){try{
 require(n>0&&m>=0&&root>=0&&root<n,"bad graph dimensions");vector<vector<int>>nb(n);for(int i=0;i<m;++i){int u=edges[2*i],v=edges[2*i+1];require(u>=0&&v>=0&&u<n&&v<n,"bad graph edge");nb[u].push_back(v);nb[v].push_back(u);}
 vector<int>order(n,-1),low(n),par(n,-1),sub(n),removed(n),pieces(n),at(n),members,stack;int timer=0;
 for(int i=0;i<n;++i){if(order[i]>=0)continue;members.clear();stack={i};order[i]=low[i]=timer++;sub[i]=region[i];while(!stack.empty()){int u=stack.back();if(at[u]<int(nb[u].size())){int v=nb[u][at[u]++];if(order[v]<0){par[v]=u;order[v]=low[v]=timer++;sub[v]=region[v];stack.push_back(v);}else if(v!=par[u])low[u]=std::min(low[u],order[v]);}else{stack.pop_back();members.push_back(u);int v=par[u];if(v>=0){sub[v]+=sub[u];low[v]=std::min(low[v],low[u]);if(low[u]>=order[v]&&sub[u]){++pieces[v];removed[v]+=sub[u];}}}}
  bool supply=std::find(members.begin(),members.end(),root)!=members.end();for(int u:members){cc[u]=i;fed[u]=supply;cut[u]=pieces[u]+(sub[i]-region[u]-removed[u]>0)>1;}
 }return 0;}catch(const std::exception&e){failure=e.what();return -1;}}
}
