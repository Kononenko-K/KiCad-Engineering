"""Native net-aware copper bridges and negative controls; no project writes."""
import unittest
import pcbnew as p,wx
from power_connectivity import audit_power_net
app=wx.App(False)


class NativePowerTests(unittest.TestCase):
    def fixture(self,gap=False,wrong_layer=False):
        b=p.BOARD();b.SetCopperLayerCount(4)
        n=p.NETINFO_ITEM(b,'POWER');b.Add(n)
        def pt(x,y):return p.VECTOR2I(p.FromMM(x),p.FromMM(y))
        for ref,x in [('A',0),('B',10)]:
            f=p.FOOTPRINT(b);f.SetReference(ref);b.Add(f)
            q=p.PAD(f);q.SetNumber('1');q.SetAttribute(p.PAD_ATTRIB_SMD)
            layers=p.LSET();layers.AddLayer(p.F_Cu);q.SetLayerSet(layers)
            q.SetShape(p.PAD_SHAPE_RECT);q.SetSize(pt(.5,.5));q.SetPosition(pt(x,0));q.SetNet(n);f.Add(q)
        # Neither polygon alone joins both pads; the middle shape contact matters.
        for start,end,layer in [(-.2,4.9 if gap else 5.1,p.F_Cu),(5,10.2,p.B_Cu if wrong_layer else p.F_Cu)]:
            shape=p.PCB_SHAPE(b);shape.SetShape(p.SHAPE_T_POLY);shape.SetLayer(layer)
            poly=p.SHAPE_POLY_SET();poly.NewOutline()
            for x,y in [(start,-.2),(end,-.2),(end,.2),(start,.2)]:poly.Append(pt(x,y))
            shape.SetPolyShape(poly);shape.SetFilled(True);shape.SetWidth(0);shape.SetNet(n);b.Add(shape)
        b.BuildConnectivity();return b

    def test_copper_shape_chain_connects_pads(self):
        r=audit_power_net(self.fixture(),'POWER',('A','1'))
        self.assertEqual(r['disconnected'],[]);self.assertEqual(len(r['components']),1)
        self.assertEqual(r['conductors'],4)

    def test_cut_bridge_disconnects_receiver(self):
        r=audit_power_net(self.fixture(gap=True),'POWER',('A','1'))
        self.assertEqual([q['pad'] for q in r['disconnected'] if q['pad']],['B.1'])
        self.assertEqual(len(r['components']),2)

    def test_copper_on_other_layer_cannot_supply_receiver(self):
        r=audit_power_net(self.fixture(wrong_layer=True),'POWER',('A','1'))
        self.assertEqual([q['pad'] for q in r['disconnected'] if q['pad']],['B.1'])

    def annulus_fixture(self,removed=False,hole_only=False,wrong_net=False):
        b=p.BOARD();b.SetCopperLayerCount(4);n=p.NETINFO_ITEM(b,'POWER');b.Add(n)
        def pt(x,y):return p.VECTOR2I(p.FromMM(x),p.FromMM(y))
        f=p.FOOTPRINT(b);f.SetReference('A');b.Add(f)
        q=p.PAD(f);q.SetNumber('1');q.SetAttribute(p.PAD_ATTRIB_SMD)
        layers=p.LSET();layers.AddLayer(p.F_Cu);q.SetLayerSet(layers)
        q.SetShape(p.PAD_SHAPE_RECT);q.SetSize(pt(.5,.5));q.SetPosition(pt(0,0));q.SetNet(n);f.Add(q)
        v=p.PCB_VIA(b);v.SetPosition(pt(0,0));v.SetWidth(p.FromMM(.45));v.SetDrill(p.FromMM(.2))
        v.SetLayerPair(p.F_Cu,p.B_Cu);v.SetViaType(p.VIATYPE_THROUGH);v.SetNet(n)
        v.SetRemoveUnconnected(removed);v.SetIsFree(True);b.Add(v)
        if wrong_net:
            other=p.NETINFO_ITEM(b,'OTHER');b.Add(other);v.SetNet(other)
        z=p.ZONE(b);z.SetLayer(p.B_Cu);z.SetNet(n);fill=p.SHAPE_POLY_SET();fill.NewOutline()
        radius=.05 if hole_only else .15
        for x,y in [(-radius,-radius),(radius,-radius),(radius,radius),(-radius,radius)]:fill.Append(pt(x,y))
        z.SetFilledPolysList(p.B_Cu,fill);z.SetIsFilled(True);b.Add(z);b.BuildConnectivity()
        return b,v

    def test_fill_inside_flashed_annulus_is_fed_without_native_layer_flag(self):
        b,v=self.annulus_fixture()
        self.assertFalse(b.GetConnectivity().IsConnectedOnLayer(v,p.B_Cu))
        self.assertTrue(v.FlashLayer(p.B_Cu))
        r=audit_power_net(b,'POWER',('A','1'))
        self.assertEqual(r['unfed_islands'],[]);self.assertEqual(r['disconnected'],[])

    def test_removed_annulus_does_not_feed_island(self):
        b,v=self.annulus_fixture(removed=True)
        self.assertFalse(v.FlashLayer(p.B_Cu))
        self.assertEqual(len(audit_power_net(b,'POWER',('A','1'))['unfed_islands']),1)

    def test_drill_void_is_not_annular_copper(self):
        b,v=self.annulus_fixture(hole_only=True)
        self.assertTrue(v.FlashLayer(p.B_Cu))
        self.assertEqual(len(audit_power_net(b,'POWER',('A','1'))['unfed_islands']),1)

    def test_wrong_net_annulus_does_not_feed_island(self):
        b,v=self.annulus_fixture(wrong_net=True)
        self.assertEqual(len(audit_power_net(b,'POWER',('A','1'))['unfed_islands']),1)

    def test_one_zone_with_two_islands_does_not_bridge_cut(self):
        b=self.fixture(gap=True);zone=p.ZONE(b);zone.SetLayer(p.F_Cu)
        zone.SetNet(next(q.GetNet() for f in b.GetFootprints() for q in f.Pads()))
        outline=zone.Outline();outline.NewOutline()
        for x,y in [(-1,-1),(11,-1),(11,1),(-1,1)]:outline.Append(p.FromMM(x),p.FromMM(y))
        fill=p.SHAPE_POLY_SET()
        for x0,x1 in [(-1,1),(9,11)]:
            fill.NewOutline()
            for x,y in [(x0,-1),(x1,-1),(x1,1),(x0,1)]:fill.Append(p.FromMM(x),p.FromMM(y))
        zone.SetFilledPolysList(p.F_Cu,fill);zone.SetIsFilled(True);b.Add(zone);b.BuildConnectivity()
        r=audit_power_net(b,'POWER',('A','1'))
        self.assertEqual(len(r['islands']),2)
        self.assertEqual([q['pad'] for q in r['disconnected'] if q['pad']],['B.1'])
        self.assertEqual(len(r['components']),2)


if __name__=='__main__':unittest.main()
