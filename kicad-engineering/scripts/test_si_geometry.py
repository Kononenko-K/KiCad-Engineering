"""Independent electrostatic scaling, analytic capacitance and geometry checks."""
import unittest
import math
import numpy as np
from si_cross_section import EPS0, capacitance, solve, parse_stack


def section(w=.1, g=.12, er=4):
    return dict(width_mm=w, gap_mm=g, thickness_mm=.02, signal_z_mm=.1,
                height_mm=.22, dielectrics=[dict(z0_mm=0, z1_mm=.1, epsilon_r=er),
                dict(z0_mm=.12, z1_mm=.22, epsilon_r=er)])


class ElectrostaticTests(unittest.TestCase):
    def test_parallel_plate_energy(self):
        # Exact V=z with all boundaries prescribed; C=epsilon*width/height.
        x=np.linspace(0, 2, 41); z=np.linspace(0, 1, 21)
        v=np.full((21,41), np.nan); v[0,:]=0; v[-1,:]=1
        v[:,0]=z; v[:,-1]=z
        c,_=capacitance(x,z,v,[(0,1,3)])
        self.assertAlmostEqual(c/(EPS0*3*2),1,places=8)

    def test_homogeneous_velocity_and_geometry(self):
        base=solve(section(), .01)
        self.assertAlmostEqual(base['effective_dk'],4,places=7)
        self.assertAlmostEqual(base['delay_ps_mm'],2/0.299792458,places=7)
        wide=solve(section(w=.14), .01); loose=solve(section(g=.24), .01)
        self.assertLess(wide['z_diff_ohm'],base['z_diff_ohm'])
        self.assertGreater(loose['z_diff_ohm'],base['z_diff_ohm'])

    def test_mesh_and_domain_convergence(self):
        a=solve(section(), .01); b=solve(section(), .005)
        c=solve(section(), .005, margin_heights=6)
        self.assertLess(abs(a['z_diff_ohm']/b['z_diff_ohm']-1),.04)
        self.assertLess(abs(c['z_diff_ohm']/b['z_diff_ohm']-1),.002)

    def test_native_repeated_sublayers(self):
        s=parse_stack('(stackup (layer "F.Cu" (thickness .035)) '
                     '(layer "dielectric 1" (thickness .08) (epsilon_r 4) addsublayer '
                     '(thickness .09) (epsilon_r 5)) (layer "B.Cu" (thickness .035)))')
        self.assertEqual(len(s[1]['sections']),2)
        self.assertAlmostEqual(s[-1]['z0_mm'],.205)

    def test_thin_isolated_stripline_conformal_solution(self):
        # Two widely separated thin traces: Zdiff approaches twice the exact
        # conformal-map single-strip impedance, independently of this mesh.
        def elliptic(k):
            a,b=1.,math.sqrt(1-k*k)
            for _ in range(12): a,b=(a+b)/2,math.sqrt(a*b)
            return math.pi/(2*a)
        w=.1; h=.2; t=.00001; z=(h-t)/2
        spec=dict(width_mm=w,gap_mm=1.,thickness_mm=t,signal_z_mm=z,height_mm=h,
                  dielectrics=[dict(z0_mm=0,z1_mm=z,epsilon_r=4),dict(z0_mm=z+t,z1_mm=h,epsilon_r=4)])
        k=math.tanh(math.pi*w/(2*h)); exact=2*30*math.pi/2*elliptic(math.sqrt(1-k*k))/elliptic(k)
        result=solve(spec,.004)
        self.assertLess(abs(result['z_diff_ohm']/exact-1),.025)


if __name__=='__main__': unittest.main()
