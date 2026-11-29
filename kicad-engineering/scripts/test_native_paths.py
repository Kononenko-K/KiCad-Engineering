"""Small native KiCad extraction fixtures; no project files are opened/saved."""
import unittest
import wx
import pcbnew as p
from signal_path import measure
app=wx.App(False)


class NativePathTests(unittest.TestCase):
    def fixture(self):
        b=p.BOARD();b.SetCopperLayerCount(4);n=p.NETINFO_ITEM(b,'TEST');b.Add(n)
        def point(xy):return p.VECTOR2I(*(p.FromMM(c) for c in xy))
        def pad(ref,xy):
            f=p.FOOTPRINT(b);f.SetReference(ref);b.Add(f);q=p.PAD(f);q.SetNumber('1')
            layers=p.LSET();layers.AddLayer(p.F_Cu)
            q.SetAttribute(p.PAD_ATTRIB_SMD);q.SetLayerSet(layers);q.SetShape(p.PAD_SHAPE_CIRCLE)
            q.SetSize(point([.2,.2]));q.SetPosition(point(xy));q.SetNet(n);f.Add(q)
        def track(a,z,layer=p.F_Cu):
            t=p.PCB_TRACK(b);t.SetStart(point(a));t.SetEnd(point(z));t.SetLayer(layer);t.SetWidth(p.FromMM(.1));t.SetNet(n);b.Add(t)
        pad('A',[0,0]);pad('B',[10,0])
        return b,n,track,pad,point

    def test_mid_segment_t_junction(self):
        b,n,t,pad,point=self.fixture();t([0,0],[10,0]);t([5,0],[5,3]);pad('S',[5,3]);b.BuildConnectivity()
        r=measure(b,'TEST','A.1','B.1',{})
        self.assertAlmostEqual(r['planar_length_mm'],10)
        self.assertEqual(len(r['topology']['branches']),1);self.assertFalse(r['tuning_ready'])

    def test_cycle_not_shortest_path(self):
        b,n,t,pad,point=self.fixture();t([0,0],[10,0]);t([0,0],[0,3]);t([0,3],[10,3]);t([10,3],[10,0]);b.BuildConnectivity()
        self.assertEqual(measure(b,'TEST','A.1','B.1',{})['status'],'ambiguous_cycle')

    def test_via_barrel_and_package_delay(self):
        b,n,t,pad,point=self.fixture();t([0,0],[2,0]);t([2,0],[8,0],p.In2_Cu);t([8,0],[10,0])
        for x in [2,8]:
            v=p.PCB_VIA(b);v.SetPosition(point([x,0]));v.SetWidth(p.FromMM(.45));v.SetDrill(p.FromMM(.2));v.SetViaType(p.VIATYPE_THROUGH);v.SetLayerPair(p.F_Cu,p.B_Cu);v.SetNet(n);b.Add(v)
        b.BuildConnectivity();model=dict(layers={'F.Cu':dict(z_mm=0,ps_per_mm=5),'In2.Cu':dict(z_mm=.8,ps_per_mm=7)},board_copper_span_mm=1.6,via_ps_per_mm=7,package_delay_ps={'A.1':10,'B.1':15})
        r=measure(b,'TEST','A.1','B.1',model)
        self.assertAlmostEqual(r['planar_length_mm'],10);self.assertAlmostEqual(r['barrel_length_mm'],1.6)
        self.assertAlmostEqual(r['total_delay_ps'],4*5+6*7+1.6*7+25)
        self.assertTrue(r['tuning_ready'])

    def test_direct_via_in_pad_has_outer_landing_without_track(self):
        b,n,t,pad,point=self.fixture();t([0,0],[10,0],p.In2_Cu)
        for x in [0,10]:
            v=p.PCB_VIA(b);v.SetPosition(point([x,0]));v.SetWidth(p.FromMM(.45));v.SetDrill(p.FromMM(.2));v.SetViaType(p.VIATYPE_THROUGH);v.SetLayerPair(p.F_Cu,p.B_Cu);v.SetNet(n);b.Add(v)
        b.BuildConnectivity()
        model=dict(layers={'F.Cu':dict(z_mm=0,ps_per_mm=5),'In2.Cu':dict(z_mm=.8,ps_per_mm=7)},board_copper_span_mm=1.6,via_ps_per_mm=7)
        r=measure(b,'TEST','A.1','B.1',model)
        self.assertAlmostEqual(r['planar_length_mm'],10)
        self.assertAlmostEqual(r['barrel_length_mm'],1.6)
        self.assertTrue(all(v['landings']==['F.Cu','In2.Cu'] for v in r['via_stubs']))

    def test_annular_side_contact_does_not_invent_a_pad_centre_path(self):
        b,n,t,pad,point=self.fixture();t([.25,0],[9.75,0],p.In2_Cu)
        for x in [.25,9.75]:
            v=p.PCB_VIA(b);v.SetPosition(point([x,0]));v.SetWidth(p.FromMM(.45));v.SetDrill(p.FromMM(.2));v.SetViaType(p.VIATYPE_THROUGH);v.SetLayerPair(p.F_Cu,p.B_Cu);v.SetNet(n);b.Add(v)
        b.BuildConnectivity()
        with self.assertRaisesRegex(ValueError,'Unrouted endpoint'):measure(b,'TEST','A.1','B.1',{})

    def test_explicit_pad_reference_keeps_complete_bent_path(self):
        b,n,t,pad,point=self.fixture();t([0,0],[.05,0]);t([.05,0],[1,1]);t([1,1],[10,0]);b.BuildConnectivity()
        with self.assertRaisesRegex(ValueError,'Multiple centreline contacts'):measure(b,'TEST','A.1','B.1',{})
        model=dict(pad_reference_points={'A.1':dict(xy_mm=[0,0],layer='F.Cu')})
        r=measure(b,'TEST','A.1','B.1',model)
        self.assertAlmostEqual(r['planar_length_mm'],.05+(.95**2+1)**.5+(9**2+1)**.5)
        self.assertFalse(r['topology']['off_path_edges'])
        model['pad_reference_points']['A.1']['xy_mm']=[.02,.02]
        with self.assertRaisesRegex(ValueError,'not a real centreline contact'):measure(b,'TEST','A.1','B.1',model)


if __name__=='__main__':unittest.main()
