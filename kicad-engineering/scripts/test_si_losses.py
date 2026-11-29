"""Independent causal material/slab checks and geometry-backed channel tests."""
import copy
import math
import unittest
import numpy as np
from si_losses import permittivity,effective_slab_impedance,line_zy,attach,MU0
from si_cross_section import solve
from quick_models import channel_transfer
from si_channel import simulate


def strip():
    return dict(width_mm=.1,gap_mm=.12,thickness_mm=.02,signal_z_mm=.1,height_mm=.22,
                dielectrics=[dict(z0_mm=0,z1_mm=.1,epsilon_r=4,loss_tangent=.02),
                             dict(z0_mm=.12,z1_mm=.22,epsilon_r=4,loss_tangent=.02)])


SETTINGS=dict(sigma_s_m=58e6,reference_hz=1e9,relaxation_low_hz=1e3,relaxation_high_hz=1e12)


class LossTests(unittest.TestCase):
    def test_debye_reference_passivity_and_limits(self):
        f=np.r_[0,np.logspace(0,16,1000)]
        e=permittivity(f,4,.02,1e9,1e3,1e12);ref=permittivity([1e9],4,.02,1e9,1e3,1e12)[0]
        self.assertAlmostEqual(ref.real,4);self.assertAlmostEqual(-ref.imag/ref.real,.02)
        self.assertTrue(np.all(e.real>=1));self.assertTrue(np.all(e.imag<=0));self.assertEqual(e[0].imag,0)
        self.assertLess(abs(e[-1].imag),1e-4)

    def test_symmetric_wide_slab_dc_internal_l_and_skin_limit(self):
        w=.001;t=35e-6;sigma=58e6;rdc=1/(sigma*w*t);factor=1/(2*w)
        z=effective_slab_impedance([0,1,1e11],factor,rdc,sigma)
        self.assertAlmostEqual(z[0].real,rdc)
        self.assertAlmostEqual(z[1].imag/(2*math.pi),MU0*t/(12*w),delta=1e-15)
        expected=factor*math.sqrt(math.pi*1e11*MU0/sigma)
        self.assertAlmostEqual(z[-1].real/expected,1,places=8)
        self.assertAlmostEqual(z[-1].imag/expected,1,places=8)

    def test_energy_and_vacuum_current_normalization(self):
        section=solve(strip(),.004)
        self.assertAlmostEqual(sum(d['energy_fraction'] for d in section['dielectric_participation']),1,places=9)
        np.testing.assert_allclose(section['surface_factors']['normalized_signal_charge'],[1,-1],atol=1e-7)
        self.assertGreater(section['surface_factors']['reference_per_m'],0)

    def test_loss_channel_passivity_and_causality(self):
        section=solve(strip(),.004)
        element=dict(type='line',z0_ohm=section['z_diff_ohm'],delay_ps=30*section['delay_ps_mm'],
                     length_mm=30,loss_model=attach(section,SETTINGS))
        cfg=dict(mode='differential',elements=[element],source_ohm=90,load_ohm=90,
                 low_v=-.8,high_v=.8,rise_ps=200,bit_rate_hz=1e9,samples_per_ui=128,bits=128)
        f=np.r_[0,np.logspace(3,11,500)];z,y=line_zy(f,element)
        self.assertTrue(np.all(z.real>0));self.assertTrue(np.all(y.real>=0))
        h,vin,iin=channel_transfer(f,cfg)
        self.assertTrue(np.all(4*np.abs(h)**2<=1+1e-10))
        self.assertTrue(np.all(np.abs((vin-90*iin)/(vin+90*iin))<=1+1e-10))
        r,_,_,_=simulate(cfg)
        self.assertLess(r['impulse_late_energy_fraction'],1e-5)

    def test_mask_changes_capacitance_and_velocity(self):
        spec=dict(kind='coated_microstrip',width_mm=.1,gap_mm=.15,thickness_mm=.035,
                  substrate_height_mm=.0784,signal_z_mm=.0784,height_mm=.8,
                  dielectrics=[dict(z0_mm=0,z1_mm=.0784,epsilon_r=4,loss_tangent=.02)],
                  mask=dict(over_substrate_mm=.02,over_trace_mm=.015,side_mm=.015,epsilon_r=1.,loss_tangent=0.))
        bare=solve(spec,.006);spec['mask'].update(epsilon_r=3.5,loss_tangent=.025);coated=solve(spec,.006)
        self.assertLess(coated['z_diff_ohm'],bare['z_diff_ohm'])
        self.assertGreater(coated['delay_ps_mm'],bare['delay_ps_mm'])
        self.assertGreater(sum(d['energy_fraction'] for d in coated['dielectric_participation'] if d['epsilon_r']==3.5),.01)
        self.assertAlmostEqual(coated['c_vacuum_pf_mm'],bare['c_vacuum_pf_mm'],places=10)

    def test_dc_switch_matches_legacy_channel(self):
        section=solve(strip(),.004)
        element=dict(type='line',z0_ohm=section['z_diff_ohm'],delay_ps=30*section['delay_ps_mm'],
                     length_mm=30,loss_model=attach(section,SETTINGS))
        element['loss_model'].update(conductor_model='dc',dielectric_model='constant_lossless')
        legacy=copy.deepcopy(element);legacy.pop('loss_model')
        legacy['r_ohm']=2*.03/(58e6*.1*.02*1e-6)
        f=np.r_[0,np.logspace(3,11,100)]
        a=channel_transfer(f,dict(elements=[element],source_ohm=90,load_ohm=90))[0]
        b=channel_transfer(f,dict(elements=[legacy],source_ohm=90,load_ohm=90))[0]
        np.testing.assert_allclose(a,b,rtol=1e-12,atol=1e-14)


if __name__=='__main__':unittest.main()
