"""Run with a built shared-library path; optional --bench uses one fixed grid."""
import argparse
from array import array
from pathlib import Path
import statistics
import sys
import time
from backend import Backend

ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('library');ap.add_argument('--bench',action='store_true');args=ap.parse_args()
b=Backend(args.library)
def setup(w,h,l):
    return dict(net='LED_EN', allowed_slow_nets={'LED_EN'}, routing_class='slow_signal',controlled_impedance=False,
                w=w,h=h,costs=[1]*l,occ=array('h',[0])*(w*h*l),via=array('h',[-1])*(w*h),returns=bytearray(w*h),
                net_id=1,start=0,goal=w*h-1,allow_via=True,via_cost=25,weight=1,budget=w*h*l,margin=max(w,h),output=array('i',[0])*(w*h*l))
s=setup(3,1,2);s['occ'][1]=-1
assert b.route(**s)==-1
for j in [0,2]:s['via'][j]=0
assert b.route(**s)==-1 # no qualified return
s['returns'][:]=b'\1'*3
assert b.route(**s)==5 and list(s['output'][:5])==[0,3,4,5,2]
assert b.route(**dict(s,allow_via=False))==-1
assert b.route(**dict(s,budget=1))==-2
assert b.route(**dict(s,output=array('i',[0])))==-3
try:b.route(**dict(s,controlled_impedance=True));raise AssertionError('impedance guard')
except ValueError:pass
s=setup(2,2,1);s['occ'][1:3]=array('h',[-1,-1]);assert b.route(**s)==-1
s=setup(7,1,1);s['occ'][1]=-1;s['occ'][5]=-1
assert b.route(**s)==-1 and b.route(**dict(s,groups=([0,2],[6,4])))==3 and list(s['output'][:3])==[2,3,4]
assert b.route(**dict(s,groups=([0,1],[5,6])))==-1
mask=array('h',[0])*25
b.paint(mask,5,5,array('d',[-.5,-.5,4.5,-.5,4.5,4.5,-.5,4.5, 1.5,1.5,2.5,1.5,2.5,2.5,1.5,2.5]),array('i',[4,8]),7)
assert mask.count(7)==24 and mask[12]==0
print('native masks, transition, budgets, classification, corners and polygon hole: OK')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));from slow_signal_astar import propose, search
spec=dict(net='LED_EN',routing_class='slow_signal',allowed_slow_nets=['LED_EN'],controlled_impedance=False,
          layer='F.Cu',pitch_mm=.1,max_nodes=20,max_length_mm=.3,start=[0,0],goal=[2,2],grid=['...']*3)
def run(**kw):return propose(dict(spec,**kw),library=args.library)
assert abs(run()['length_mm']-.2*2**.5)<1e-12
assert run(max_length_mm=.281,max_nodes=1)==dict(status='no_path_in_window',expanded=0,net='LED_EN',layer='F.Cu')
assert run(grid=['.#.','#..','...'])['status']=='no_path_in_window'
assert run(grid=['#..','...','...'])['status']=='blocked_endpoint'
assert run(max_nodes=1)['status']=='budget'
for forbidden in [dict(controlled_impedance=True),dict(allowed_slow_nets=[]),dict(routing_class='power')]:
    try:run(**forbidden);raise AssertionError('JSON policy bypass')
    except ValueError:pass
# All vertices are legal; a physical obstruction cuts the interior of one edge.
def edge(u,v):return {u,v}!={(0,0),(1,0)}
def window(check,limit):return search((0,0),(2,0),3,2,check,12,limit,library=args.library)
r=window(edge,3);assert r['status']=='proposal' and r['points'][1]==(1,1)
assert window(edge,2.5)['status']=='no_path_in_window'
def broken(u,v):raise RuntimeError('invalid geometry')
try:window(broken,3);raise AssertionError('callback error ignored')
except RuntimeError as exc:assert str(exc)=='invalid geometry'
print('native window: JSON policy, exact length pruning, callback detour/error, corners and budget: OK')
if args.bench:
    w,h=180,100;s=setup(w,h,1);grid=s['occ'];
    for col,x in enumerate(range(15,170,16)):
        for y in (range(12,h) if col%2 else range(h-12)):grid[y*w+x]=-1
    def native():return b.route(**s)
    assert native()>0
    def measure(f):
        samples=[]
        for _ in range(5):
            t=time.perf_counter();f();samples.append(1000*(time.perf_counter()-t))
        return statistics.median(samples)
    print('native median of 5 searches, ms: %.3f' % measure(native))
