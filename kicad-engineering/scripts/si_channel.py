"""Fast scalar transmission-line scenarios, not protocol/IBIS compliance.

NumPy only. JSON specifies mode, source_ohm, load_ohm (null=open), load_pf,
elements, low_v, high_v, rise_ps, bit_rate_hz. Writes step/eye SVG, NPZ, JSON.
All impedances/voltages must use the same single-ended or differential mode.
"""
import argparse
import hashlib
import html
import json
import math
from pathlib import Path
import numpy as np
from quick_models import channel_transfer, positive


def svg_plot(path, curves, xlim, ylim, title, xlabel):
    x0,x1=xlim; y0,y1=ylim
    parts=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 650">','<rect width="1000" height="650" fill="white"/>',
           '<text x="65" y="30" font-size="18">'+html.escape(title)+'</text>',
           '<rect x="65" y="55" width="890" height="530" fill="none" stroke="gray"/>',
           f'<text x="65" y="615" font-size="15">{html.escape(xlabel)}: {x0:.4g} .. {x1:.4g}; voltage: {y0:.4g} .. {y1:.4g} V</text>']
    for x,y in curves:
        points=' '.join(f'{65+890*(xx-x0)/(x1-x0):.2f},{585-530*(yy-y0)/(y1-y0):.2f}' for xx,yy in zip(x,y))
        parts.append('<polyline points="'+points+'" fill="none" stroke="#176ab5" stroke-width="1" opacity="0.2"/>')
    parts.append('</svg>');path.write_text('\n'.join(parts))


