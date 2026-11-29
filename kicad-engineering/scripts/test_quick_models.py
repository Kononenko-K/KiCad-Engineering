"""Analytical regression fixtures for the approximate engineering models."""
import unittest
import numpy as np
from quick_models import solve_sheet,channel_transfer,unique_path
from si_channel import simulate


class SheetTests(unittest.TestCase):
    def rectangle(self,nx,ny,pitch):
        mask=np.ones((ny,nx),bool)
        return solve_sheet(mask,{y*nx:1. for y in range(ny)},
                           {y*nx+nx-1:1/ny for y in range(ny)},pitch,.035)

    def test_rectangular_sheet_ohms_law_and_energy(self):
        nx,ny=41,10;r=self.rectangle(nx,ny,.1)
        expected=1.724e-8*(nx-1)/(.035e-3*ny)
        self.assertAlmostEqual(1-r['voltage'][0,-1],expected,places=10)
        self.assertAlmostEqual(r['copper_loss_w'],expected,places=10)
        self.assertLess(abs(r['energy_balance_error_w']),1e-9)
        self.assertAlmostEqual(sum(r['source_current_a'].values()),1,places=8)
        self.assertAlmostEqual(r['current_density'].max(),1/(ny*.1*.035),places=6)

    def test_same_rectangle_two_meshes(self):
        a=self.rectangle(41,10,.1);b=self.rectangle(81,20,.05)
        self.assertAlmostEqual(a['voltage'][0,-1],b['voltage'][0,-1],places=9)

    def test_unfed_load_is_rejected(self):
        mask=np.array([[True,False,True],[True,False,True]])
        with self.assertRaisesRegex(ValueError,'no voltage source'):
            solve_sheet(mask,{0:1},{2:.1},.1,.035)

    def test_floating_unloaded_island(self):
        r=solve_sheet(np.array([[True,True,False,True]]),{0:1},{1:.1},.1,.035)
        self.assertEqual(r['floating_cells'],1)
        self.assertTrue(np.isnan(r['voltage'][0,3]))

    def test_diagonal_density_is_vector_magnitude(self):
        n=5;pitch=.1;slope=.001
        fixed={y*n+x:1-slope*(x+y) for y in range(n) for x in range(n) if x in [0,n-1] or y in [0,n-1]}
        r=solve_sheet(np.ones((n,n),bool),fixed,{},pitch,.035)
        expected=np.sqrt(2)*slope/(1.724e-8*pitch*1000)
        self.assertAlmostEqual(r['current_density'][2,2],expected,places=6)


class TransmissionLineTests(unittest.TestCase):
    def test_matched_line_exact_delay(self):
        f=np.linspace(0,4e9,1001);delay=250e-12
        cfg=dict(source_ohm=50,load_ohm=50,elements=[dict(type='line',z0_ohm=50,delay_ps=250)])
        h,_,_=channel_transfer(f,cfg)
        np.testing.assert_allclose(h,.5*np.exp(-2j*np.pi*f*delay),rtol=1e-12,atol=1e-12)

    def test_open_line_matched_source_doubles_incident_wave(self):
        f=np.linspace(0,4e9,1001)
        h,_,_=channel_transfer(f,dict(source_ohm=50,load_ohm=None,elements=[dict(type='line',z0_ohm=50,delay_ps=250)]))
        np.testing.assert_allclose(h,np.exp(-2j*np.pi*f*250e-12),rtol=1e-12,atol=1e-12)

    def test_lumped_rc_analytic(self):
        f=np.linspace(0,3e9,500);cfg=dict(source_ohm=50,load_ohm=None,load_pf=2,elements=[dict(type='series',r_ohm=25)])
        h,_,_=channel_transfer(f,cfg)
        np.testing.assert_allclose(h,1/(1+2j*np.pi*f*75*2e-12),atol=1e-12)

    def test_dc_loss(self):
        h,_,_=channel_transfer([0],dict(source_ohm=50,load_ohm=50,elements=[dict(type='line',z0_ohm=50,delay_ps=250,r_ohm=10)]))
        self.assertAlmostEqual(h[0].real,50/110)

    def scenario(self,rs,samples=128):
        return dict(mode='single_ended',source_ohm=rs,load_ohm=None,load_pf=0,
                    elements=[dict(type='line',z0_ohm=50,delay_ps=500)],
                    low_v=0,high_v=1,rise_ps=200,bit_rate_hz=100e6,samples_per_ui=samples,bits=128)

    def test_reflection_overshoot_and_time_convergence(self):
        # dt <= tr/12; a low-Z source and open load give first plateau 2Z/(Z+Rs).
        a,_,_,_=simulate(self.scenario(5,1024));b,_,_,_=simulate(self.scenario(5,2048))
        self.assertAlmostEqual(a['rising_step_max_v'],100/55,delta=.01)
        self.assertAlmostEqual(a['rising_step_max_v'],b['rising_step_max_v'],delta=.003)
        self.assertGreater(a['rising_overshoot_v'],.8)


class PathTests(unittest.TestCase):
    def test_branch_is_not_added_to_channel_length(self):
        e=[('a','b',{}),('b','c',{}),('b','stub',{})]
        r=unique_path(e,'a','c');self.assertEqual(r['path'],[0,1]);self.assertEqual(r['off_path_edges'],[2])

    def test_parallel_route_is_ambiguous(self):
        r=unique_path([('a','b',{}),('a','c',{}),('c','b',{})],'a','b')
        self.assertEqual(r['cycles'],1);self.assertIsNone(r['path'])

    def test_disconnected(self):
        with self.assertRaises(ValueError):unique_path([('a','b',{}),('c','d',{})],'a','d')


if __name__=='__main__':unittest.main()
