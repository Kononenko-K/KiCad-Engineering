"""Passive causal low-loss RLGC approximations for extracted scalar sections.

Dielectric: bounded log-uniform Debye spectrum calibrated at explicit f_ref.
Metal: vacuum-TEM surface-current factors, effective slab finite-thickness
bridge for signals, HF half-space reference-plane impedance. The bridge is
not an all-frequency MQS solution; static current factors remain frozen.
"""
import math
import numpy as np

MU0=4e-7*math.pi


def permittivity(frequency_hz,er,tand,reference_hz,low_hz,high_hz):
    f=np.asarray(frequency_hz,float)
    if not all(math.isfinite(v) for v in [er,tand,reference_hz,low_hz,high_hz]) or er<1 or tand<0 or not 0<low_hz<reference_hz<high_hz:
        raise ValueError('Invalid causal dielectric parameters')
    if np.any(~np.isfinite(f)) or np.any(f<0): raise ValueError('Invalid frequencies')
    if tand==0:return np.full(f.shape,complex(er))
    # s/(2pi)=jf; ratio is dimensionless and preserves the analytic log branch.
    ref=np.log((high_hz+1j*reference_hz)/(low_hz+1j*reference_hz))
    strength=er*tand/(-ref.imag);eps_inf=er-strength*ref.real
    if eps_inf<1: raise ValueError('Dielectric band/Df implies epsilon infinity below one')
    return eps_inf+strength*np.log((high_hz+1j*f)/(low_hz+1j*f))


def effective_slab_impedance(frequency_hz,factor_per_m,rdc_ohm_m,sigma):
    """Per-length positive-real impedance; exact for a wide symmetric slab.

    Effective half-thickness K/(sigma*Rdc) matches the extracted HF factor
    and exact signal DC resistance. For other shapes the crossover is an
    approximation, including its low-frequency internal inductance.
    """
    f=np.asarray(frequency_hz,float)
    if not all(math.isfinite(v) for v in [factor_per_m,rdc_ohm_m,sigma]) or min(factor_per_m,rdc_ohm_m,sigma)<=0 or np.any(~np.isfinite(f)) or np.any(f<0): raise ValueError('Invalid conductor data/frequencies')
    thickness=factor_per_m/(sigma*rdc_ohm_m)
    x=np.sqrt(2j*np.pi*f*MU0*sigma)*thickness
    ratio=np.empty(x.shape,complex);small=np.abs(x)<1e-3
    ratio[small]=1+x[small]**2/3-x[small]**4/45
    ratio[~small]=x[~small]/np.tanh(x[~small])
    return rdc_ohm_m*ratio


def line_zy(frequency_hz,element):
    """Return total series Z and shunt Y for a geometry-loss line."""
    model=element['loss_model'];f=np.asarray(frequency_hz,float);s=2j*np.pi*f
    length=float(element['length_mm'])*1e-3
    if not math.isfinite(length) or length<=0: raise ValueError('Invalid loss-line length')
    sigma=float(model['sigma_s_m']);area=float(model['signal_area_mm2'])*1e-6
    if not math.isfinite(sigma) or not math.isfinite(area) or min(sigma,area)<=0: raise ValueError('Invalid metal conductivity/area')
    factors=model['surface_factors'];rdc=1/(sigma*area)
    if model.get('conductor_model','surface')=='surface':
        if not math.isfinite(factors['reference_per_m']) or factors['reference_per_m']<0: raise ValueError('Invalid reference-current factor')
        metal=effective_slab_impedance(f,factors['signal_1_per_m'],rdc,sigma)
        metal+=effective_slab_impedance(f,factors['signal_2_per_m'],rdc,sigma)
        metal+=factors['reference_per_m']*np.sqrt(s*MU0/sigma)
    elif model['conductor_model']=='dc':metal=np.full(f.shape,2*rdc,complex)
    else:raise ValueError('Unknown conductor model')
    c=element['delay_ps']*1e-12/element['z0_ohm'];l=element['delay_ps']*1e-12*element['z0_ohm']
    ratio=np.zeros(f.shape,complex);weights=model['dielectrics']
    if abs(sum(d['energy_fraction'] for d in weights)-1)>1e-6: raise ValueError('Dielectric participation must sum to one')
    for d in weights:
        if not math.isfinite(d['energy_fraction']) or d['energy_fraction']<0:raise ValueError('Invalid dielectric participation')
        if d['loss_tangent'] is None: raise ValueError('Missing material loss tangent')
        if model.get('dielectric_model','debye')=='debye':
            ratio+=d['energy_fraction']*permittivity(f,d['epsilon_r'],d['loss_tangent'],
                        model['reference_hz'],model['relaxation_low_hz'],model['relaxation_high_hz'])/d['epsilon_r']
        elif model['dielectric_model']=='constant_lossless':ratio+=d['energy_fraction']
        else:raise ValueError('Unknown dielectric model')
    return s*l+length*metal,s*c*ratio


def attach(section,settings):
    """Build JSON-ready per-length loss data; material reference band is explicit."""
    spec=section['inputs']['spec']
    model=dict(settings,surface_factors=section['surface_factors'],
               signal_area_mm2=spec['width_mm']*spec['thickness_mm'],
               dielectrics=section['dielectric_participation'],
               method='frozen-field Debye participation + effective-slab signal/HF half-space return')
    # Validate physical reference values before creating a channel artifact.
    for d in model['dielectrics']:
        if d['loss_tangent'] is None: raise ValueError('Missing Df; supply measured/declared material data')
        permittivity([0,model['reference_hz']],d['epsilon_r'],d['loss_tangent'],model['reference_hz'],model['relaxation_low_hz'],model['relaxation_high_hz'])
    return model
