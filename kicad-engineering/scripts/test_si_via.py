"""Coupon raster and wave/Touchstone conventions; no openEMS dependency."""
import unittest
import copy
import numpy as np
from si_via import rectangles,mixed_mode,touchstone,probe_health
from si_via_network import scattering_from_waves,line_s,s_to_chain,chain_to_s,lc_chain,fit_lc,ladder_chain
from si_via_mesh import build_mesh,port_layout,copper_bounds
from si_via_native import merge_soft_features,add_copper


def coupon_fixture():
    stack=[];z=0
    for name,t,er in [('F.Cu',.05,None),('d1',.1,4),('In1.Cu',.018,None),
                      ('d2',.08,4),('In2.Cu',.018,None),('d3',.1,4),
                      ('In3.Cu',.018,None),('d4',.2,4),('B.Cu',.05,None)]:
        section=dict(z0_mm=z,z1_mm=z+t,thickness_mm=t)
        if er:section['epsilon_r']=er
        stack.append(dict(name=name,copper=er is None,z0_mm=z,z1_mm=z+t,sections=[section]));z+=t
    origin=.025;depths={s['name']:(s['z0_mm']+s['z1_mm'])/2-origin for s in stack if s['copper']}
    vias=[dict(xy_mm=[0,y],drill_mm=.2,pads_mm={k:.45 for k in depths}) for y in [-.28,.28]]
    return dict(stack=stack,stack_z_origin_mm=origin,copper_z_mm=depths,signal_vias=vias,
                return_vias=[dict(xy_mm=[.35,.8],drill_mm=.2,pads_mm={k:.45 for k in depths})],
                from_layer='F.Cu',to_layer='In2.Cu',planes=[dict(layer=k,z_mm=depths[k]) for k in ['In1.Cu','In3.Cu']],
                settings=dict(radius_mm=2,air_mm=.5,launch_mm=1.4,trace_width_mm=.1016,port_length_mm=.05))


