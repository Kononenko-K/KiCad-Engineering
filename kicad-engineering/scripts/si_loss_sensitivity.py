"""Compare DC, skin and Debye models on an extracted channel; NumPy only."""
import argparse
import copy
import json
from pathlib import Path
import numpy as np
from quick_models import channel_transfer
from si_channel import simulate,svg_plot


def compare(channel,output):
    output.mkdir(parents=True,exist_ok=True)
    frequency=np.unique(np.r_[np.logspace(6,10,401),240e6,1e9,5e9,10e9])
    results={};arrays={'frequency_hz':frequency}
    modes={'dc_only':('dc','constant_lossless'),'skin_only':('surface','constant_lossless'),
           'debye_only':('dc','debye'),'combined':('surface','debye')}
    for name,(metal,dielectric) in modes.items():
        cfg=copy.deepcopy(channel)
        for e in cfg['elements']:
            if 'loss_model' in e:e['loss_model'].update(conductor_model=metal,dielectric_model=dielectric)
        h,vin,iin=channel_transfer(frequency,cfg)
        zref=cfg.get('reflection_reference_ohm',cfg['source_ohm'])
        reflection=(vin-zref*iin)/(vin+zref*iin)
        r,data,guard,delay=simulate(cfg)
        results[name]={k:v for k,v in r.items() if k not in ['config','limitations']}
        results[name]['frequency_samples']=[dict(frequency_hz=float(frequency[i]),
            relative_dc_gain_db=float(20*np.log10(abs(h[i])/r['dc_gain'])),reflection_abs=float(abs(reflection[i])))
            for i in [int(np.argmin(abs(frequency-f))) for f in [240e6,1e9,5e9,10e9]]]
        arrays[name+'_transfer']=h;arrays[name+'_reflection']=reflection
        folder=output/name;folder.mkdir(exist_ok=True)
        (folder/'channel.json').write_text(json.dumps(cfg,indent=2)+'\n')
        (folder/'report.json').write_text(json.dumps(r,indent=2)+'\n')
        samples=cfg.get('samples_per_ui',128);dt=r['dt_ps']*1e-12
        ix=np.arange(guard-samples,guard+4*samples)
        y=data['step_v'][ix];pad=max(.01,float(np.ptp(y))*.1)
        svg_plot(folder/'step.svg',[((ix-guard)*dt*1e9,data['step_v'][ix])],
                 (-samples*dt*1e9,4*samples*dt*1e9),(float(y.min()-pad),float(y.max()+pad)),name+' conditional receiver step','ns')
        curves=[]
        for bit in range(64,min(len(data['bits'])-3,320)):
            begin=guard+bit*samples+delay
            curves.append((np.arange(2*samples)/samples,data['received_v'][begin:begin+2*samples]))
        vals=np.concatenate([v for _,v in curves]);pad=max(.01,float(np.ptp(vals))*.1)
        svg_plot(folder/'eye.svg',curves,(0,2),(float(vals.min()-pad),float(vals.max()+pad)),
                 name+' conditional random NRZ; no jitter/noise/mask','UI')
    np.savez_compressed(output/'frequency.npz',**arrays)
    colors=['#555','#d66b18','#438845','#245fc2']
    curves=[];legend=[]
    for index,(name,color) in enumerate(zip(modes,colors)):
        gain=20*np.log10(abs(arrays[name+'_transfer'])/results[name]['dc_gain'])
        curves.append((name,color,gain));legend.append(f'<text x="80" y="{80+23*index}" fill="{color}">{name}</text>')
    ymin=min(-.1,min(float(g.min()) for _,_,g in curves));ymax=max(.05,max(float(g.max()) for _,_,g in curves))
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 650">',
         '<rect width="1000" height="650" fill="white"/>',
         '<text x="65" y="30">Channel voltage transfer relative to each DC gain; supported sections only vary</text>',
         '<rect x="65" y="55" width="890" height="530" fill="none" stroke="gray"/>']+legend
    for name,color,g in curves:
        points=' '.join('%.2f,%.2f'%(65+890*(np.log10(f)-6)/4,585-530*(v-ymin)/(ymax-ymin)) for f,v in zip(frequency,g))
        svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2"/>')
    svg.append(f'<text x="65" y="615">log frequency: 1 MHz .. 10 GHz; gain: {ymin:.3f} .. {ymax:.3f} dB</text></svg>')
    (output/'frequency.svg').write_text('\n'.join(svg))
    report=dict(scenarios=results,interpretation='Only supported sections change. Fallbacks, source and receiver remain explicit scenarios; no protocol compliance inference.')
    (output/'comparison.json').write_text(json.dumps(report,indent=2)+'\n');return report


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--config',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();compare(json.loads(a.config.read_text()),a.output)
