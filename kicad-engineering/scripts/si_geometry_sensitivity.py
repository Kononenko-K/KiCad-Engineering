"""Mesh/domain/material/geometry and explicit-fallback sensitivity; NumPy only.

Consumes si_geometry.py output. Changes electrical scenarios in memory, never
PCB geometry. A spread is sensitivity, not a statistical confidence interval.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import time
from si_cross_section import solve
from si_losses import attach
from si_channel import simulate


def sensitivity(report, channel, cache):
    started=time.monotonic(); results=[]
    refined=copy.deepcopy(channel)
    for section in report['sections']:
        inputs=section['inputs']; spec=inputs['spec']; pitch=inputs['pitch_mm']; variants={}
        for label,parameter,scale in [('mesh_half',None,1),('width_minus_10pct','width_mm',.9),
                                      ('width_plus_10pct','width_mm',1.1),('gap_minus_10pct','gap_mm',.9),
                                      ('gap_plus_10pct','gap_mm',1.1),('dk_minus_5pct','epsilon_r',.95),
                                      ('dk_plus_5pct','epsilon_r',1.05),('domain_6h',None,1)]:
            changed=copy.deepcopy(spec)
            if parameter=='epsilon_r':
                for d in changed['dielectrics']: d['epsilon_r']*=scale
            elif parameter: changed[parameter]*=scale
            solved=solve(changed,pitch/2,margin_heights=6 if label=='domain_6h' else 4,cache=cache)
            if label=='mesh_half': fine_section=solved
            variants[label]={k:solved[k] for k in ['z_diff_ohm','delay_ps_mm','nodes','solve_seconds','cache_hit']}
        fine=variants['mesh_half']
        for e in refined['elements']:
            if e.get('provenance')=='section:'+section['key']:
                e['z0_ohm']=fine['z_diff_ohm']; e['delay_ps']=e['length_mm']*fine['delay_ps_mm']
                if 'loss_model' in e:e['loss_model']=attach(fine_section,e['loss_model'])
        results.append(dict(key=section['key'],coarse_ohm=section['z_diff_ohm'],variants=variants,
                            mesh_relative_change=fine['z_diff_ohm']/section['z_diff_ohm']-1,
                            domain_relative_change=variants['domain_6h']['z_diff_ohm']/fine['z_diff_ohm']-1))
    scenarios={}
    for name in ['coarse','refined','fallback_70ohm','fallback_110ohm','fast_edge_100ps',
                 'low_source_fast_edge','low_source_fast_fallback70','low_source_fast_fallback110','time_step_half']:
        cfg=copy.deepcopy(channel if name=='coarse' else refined)
        if name.startswith('fallback_'):
            z=70 if name=='fallback_70ohm' else 110
            for e in cfg['elements']:
                if e.get('provenance','').startswith('assumed_'): e['z0_ohm']=z
        if name=='fast_edge_100ps': cfg['rise_ps']=100; cfg['samples_per_ui']=512
        if name.startswith('low_source_fast'):
            cfg['source_ohm']=20; cfg['rise_ps']=100; cfg['samples_per_ui']=512
            if 'fallback' in name:
                for e in cfg['elements']:
                    if e.get('provenance','').startswith('assumed_'):
                        e['z0_ohm']=70 if name.endswith('70') else 110
        if name=='time_step_half': cfg['samples_per_ui']*=2
        r,_,_,_=simulate(cfg)
        scenarios[name]={k:r[k] for k in ['rising_step_max_v','rising_overshoot_v',
                        'falling_undershoot_v','eye_worst_sampled_opening_v','nominal_flight_ps','dt_ps']}
        scenarios[name]['reflection']=r['reflection']
    return dict(board_sha256=report['board_sha256'],sections=results,channel_scenarios=scenarios,
                elapsed_seconds=time.monotonic()-started,
                interpretation='Geometry/material variations and 70/110-ohm fallbacks are sensitivity probes, not manufacturing tolerance bounds or a confidence interval.'),refined


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--input',type=Path,required=True)
    ap.add_argument('--cache',type=Path,required=True); ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args(); report=json.loads((a.input/'geometry.json').read_text()); channel=json.loads((a.input/'channel.json').read_text())
    result,refined=sensitivity(report,channel,a.cache); a.output.mkdir(parents=True,exist_ok=True)
    (a.output/'sensitivity.json').write_text(json.dumps(result,indent=2)+'\n')
    refined['geometry_provenance']['mesh_refinement']='section pitch halved; sensitivity.json'
    refined['geometry_provenance']['report']=os.path.relpath(a.input/'geometry.json',a.output)
    (a.output/'channel.json').write_text(json.dumps(refined,indent=2)+'\n'); print(json.dumps(result,indent=2))


if __name__=='__main__': main()