class ViaTests(unittest.TestCase):
    def test_locked_crop_mesh_preserves_ports_and_rejects_shifted_references(self):
        c=coupon_fixture();ports=port_layout(c);c['settings']['coupon_kind']='native'
        c['native_model']=dict(ports=ports,vias=c['signal_vias']+c['return_vias'],polygons=[],signal_nets=[])
        axes,info=build_mesh(c,.025)
        c['settings']['mesh_axes_mm']={k:v.tolist() for k,v in axes.items()}
        # Changing the copper extent cannot move the explicit port grid.
        c['settings'].update(domain_radius_mm=2,radius_mm=1.8)
        locked,report=build_mesh(c,.02)
        for k in axes:np.testing.assert_array_equal(locked[k],axes[k])
        self.assertTrue(report['explicit_mesh'])
        for mode in ['port','surface','boundary','nonfinite','reversed']:
            bad=copy.deepcopy(c);mesh=bad['settings']['mesh_axes_mm']
            if mode=='port':bad['native_model']['ports'][0]['start'][0]+=.001
            elif mode=='surface':
                j=int(np.argmin(abs(np.asarray(mesh['z'])-copper_bounds(c)['F.Cu'][1])))
                mesh['z'][j]+=.001
            elif mode=='boundary':mesh['x'][0]-=.1
            elif mode=='nonfinite':mesh['x'][2]=float('nan')
            else:mesh['x'][2]=mesh['x'][1]
            with self.subTest(mode=mode),self.assertRaises(ValueError):build_mesh(bad,.025)

    def test_raw_probe_guard_rejects_finite_runaway_hidden_by_ratios(self):
        stable=np.exp(-np.arange(100)/10);health=probe_health(stable)
        self.assertLess(health['tail_energy_fraction'],1e-7)
        with self.assertRaises(ValueError):probe_health(np.array([0.,1.,1e12]))
        with self.assertRaises(ValueError):probe_health(np.array([0.,np.inf]))

    def test_raster_preserves_hole_and_island(self):
        mask=np.zeros((7,9),bool);mask[1:6,1:6]=True;mask[2:4,2:4]=False;mask[0,8]=True
        x=np.arange(10)*.025;y=np.arange(8)*.025
        result=rectangles(mask,x,y);reconstructed=np.zeros_like(mask,int)
        for x0,x1,y0,y1 in result:
            reconstructed[np.ix_((y[:-1]>=y0)&(y[:-1]<y1),(x[:-1]>=x0)&(x[:-1]<x1))]+=1
        np.testing.assert_array_equal(reconstructed,mask.astype(int))

    def test_skew_mode_conversion_and_power(self):
        phase=.37;a=np.exp(1j*phase);b=np.exp(-1j*phase)
        s=np.zeros((1,4,4),complex);s[0,2,0]=s[0,0,2]=a;s[0,3,1]=s[0,1,3]=b
        m=mixed_mode(s)[0]
        self.assertAlmostEqual(abs(m[1,0]),np.cos(phase))
        self.assertAlmostEqual(abs(m[3,0]),np.sin(phase))
        np.testing.assert_allclose(m.conj().T@m,np.eye(4),atol=1e-14)

    def test_touchstone_four_port_row_order(self):
        s=(np.arange(16).reshape(1,4,4)+1j*np.arange(16,32).reshape(1,4,4))/100
        text=touchstone([1e9],s,45)
        rows=[row for row in text.splitlines() if not row.startswith(('!','#'))]
        self.assertEqual(len(rows),4)
        values=np.array([float(v) for row in rows for v in row.split()])
        self.assertEqual(values[0],1e9)
        # Independent row-major reader; deliberately asymmetric fixture.
        matrix=(values[1::2]+1j*values[2::2]).reshape(4,4)
        np.testing.assert_allclose(matrix,s[0]);self.assertNotEqual(matrix[0,1],matrix[1,0])

    def test_wave_matrix_recovers_network_with_mismatched_sources(self):
        rng=np.random.default_rng(17);a=np.eye(4)[None,:,:]+.07*(rng.normal(size=(3,4,4))+1j*rng.normal(size=(3,4,4)))
        s=np.zeros((3,4,4),complex);phase=np.exp(-1j*np.array([.1,.2,.7]))
        s[:,0,2]=s[:,2,0]=phase;s[:,1,3]=s[:,3,1]=phase
        result,check=scattering_from_waves(a,s@a)
        np.testing.assert_allclose(result,s,atol=1e-14)
        self.assertGreater(check['maximum_change_from_single_excitation_ratio'],.01)
        with self.assertRaises(ValueError):scattering_from_waves(np.ones((1,4,4)),np.ones((1,4,4)))

    def test_uniform_line_power_and_phase(self):
        f=np.array([0,1e9,5e9]);s=line_s(f,110,20e-12,90)
        np.testing.assert_allclose(s.conj().transpose(0,2,1)@s,np.broadcast_to(np.eye(2),(3,2,2)),atol=1e-14)
        matched=line_s(f,90,20e-12,90)
        np.testing.assert_allclose(matched[:,1,0],np.exp(-2j*np.pi*f*20e-12))

    def test_passive_fixture_identification_and_chain_conventions(self):
        f=np.linspace(1e8,5e9,101);line=line_s(f,110,15e-12,90)
        t=s_to_chain(line);np.testing.assert_allclose(chain_to_s(t),line,atol=1e-14)
        fixture=lc_chain(f,[.08,.025],90,True)
        measured=chain_to_s(fixture@t@fixture)
        fit=fit_lc(f,measured,90,line)
        self.assertTrue(fit['fit_accepted'])
        np.testing.assert_allclose(fit['parameters'],[.08,.025],atol=1e-7)
        corrected=chain_to_s(np.linalg.inv(fixture)@s_to_chain(measured)@np.linalg.inv(fixture))
        np.testing.assert_allclose(corrected,line,atol=1e-14)

    def test_t_network_fit_and_negative_element_rejection(self):
        f=np.linspace(1e8,5e9,101)
        for params,accepted in [([.4,.2,.6],True),([-.1,.2,.6],False)]:
            fit=fit_lc(f,chain_to_s(lc_chain(f,params,90)),90)
            self.assertEqual(fit['fit_accepted'],accepted)
            np.testing.assert_allclose(fit['parameters'],params,atol=1e-7)

    def test_series_fixture_refits_instead_of_clipping(self):
        f=np.linspace(1e8,5e9,101);line=line_s(f,110,15e-12,90)
        fixture=lc_chain(f,[.08,-.0002],90,True)
        measured=chain_to_s(fixture@s_to_chain(line)@fixture)
        rejected=fit_lc(f,measured,90,line)
        self.assertFalse(rejected['fit_accepted'])
        constrained=fit_lc(f,measured,90,line,series_fixture=True)
        self.assertTrue(constrained['fit_accepted']);self.assertEqual(constrained['parameters'][1],0)
        self.assertGreater(abs(constrained['parameters'][0]-rejected['parameters'][0]),1e-5)
        self.assertGreater(constrained['maximum_complex_s_error'],rejected['maximum_complex_s_error'])

    def test_passive_ladder_reconstructs_distributed_response(self):
        f=np.linspace(1e8,5e9,101);parameters=[.2,.18,.6,.14,.25]
        target=chain_to_s(ladder_chain(f,parameters,90));fit=fit_lc(f,target,90,ladder=True)
        self.assertTrue(fit['fit_accepted']);self.assertLess(fit['maximum_complex_s_error'],1e-6)
        extended=chain_to_s(ladder_chain(np.linspace(0,1e11,1001),fit['parameters'],90))
        self.assertLessEqual(np.linalg.svd(extended,compute_uv=False).max(),1+1e-10)

    def test_native_surfaces_and_fixed_measurement_planes(self):
        c=coupon_fixture();bounds=copper_bounds(c);layout=port_layout(c)
        self.assertAlmostEqual(layout[0]['start'][2]-layout[0]['stop'][2],.1)
        self.assertAlmostEqual(bounds['F.Cu'][1]-bounds['F.Cu'][0],.05)
        for pitch in [.04,.025]:
            axes,info=build_mesh(c,pitch)
            self.assertLess(info['nodes'],1500000)
            for port in layout:
                for x in [port['start'][0],port['stop'][0],(port['start'][0]+port['stop'][0])/2]:
                    self.assertTrue(np.any(np.isclose(axes['x'],x,atol=1e-10)))
            for values in bounds.values():
                for z in values:self.assertTrue(np.any(np.isclose(axes['z'],z,atol=1e-10)))
            for a in axes.values():self.assertTrue(np.all(np.diff(a)>0))

    def test_through_ports_share_layer_and_face_each_other(self):
        c=coupon_fixture();c['settings']['coupon_kind']='through_from';ports=port_layout(c)
        self.assertTrue(all(p['layer']=='F.Cu' for p in ports))
        self.assertLess(ports[0]['stop'][0],0);self.assertGreater(ports[2]['stop'][0],0)
        build_mesh(c,.025)
        c['settings']['max_grid_nodes']=10
        with self.assertRaises(ValueError):build_mesh(c,.025)

    def test_native_ports_survive_conflicting_edge_mesh_hints(self):
        lines=merge_soft_features([0,.1],[.002,.051,.054,.099],.005)
        self.assertIn(0,lines);self.assertIn(.1,lines)
        self.assertTrue(np.all(np.diff(lines)>=.005))
        with self.assertRaises(ValueError):merge_soft_features([0,.001],[],.005)
        c=coupon_fixture();ports=port_layout(c)
        c['settings']['coupon_kind']='native'
        c['native_model']=dict(ports=ports,vias=c['signal_vias']+c['return_vias'],polygons=[],signal_nets=[])
        for pitch in [.04,.025]:
            axes,info=build_mesh(c,pitch)
            for port in ports:
                for x in [port['start'][0],port['stop'][0],(port['start'][0]+port['stop'][0])/2]:
                    self.assertLess(np.min(abs(axes['x']-x)),1e-9)
                y=(port['start'][1]+port['stop'][1])/2
                self.assertLess(np.min(abs(axes['y']-y)),1e-9)
            self.assertEqual(info['kind'],'native')

    def test_native_copper_uses_individual_thickness_and_flash_state(self):
        class Metal:
            def __init__(self):self.boxes=[];self.polygons=[];self.cylinders=[]
            def AddBox(self,*args,**kw):self.boxes.append((args,kw))
            def AddLinPoly(self,**kw):self.polygons.append(kw)
            def AddCylinder(self,*args,**kw):self.cylinders.append((args,kw))
        c=coupon_fixture();v=dict(c['signal_vias'][0]);v['flashed_layers']=['F.Cu']
        c['settings']['plating_mm']=.025
        c['native_model']=dict(fills=[dict(layer='In1.Cu',rectangles_mm=[[-1,1,-1,1]])],
            polygons=[dict(layer='F.Cu',points_mm=[[0,0],[1,0],[1,.1]])],vias=[v])
        m=Metal();add_copper(m,c);bounds=copper_bounds(c)
        self.assertAlmostEqual(m.polygons[0]['length'],.05)
        self.assertEqual(len(m.cylinders),2)
        self.assertAlmostEqual(m.cylinders[0][1]['radius'],.125)
        self.assertAlmostEqual(m.cylinders[1][0][1][2]-m.cylinders[1][0][0][2],.05)
        self.assertEqual(m.boxes[0][0][0][2],bounds['In1.Cu'][0])

    def test_native_domain_padding_keeps_port_planes_and_copper_crop(self):
        c=coupon_fixture();ports=port_layout(c);c['settings']['coupon_kind']='native'
        c['native_model']=dict(ports=ports,vias=c['signal_vias']+c['return_vias'],polygons=[],signal_nets=[])
        original_bounds=copper_bounds(c);c['settings']['domain_radius_mm']=3.7
        axes,info=build_mesh(c,.025)
        self.assertEqual(info['ports'],ports);self.assertEqual(copper_bounds(c),original_bounds)
        self.assertEqual(c['settings']['radius_mm'],2)
        self.assertAlmostEqual(axes['x'][0],-3.7);self.assertAlmostEqual(axes['y'][-1],3.7)
        c['settings']['domain_radius_mm']=1.9
        with self.assertRaises(ValueError):build_mesh(c,.025)


if __name__=='__main__':unittest.main()
