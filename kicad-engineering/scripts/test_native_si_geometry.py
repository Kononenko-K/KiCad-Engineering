"""Native in-memory geometry extraction and negative reference/copper controls."""
import copy
import unittest
import wx
import pcbnew as p
from si_geometry import extract
app=wx.App(False)

STACK='''(stackup
 (layer "F.Cu" (thickness .035))
 (layer "dielectric 1" (thickness .1) (epsilon_r 4.11))
 (layer "In1.Cu" (thickness .0152))
 (layer "dielectric 2" (thickness .0784) (epsilon_r 3.99) addsublayer (thickness .0964) (epsilon_r 4.27))
 (layer "In2.Cu" (thickness .0152))
 (layer "dielectric 3" (thickness .1) (epsilon_r 4.11))
 (layer "B.Cu" (thickness .035)))'''


def point(x,y): return p.VECTOR2I(p.FromMM(x),p.FromMM(y))


def fill(zone,layer,rectangles):
    poly=p.SHAPE_POLY_SET()
    for x0,y0,x1,y1 in rectangles:
        poly.NewOutline()
        for x,y in [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]: poly.Append(p.FromMM(x),p.FromMM(y))
    zone.SetFilledPolysList(layer,poly); zone.SetIsFilled(True)


def fixture():
    board=p.BOARD();board.SetCopperLayerCount(4);nets={}
    for name in ['D_N','D_P','GND']:
        net=p.NETINFO_ITEM(board,name);board.Add(net);nets[name]=net
    for index,(name,y) in enumerate([('D_N',1.),('D_P',1.2143)]):
        for ref,x in [('A',1.),('B',11.)]:
            f=p.FOOTPRINT(board);f.SetReference(ref+str(index));board.Add(f)
            pad=p.PAD(f);pad.SetNumber('1');pad.SetAttribute(p.PAD_ATTRIB_SMD)
            ls=p.LSET();ls.AddLayer(p.In1_Cu);pad.SetLayerSet(ls);pad.SetShape(p.PAD_SHAPE_RECT)
            pad.SetSize(point(.2,.2));pad.SetPosition(point(x,y));pad.SetNet(nets[name]);f.Add(pad)
        t=p.PCB_TRACK(board);t.SetStart(point(1.,y));t.SetEnd(point(11.,y));t.SetWidth(p.FromMM(.1016));t.SetLayer(p.In1_Cu);t.SetNet(nets[name]);board.Add(t)
    planes=[]
    for layer in [p.F_Cu,p.In2_Cu]:
        zone=p.ZONE(board);zone.SetLayer(layer);zone.SetNet(nets['GND']);board.Add(zone)
        fill(zone,layer,[(-1.,-1.,13.,3.)]);planes.append(zone)
    board.BuildConnectivity()
    cfg=dict(conductors=[dict(net='D_N',source='A0.1',sink='B0.1'),dict(net='D_P',source='A1.1',sink='B1.1')],
             reference_net='GND',fallback=dict(planar=dict(z_diff_ohm=90,ps_per_mm=6.7),via=dict(z_diff_ohm=90,ps_per_mm=6.7)),electrical={})
    return board,nets,planes,cfg


class NativeGeometryTests(unittest.TestCase):
    def test_geometry_and_plane_gap_negative_control(self):
        board,nets,planes,cfg=fixture();base,channel=extract(board,STACK,cfg,None)
        self.assertGreater(base['geometry_modeled_planar_fraction'],.7)
        self.assertEqual(len(base['sections']),1)
        self.assertAlmostEqual(base['sections'][0]['inputs']['spec']['gap_mm'],.1127,places=4)
        self.assertAlmostEqual(sum(e['length_mm'] for e in channel['elements']),10)
        fill(planes[0],p.F_Cu,[(-1.,-1.,5.8,3.),(6.2,-1.,13.,3.)])
        broken,_=extract(board,STACK,cfg,None)
        self.assertGreater(broken['reason_lengths_mm']['sampled_reference_gap'],.3)
        self.assertLess(broken['geometry_modeled_planar_fraction'],base['geometry_modeled_planar_fraction'])

    def test_nearby_copper_negative_control(self):
        board,nets,planes,cfg=fixture();base,_=extract(board,STACK,cfg,None)
        t=p.PCB_TRACK(board);t.SetStart(point(6.,.7));t.SetEnd(point(6.,1.5));t.SetLayer(p.In1_Cu)
        t.SetWidth(p.FromMM(.15));t.SetNet(nets['GND']);board.Add(t);board.BuildConnectivity()
        changed,_=extract(board,STACK,cfg,None)
        self.assertLess(changed['geometry_modeled_planar_fraction'],base['geometry_modeled_planar_fraction'])
        self.assertTrue(any(t.m_Uuid.AsString() in s['nearby_objects'] for s in changed['samples']))


if __name__=='__main__': unittest.main()
