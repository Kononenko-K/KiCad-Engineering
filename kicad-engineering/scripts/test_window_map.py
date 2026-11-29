"""Analytical capacity, hidden-layer/drill and reference-mask regressions."""
import copy
import unittest
from shapely.geometry import Point,LineString,box
from window_map import build_map,validate,skeleton,envelope,offset


def shape(poly):
    return dict(outer=list(poly.exterior.coords),holes=[list(r.coords) for r in poly.interiors])


def record(poly,layer='F.Cu',net='OTHER',**extra):
    return dict(layer=layer,net=net,polygons=[shape(poly)],**extra)


def geometry():
    return dict(schema='kicad-window-geometry-v1',board_sha256='a'*64,box_mm=[-3,-2,3,2],
        context_mm=2.,polygon_error_mm=.001,layers=['F.Cu','In1.Cu','In2.Cu','B.Cu'],
        board_outline=[shape(box(-4,-3,4,3))],solids=[],holes=[],pads=[],fills=[],keepouts=[])


def config(profile):
    return dict(rules_note='Analytical fixture',clearance_mm=.1016,hole_to_copper_mm=.2,
        hole_to_hole_mm=.25,edge_clearance_mm=.25,guard_mm=.002,profiles=[profile])


def trace():return dict(name='trace',kind='trace',layer='F.Cu',width_mm=.1,references=[])