def simulate(cfg):
    if cfg['mode'] not in ['single_ended','differential']: raise ValueError('Specify one scalar mode')
    bitrate=positive(cfg['bit_rate_hz'],'bit rate'); rise=positive(cfg['rise_ps'],'rise time')*1e-12
    low=float(cfg['low_v']); high=float(cfg['high_v'])
    if not math.isfinite(low) or not math.isfinite(high) or high<=low: raise ValueError('Invalid source voltage levels')
    samples=int(cfg.get('samples_per_ui',128)); bits_count=int(cfg.get('bits',512))
    if samples<32 or bits_count<128 or bits_count>4096: raise ValueError('Use >=32 samples/UI and 128..4096 bits')
    ui=1/bitrate; dt=ui/samples
    if dt>rise/12: raise ValueError('Insufficient samples across the source rise time')
    flight=sum(e.get('delay_ps',0) for e in cfg['elements'] if e['type']=='line')*1e-12
    guard=max(64*samples,math.ceil(40*flight/dt))
    count=bits_count*samples+2*guard; n=1<<(2*count-1).bit_length()
    if n>2**21: raise ValueError('FFT exceeds the quick-model work budget')
    f=np.fft.rfftfreq(n,dt); h,vin,iin=channel_transfer(f,cfg)
    # Two equal causal poles: step=1-(1+t/tau)*exp(-t/tau).
    # Its 10-90% rise is 3.3579085615*tau; the smooth initial slope reduces
    # band-edge truncation artifacts compared with a single-pole source edge.
    source_filter=1/(1+2j*np.pi*f*rise/3.3579085615)**2; total=h*source_filter
    impulse=np.fft.irfft(total,n); energy=float(np.sum(impulse**2))
    # Late energy includes wraparound/noncausal discretization near FFT end.
    tail=float(np.sum(impulse[n//2:]**2)/energy)
    if tail>1e-3: raise ValueError('Impulse wraparound/discretization too large; refine time step or extend the model window')
    step=np.zeros(n); step[guard:n//2]=high-low
    response=low*float(h[0].real)+np.fft.irfft(np.fft.rfft(step)*total,n)
    plateau=high*float(h[0].real); baseline=low*float(h[0].real)
    segment=response[guard:guard+max(guard,math.ceil(10*flight/dt))]
    rng=np.random.default_rng(int(cfg.get('seed',1))); bits=rng.integers(0,2,bits_count)
    excitation=np.full(n,low); excitation[guard:guard+bits_count*samples]=low+(high-low)*np.repeat(bits,samples)
    received=np.fft.irfft(np.fft.rfft(excitation)*total,n)
    delay_index=int(round(flight/dt)); start_bit=64
    candidates=[]
    for phase in range(samples):
        indices=guard+np.arange(start_bit,bits_count-2)*samples+delay_index+phase
        if indices[-1]>=guard+bits_count*samples: continue
        levels=received[indices]; labels=bits[start_bit:bits_count-2]
        ones=levels[labels==1]; zeros=levels[labels==0]
        candidates.append((float(ones.min()-zeros.max()),phase,float(np.percentile(ones,5)-np.percentile(zeros,95))))
    opening,phase,percentile_opening=max(candidates)
    zref=positive(cfg.get('reflection_reference_ohm',cfg['source_ohm']),'reflection reference')
    reflection=(vin-zref*iin)/(vin+zref*iin)
    frequencies=[bitrate/2,.35/rise]
    report=dict(model='linear scalar RLGC/ABCD frequency-domain channel',config=cfg,dt_ps=dt*1e12,
                fft_points=n,impulse_late_energy_fraction=tail,dc_gain=float(h[0].real),
                nominal_flight_ps=flight*1e12,step_high_v=plateau,step_low_v=baseline,
                rising_step_max_v=float(segment.max()),rising_step_min_v=float(segment.min()),
                rising_overshoot_v=float(max(0,segment.max()-plateau)),
                falling_undershoot_v=float(max(0,segment.max()-plateau)),
                eye_worst_sampled_opening_v=opening,eye_p05_p95_opening_v=percentile_opening,
                best_sample_phase_ui=phase/samples,eye_alignment='nominal summed line flight time plus reported phase',
                reflection=[dict(frequency_hz=ff,magnitude=float(abs(reflection[np.argmin(abs(f-ff))]))) for ff in frequencies],
                limitations=['Linear, one scalar mode; differential mode assumes balance. No common-mode conversion, crosstalk, package extraction, nonlinear driver/clamps or supply bounce.',
                             'Source levels are Thevenin open-circuit voltages. Line impedances/delays and parasitics are explicit scenario inputs, not extracted from PCB geometry.',
                             'Loss is explicit frequency-independent total R/G per line; no skin-effect or dielectric-dispersion fit.',
                             'Seeded random NRZ pattern, two-pole source edge, no protocol encoding/equalizer/jitter/noise/CDR or compliance mask. Sampled opening is not BER or eye-mask compliance.',
                             'Falling undershoot follows linear step symmetry; clamps and asymmetric drive can change it.'])
    if 'geometry_provenance' in cfg:
        report['geometry_provenance']=cfg['geometry_provenance']
        report['limitations'][1]='Source levels are Thevenin open-circuit voltages. Supported PCB sections were extracted; flagged sections and via parameters remain explicit scenario inputs. Consult the geometry coverage report.'
    if any('loss_model' in e for e in cfg['elements']):
        report['limitations'][2]='Extracted loss lines use causal Debye dielectric participation and frozen vacuum-current surface factors. Signal finite-thickness crossover is an effective-slab approximation; returns use a HF half-space model. No roughness or all-frequency MQS extraction. Fallback losses remain explicit inputs.'
    return report,dict(time_s=np.arange(n)*dt,step_v=response,received_v=received,impulse=impulse,bits=bits),guard,delay_index


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--config',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();cfg=json.loads(a.config.read_text());report,data,guard,delay=simulate(cfg)
    report['config_sha256']=hashlib.sha256(a.config.read_bytes()).hexdigest()
    report['config_path']=str(a.config.resolve())
    a.output.mkdir(parents=True,exist_ok=True);(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    np.savez_compressed(a.output/'waveforms.npz',**data)
    samples=int(cfg.get('samples_per_ui',128));dt=report['dt_ps']*1e-12
    stop=guard+max(8*samples,4*delay);ix=np.arange(max(0,guard-samples),stop)
    y=data['step_v'][ix];pad=max(.01,(float(y.max()-y.min()))*.1)
    svg_plot(a.output/'step.svg',[((ix-guard)*dt*1e9,y)],(-samples*dt*1e9,(stop-guard)*dt*1e9),(float(y.min()-pad),float(y.max()+pad)),'Conditional receiver step response','ns')
    curves=[]
    for bit in range(64,min(len(data['bits'])-3,320)):
        begin=guard+bit*samples+delay
        curves.append((np.arange(2*samples)/samples,data['received_v'][begin:begin+2*samples]))
    vals=np.concatenate([y for _,y in curves]);pad=max(.01,float(vals.max()-vals.min())*.1)
    svg_plot(a.output/'eye.svg',curves,(0,2),(float(vals.min()-pad),float(vals.max()+pad)),'Conditional random-NRZ eye; no jitter/noise/protocol mask','UI')
    print(json.dumps({k:v for k,v in report.items() if k not in ['config','limitations']},indent=2))


if __name__=='__main__':main()
