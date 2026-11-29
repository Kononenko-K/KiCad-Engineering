"""Four-port wave-matrix extraction and uniform-line reference diagnostics.

Probe reprocessing needs openEMS Python. Algebra and fixture comparisons use
NumPy only. Corrections solve B=S*A; no passivity clipping is performed.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from si_via import mixed_mode,touchstone

VERSION=1


def scattering_from_waves(incident,outgoing):
    a=np.asarray(incident,complex);b=np.asarray(outgoing,complex)
    if a.shape!=b.shape or a.ndim!=3 or a.shape[1:]!=(4,4):raise ValueError('Expected frequency x 4 x 4 wave matrices')
    if not np.all(np.isfinite(a)) or not np.all(np.isfinite(b)):raise ValueError('Nonfinite waves')
    diagonal=np.diagonal(a,axis1=1,axis2=2)
    if np.any(abs(diagonal)<=np.max(abs(a))*1e-10):raise ValueError('Insufficient excitation spectrum')
    normalized_a=a/diagonal[:,None,:];normalized_b=b/diagonal[:,None,:]
    condition=np.linalg.cond(normalized_a)
    if condition.max()>100:raise ValueError('Ill-conditioned excitation matrix')
    s=np.linalg.solve(normalized_a.transpose(0,2,1),normalized_b.transpose(0,2,1)).transpose(0,2,1)
    return s,dict(maximum_incident_condition=float(condition.max()),
                  maximum_inactive_incident_relative=float(np.max(abs(normalized_a-np.eye(4)))),
                  maximum_change_from_single_excitation_ratio=float(np.max(abs(s-normalized_b))))


def line_s(frequency,z0,delay_s,reference):
    """Lossless reciprocal line at equal real reference impedances."""
    theta=2*np.pi*np.asarray(frequency)*delay_s
    a=np.cos(theta);b=1j*z0*np.sin(theta);c=1j*np.sin(theta)/z0
    denominator=2*a+b/reference+c*reference
    reflection=(b/reference-c*reference)/denominator;transmission=2/denominator
    result=np.empty((len(theta),2,2),complex)
    result[:,0,0]=result[:,1,1]=reflection
    result[:,0,1]=result[:,1,0]=transmission
    return result


def s_to_chain(s):
    """Equal real references; state [V, Zref*I], current toward the load."""
    s=np.asarray(s,complex);s11=s[:,0,0];s12=s[:,0,1];s21=s[:,1,0];s22=s[:,1,1]
    if np.any(abs(s21)<1e-8):raise ValueError('Transmission too small for chain conversion')
    t=np.empty_like(s);den=2*s21
    t[:,0,0]=((1+s11)*(1-s22)+s12*s21)/den
    t[:,0,1]=((1+s11)*(1+s22)-s12*s21)/den
    t[:,1,0]=((1-s11)*(1-s22)-s12*s21)/den
    t[:,1,1]=((1-s11)*(1+s22)+s12*s21)/den
    return t


def chain_to_s(t):
    a,b,c,d=t[:,0,0],t[:,0,1],t[:,1,0],t[:,1,1];den=a+b+c+d
    if np.any(abs(den)<1e-12):raise ValueError('Singular chain conversion')
    s=np.empty_like(t);s[:,0,0]=(a+b-c-d)/den;s[:,1,1]=(-a+b-c+d)/den
    s[:,1,0]=2/den;s[:,0,1]=2*(a*d-b*c)/den
    return s


def lc_chain(frequency,parameters,reference,symmetric=False):
    """Series L1 / shunt C / series L2; parameters in nH,pF,nH.

    Symmetric fixture parameters are total L and C, with L/2 on either side.
    This analytic passive network can be evaluated beyond a fit band, but its
    accuracy outside that band is not established by the fit.
    """
    if symmetric:l1,c,l2=parameters[0]/2,parameters[1],parameters[0]/2
    else:l1,c,l2=parameters
    omega=2j*np.pi*np.asarray(frequency)
    z1=omega*l1*1e-9/reference;z2=omega*l2*1e-9/reference;y=omega*c*1e-12*reference
    t=np.empty((len(omega),2,2),complex)
    t[:,0,0]=1+z1*y;t[:,0,1]=z1+z2+z1*y*z2
    t[:,1,0]=y;t[:,1,1]=1+y*z2
    return t


def ladder_chain(frequency,parameters,reference):
    """Alternating series nH / shunt pF, starting and ending with series L."""
    frequency=np.asarray(frequency);t=np.broadcast_to(np.eye(2,dtype=complex),(len(frequency),2,2)).copy()
    for index,value in enumerate(parameters):
        part=np.broadcast_to(np.eye(2,dtype=complex),t.shape).copy()
        if index%2:part[:,1,0]=2j*np.pi*frequency*value*1e-12*reference
        else:part[:,0,1]=2j*np.pi*frequency*value*1e-9/reference
        t=t@part
    return t


def fit_lc(frequency,target_s,reference,ideal_line_s=None,tolerance=.005,ladder=False,series_fixture=False):
    """Gauss-Newton fit, retaining negative parameters as a rejected diagnostic.

    With an ideal line: F*line*F, F is the same symmetric L/C fixture at both
    ends. Without a line: an asymmetric passive T approximation. A small
    residual does not independently validate the reference geometry.
    series_fixture=True fits only L with C fixed to zero from the start; it
    is a separate lower-order model, not clipping a rejected negative C.
    """
    frequency=np.asarray(frequency);target_s=np.asarray(target_s)
    fixture=ideal_line_s is not None
    if fixture and ladder:raise ValueError('Fixture fit uses its symmetric two-parameter model')
    if series_fixture and not fixture:raise ValueError('Series-only fixture needs an ideal reference line')
    line=None if not fixture else s_to_chain(ideal_line_s)
    def predict(parameters):
        if series_fixture:parameters=[parameters[0],0.]
        t=ladder_chain(frequency,parameters,reference) if ladder else lc_chain(frequency,parameters,reference,fixture)
        return chain_to_s(t@line@t if fixture else t)
    def residual(parameters):
        d=(predict(parameters)-target_s).ravel()
        return np.r_[d.real,d.imag]
    parameters=np.zeros(2 if fixture else 3)
    if series_fixture:parameters=np.zeros(1)
    if ladder:
        t0=s_to_chain(target_s)[0];w=2*np.pi*frequency[0]
        if w<=0:raise ValueError('Ladder identification needs a nonzero first frequency')
        l=t0[0,1].imag*reference/w*1e9;c=t0[1,0].imag/reference/w*1e12
        parameters=np.array([l/4,c/2,l/2,c/2,l/4])
    for iteration in range(30):
        r=residual(parameters);columns=[]
        for j in range(len(parameters)):
            trial=parameters.copy();trial[j]+=1e-5
            columns.append((residual(trial)-r)/1e-5)
        delta=np.linalg.lstsq(np.array(columns).T,-r,rcond=None)[0]
        if np.linalg.norm(delta)<1e-10:break
        for damping in [1.,.5,.25,.125,.0625,.03125]:
            trial=parameters+damping*delta
            if np.linalg.norm(residual(trial))<np.linalg.norm(r):parameters=trial;break
        else:break
    error=abs(predict(parameters)-target_s)
    if series_fixture:parameters=np.array([parameters[0],0.])
    physical=bool(np.all(parameters>=0));maximum=float(error.max())
    return dict(model=('series_only_fixture_L' if series_fixture else 'symmetric_fixture_L_C') if fixture else ('passive_L_C_L_C_L_ladder' if ladder else 'series_L1_shunt_C_series_L2'),
                parameters=parameters.tolist(),units=['nH' if i%2==0 else 'pF' for i in range(len(parameters))],
                reference_ohm=reference,minimum_frequency_hz=float(frequency.min()),maximum_frequency_hz=float(frequency.max()),
                maximum_complex_s_error=maximum,rms_complex_s_error=float(np.sqrt(np.mean(error**2))),
                nonnegative_elements=physical,fit_accepted=physical and maximum<=tolerance,
                tolerance=tolerance,iterations=iteration+1,optimized_parameter_count=1 if series_fixture else len(parameters),
                interpretation='Fit acceptance is conditional on the supplied reference planes/fixture geometry; extrapolated accuracy is unverified.')


def band_metrics(frequency,s,limits=(1e9,3e9,5e9,10e9)):
    result={}
    for upper in limits:
        select=frequency<=upper
        if not select.any():continue
        a=s[select]
        result[str(upper)]=dict(maximum_evaluated_frequency_hz=float(np.max(frequency[select])),
                               maximum_singular_value=float(np.linalg.svd(a,compute_uv=False).max()),
                               maximum_reciprocity_error=float(np.max(abs(a-a.transpose(0,2,1)))))
    return result


def reprocess(directory):
    from openEMS.ports import UI_data
    directory=directory.resolve();identity=json.loads((directory/'identity.json').read_text())
    cfg=identity['coupon']['settings'];reference=cfg['port_ohm']
    original=np.load(directory/'network.npz');f=original['frequency_hz']
    a=np.zeros((len(f),4,4),complex);b=a.copy()
    for excitation in range(4):
        run=directory/('port%d'%(excitation+1))
        for port in range(4):
            u=UI_data(['port_ut_%d'%(port+1)],str(run),f).ui_f_val[0]
            i=UI_data(['port_it_%d'%(port+1)],str(run),f).ui_f_val[0]
            a[:,port,excitation]=(u+reference*i)/2
            b[:,port,excitation]=(u-reference*i)/2
    s,check=scattering_from_waves(a,b)
    report=dict(version=VERSION,simulation_key=directory.name,method='B=S*A, full incident/outgoing probe-wave matrices',
                diagnostics=check,bands=band_metrics(f,s),validated_for_channel_use=False,
                limitations=['Algebra corrects nonzero incident waves at inactive ports, not probe spatial errors or invalid geometry.',
                             'No passivity projection, de-embedding, fitting or channel approval.'])
    np.savez_compressed(directory/'network_wave_matrix.npz',frequency_hz=f,s=s,mixed_mode_s=mixed_mode(s),incident=a,outgoing=b)
    (directory/'network_wave_matrix.s4p').write_text(touchstone(f,s,reference))
    (directory/'wave_matrix_report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--directory',type=Path,required=True)
    args=ap.parse_args();print(json.dumps(reprocess(args.directory),indent=2))