class Windows(unittest.TestCase):
    def test_analytic_slot_capacity_and_envelope(self):
        data=geometry();data['solids']=[record(box(-4,-3,4,-.5)),record(box(-4,.5,4,3))]
        centre=LineString([(-2,0),(2,0)])
        for width,expected in [(.4699,True),(.79,True),(.80,False)]:
            prof=trace();prof['width_mm']=width;c=config(prof)
            r=build_map(data,c,prof)
            self.assertEqual(r['free'].covers(centre),expected)
            if expected:
                reserve=2*centre.distance(r['free'].boundary)
                ideal=1-width-2*(c['clearance_mm']+c['guard_mm'])
                self.assertLessEqual(reserve,ideal+1e-12)
                self.assertLess(ideal-reserve,.001)
        pair=dict(kind='pair',layer='F.Cu',width_mm=.1,gap_mm=.2)
        group=dict(kind='group',layer='F.Cu',widths_mm=[.1,.1],gaps_mm=[.2])
        self.assertEqual(envelope(pair,data['layers'])[0],envelope(group,data['layers'])[0])

    def test_boundary_sampling_and_whole_ridges(self):
        free=box(-3,-.16,3,.16)
        errors=[]
        for pitch in [.05,.025]:
            rows,_=skeleton(free,pitch)
            middle=[r for r in rows if max(abs(r['a_mm'][0]),abs(r['b_mm'][0]))<2]
            self.assertTrue(middle)
            errors.append(max(abs(q[1]) for r in middle for q in [r['a_mm'],r['b_mm']]))
            for r in rows:self.assertTrue(free.covers(LineString([r['a_mm'],r['b_mm']])))
        self.assertLess(max(errors),.002)
        # Endpoints alone are insufficient around a central forbidden island.
        free=box(-2,-2,2,2).difference(box(-.2,-.2,.2,.2))
        rows,_=skeleton(free,.1)
        for r in rows:self.assertTrue(free.covers(LineString([r['a_mm'],r['b_mm']])))

    def test_hidden_layer_and_layer_dependent_annulus(self):
        data=geometry();data['solids']=[record(box(-.1,-.1,.1,.1),'In2.Cu')]
        prof=trace();self.assertTrue(build_map(data,config(prof),prof)['free'].covers(Point(0,0)))
        via=dict(name='via',kind='via',diameter_mm=.45,drill_mm=.2,references=[])
        self.assertFalse(build_map(data,config(via),via)['free'].covers(Point(0,0)))
        self.assertTrue(build_map(data,config(via),via)['free'].covers(Point(.6,0)))
        via['diameter_by_layer_mm']={'In2.Cu':1.}
        self.assertFalse(build_map(data,config(via),via)['free'].covers(Point(.6,0)))

    def test_hole_to_copper_and_hole_to_hole(self):
        data=geometry();data['holes']=[dict(layers=data['layers'],polygons=[shape(Point(0,0).buffer(.1))])]
        prof=trace();r=build_map(data,config(prof),prof)
        self.assertFalse(r['free'].covers(Point(.30,0)))
        self.assertTrue(r['free'].covers(Point(.40,0)))
        via=dict(name='via',kind='via',diameter_mm=.45,drill_mm=.2,references=[])
        c=config(via);c['hole_to_copper_mm']=0.;c['hole_to_hole_mm']=.5
        self.assertFalse(build_map(data,c,via)['free'].covers(Point(.6,0)))
        self.assertTrue(build_map(data,c,via)['free'].covers(Point(.8,0)))
        # A new drill's copper clearance can dominate its smaller annulus clearance.
        data=geometry();data['solids']=[record(box(-.1,-1,.1,1),'B.Cu')]
        c['hole_to_copper_mm']=.6
        self.assertFalse(build_map(data,c,via)['free'].covers(Point(.7,0)))

    def test_reference_gap_and_reservations(self):
        data=geometry();prof=trace();prof['references']=[dict(layer='In1.Cu',net='REF')]
        data['fills']=[record(box(-4,-3,-.2,3),'In1.Cu','REF'),record(box(.2,-3,4,3),'In1.Cu','REF')]
        c=config(prof);r=build_map(data,c,prof)
        self.assertTrue(r['allowed'].covers(Point(0,0)))
        self.assertFalse(r['free'].covers(Point(0,0)))
        self.assertTrue(r['free'].covers(Point(1,0)))
        c['reservations']=[dict(layer='F.Cu',points_mm=[[.7,-.5],[1.3,-.5],[1.3,.5],[.7,.5]])]
        self.assertFalse(build_map(data,c,prof)['free'].covers(Point(1,0)))

    def test_cutouts_keepouts_and_stricter_net_rule(self):
        data=geometry();prof=trace();c=config(prof)
        data['board_outline']=[shape(box(-4,-3,4,3).difference(box(-.2,-.2,.2,.2)))]
        self.assertFalse(build_map(data,c,prof)['free'].covers(Point(.3,0)))
        data=geometry();data['keepouts']=[record(box(-.1,-.1,.1,.1),tracks=True,vias=False)]
        self.assertFalse(build_map(data,c,prof)['free'].covers(Point(0,0)))
        via=dict(name='via',kind='via',diameter_mm=.45,drill_mm=.2,references=[])
        self.assertTrue(build_map(data,config(via),via)['free'].covers(Point(0,0)))
        data=geometry();data['solids']=[record(box(-.1,-1,.1,1),net='HV')]
        self.assertTrue(build_map(data,c,prof)['free'].covers(Point(.5,0)))
        prof['clearance_by_net_mm']={'HV':.6}
        self.assertFalse(build_map(data,c,prof)['free'].covers(Point(.5,0)))

    def test_physical_drill_edge_is_separate_from_crop_edge(self):
        data=geometry();data['board_outline']=[shape(box(-3,-2,3,2))]
        via=dict(name='via',kind='via',diameter_mm=.45,drill_mm=.2,references=[])
        c=config(via)
        self.assertTrue(build_map(data,c,via)['free'].covers(Point(2.3,0)))
        c['hole_to_edge_mm']=.8
        self.assertFalse(build_map(data,c,via)['free'].covers(Point(2.3,0)))
        data['board_outline']=[shape(box(-4,-3,4,3))]
        self.assertTrue(build_map(data,c,via)['free'].covers(Point(2.3,0)))

    def test_conservative_round_buffer(self):
        expanded=offset(Point(0,0),1.)
        for angle in np_angles():
            import math
            self.assertTrue(expanded.covers(Point(.999999*math.cos(angle),.999999*math.sin(angle))))

    def test_reject_stale_invalid_or_underspecified_input(self):
        data=geometry();prof=trace();c=config(prof);validate(data,c)
        for mutate in [lambda x:x.update(board_sha256='b'*64),
                       lambda x:x.update(guard_mm=0.),lambda x:x.update(sampling_pitch_mm=float('nan')),
                       lambda x:x.update(rules_note='')]:
            bad=copy.deepcopy(c);mutate(bad)
            with self.assertRaises(ValueError):validate(data,bad)
        data['context_mm']=.01
        with self.assertRaises(ValueError):build_map(data,c,prof)
        data['context_mm']=2.;prof['layer']='Nonexistent.Cu'
        with self.assertRaises(ValueError):validate(data,c)
        with self.assertRaises(ValueError):skeleton(box(-3,-2,3,2),.001,max_sites=10)


def np_angles():
    import math
    return [i*math.tau/1024 for i in range(1024)]


if __name__=='__main__':unittest.main()
