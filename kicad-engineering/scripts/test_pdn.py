"""Analytical and native controls for the multilayer DC diagnostic.

Run KiCad Python with the scientific environment on PYTHONPATH.
"""
import contextlib
import io
import unittest
import numpy as np
import pcbnew as p
import wx
from pdn_export import extract
from pdn_geometry import build, topology
from pdn_solver import mesh, solve_network
from test_native_power import NativePowerTests

app=wx.App(False)
STACK='(stackup (layer "F.Cu" (thickness 0.035)) (layer "d1" (thickness 0.465) (epsilon_r 4)) (layer "In1.Cu" (thickness 0.035)) (layer "d2" (thickness 0.465) (epsilon_r 4)) (layer "In2.Cu" (thickness 0.035)) (layer "d3" (thickness 0.465) (epsilon_r 4)) (layer "B.Cu" (thickness 0.035)))'


class PDNTests(unittest.TestCase):
    def network(self,n,u,v,g,fixed,loads):
        r=solve_network(n,u,v,g,fixed,np.array(loads,dtype=float))
        self.assertLess(r['kcl_error_a'],1e-8)
        self.assertLess(r['energy_relative_error'],1e-7)
        return r

    def test_parallel_barrels_analytical(self):
        # 2 equal barrels in parallel followed by a sheet resistance.
        for count in [1,2,4]:
            r=self.network(3,[0]*count+[1],[1]*count+[2],[100]*count+[50],[0],[0,0,1])
            self.assertAlmostEqual(r['drop'][2],.01/count+.02,places=11)
            np.testing.assert_allclose(r['edge_current'][:count],1/count,atol=1e-10)

    def test_floating_load_refused(self):
        with self.assertRaisesRegex(ValueError,'disconnected'):
            self.network(4,[0,2],[1,3],[100,100],[0],[0,0,0,1])

    def exported(self,b):
        with contextlib.redirect_stdout(io.StringIO()):
            native=extract(b,STACK,{'POWER':'A.1'})
        rail=native['rails'][0]
        return native,rail,build(native,rail)

    def test_native_contacts_and_negative_controls(self):
        fixture=NativePowerTests()
        for kwargs,connected in [({},True),({'removed':True},False),({'hole_only':True},False),({'wrong_net':True},False)]:
            b,via=fixture.annulus_fixture(**kwargs)
            native,rail,model=self.exported(b)
            # Isolated bottom fill must be distinguished from a barrel-fed fill.
            report=topology(native,rail,model)
            bottom=[r for r in report['components'] if r['layer']=='B.Cu' and r['area_mm2']>1e-6]
            if kwargs.get('hole_only'):
                # The global drill subtraction removes the fictitious copper.
                self.assertTrue(all(r['area_mm2']<.13 for r in bottom))
            elif connected:
                self.assertTrue(all(r['fed'] for r in bottom))
            else:
                self.assertTrue(any(not r['fed'] for r in bottom))
        for kwargs in [{'gap':True},{'wrong_layer':True}]:
            native,rail,model=self.exported(fixture.fixture(**kwargs))
            self.assertIn('B.1',topology(native,rail,model)['disconnected_items'])

    def board(self,split=True,parallel=False):
        b=p.BOARD();b.SetCopperLayerCount(4);net=p.NETINFO_ITEM(b,'POWER');b.Add(net)
        pt=lambda x,y:p.VECTOR2I(p.FromMM(x),p.FromMM(y))
        def fill(layer,rects):
            z=p.ZONE(b);z.SetLayer(layer);z.SetNet(net);poly=p.SHAPE_POLY_SET()
            for x0,y0,x1,y1 in rects:
                poly.NewOutline()
                for x,y in [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]:poly.Append(pt(x,y))
            z.SetFilledPolysList(layer,poly);z.SetIsFilled(True);b.Add(z)
        fill(p.F_Cu,[(0,0,4,2),(6,0,10,2)] if split else [(0,0,10,2)])
        if split:
            fill(p.B_Cu,[(2,0,8,2)])
            for x,y in [(3,1),(7,1)]+([(3,.5),(7,.5)] if parallel else []):
                via=p.PCB_VIA(b);via.SetNet(net);via.SetPosition(pt(x,y));via.SetWidth(p.FromMM(.45));via.SetDrill(p.FromMM(.2));via.SetLayerPair(p.F_Cu,p.B_Cu);via.SetViaType(p.VIATYPE_THROUGH);via.SetIsFree(True);b.Add(via)
        for ref,x in [('A',.1),('B',9.9)]:
            f=p.FOOTPRINT(b);f.SetReference(ref);f.SetLayer(p.F_Cu);b.Add(f)
            layers=p.LSET();layers.AddLayer(p.F_Cu)
            q=p.PAD(f);q.SetNumber('1');q.SetAttribute(p.PAD_ATTRIB_SMD);q.SetLayerSet(layers);q.SetShape(p.PAD_SHAPE_RECT);q.SetSize(pt(.2,2));q.SetPosition(pt(x,1));q.SetNet(net);f.Add(q)
        b.BuildConnectivity();return b

    def solve_fixture(self,b,pitch):
        native,rail,model=self.exported(b)
        cfg=dict(pitch_mm=pitch,barrel_plating_mm=.025,loads=[dict(pad='B.1',current_a=1)])
        with contextlib.redirect_stdout(io.StringIO()):
            m=mesh(native,rail,model,cfg)
        r=self.network(m['n'],m['u'],m['v'],m['g'],m['fixed'],m['loads'])
        return m,r

    def test_sheet_analytic_and_refinement(self):
        # Distributed extraction over the last 0.2-mm strip; source first strip
        # clamped. Integrating I(x)^2 gives L - source_width - 2*load_width/3.
        expected=1.724e-8/(.035*.001)*(10-.2-2*.2/3)/2
        errors=[]
        for pitch in [.05,.025]:
            m,r=self.solve_fixture(self.board(split=False),pitch)
            errors.append(abs(r['copper_loss_w']-expected))
        self.assertLess(errors[1],errors[0])
        self.assertLess(errors[1]/expected,.003)

    def test_split_layer_detour_and_parallel_repair(self):
        results=[]
        for parallel in [False,True]:
            pair=[]
            for pitch in [.05,.025]:
                m,r=self.solve_fixture(self.board(parallel=parallel),pitch)
                pair.append(r['copper_loss_w'])
                for row in m['barrels']:
                    current=abs(r['edge_current'][row['edge']])
                    if not parallel:
                        self.assertAlmostEqual(current,1,places=7)
                    else:
                        self.assertLess(current,.65)
                self.assertAlmostEqual(r['source_current_a'],1,places=7)
            self.assertLess(abs(pair[1]/pair[0]-1),.04)
            results.append(pair[1])
        self.assertLess(results[1],results[0]*.8)


if __name__=='__main__':
    unittest.main()
