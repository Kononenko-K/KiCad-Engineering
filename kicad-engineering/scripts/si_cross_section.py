"""Quasi-static rectangular pair between ideal planes; NumPy, no PCB writes.

Conformal nonuniform Cartesian nodes, finite-volume Laplace solve, energy C.
Both dielectric and vacuum solves use differential excitation (+/-0.5 V).
This is a scalar balanced-mode reduction, not a multiconductor modal solver.
"""
import hashlib
import json
import math
import re
import time
import numpy as np

EPS0 = 8.8541878128e-12
C0 = 299792458.
VERSION = 3


def parse_stack(text):
    """Read ordered native sublayers, including repeated addsublayer fields."""
    start = text.index('(stackup')
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+', text[start:])
    stack = []; root = None
    for token in tokens:
        if token == '(':
            node = []
            if stack: stack[-1].append(node)
            stack.append(node)
        elif token == ')':
            root = stack.pop()
            if not stack: break
        else: stack[-1].append(json.loads(token) if token.startswith('"') else token)
    layers = []; z = 0.
    for entry in root[1:]:
        if not isinstance(entry, list) or entry[0] != 'layer': continue
        name = entry[1]; sections = []; current = None
        for field in entry[2:]:
            if not isinstance(field, list): continue
            if field[0] == 'thickness':
                current = dict(thickness_mm=float(field[1])); sections.append(current)
            elif current is not None and field[0] in ['epsilon_r', 'loss_tangent', 'material']:
                current[field[0]] = field[1] if field[0] == 'material' else float(field[1])
        if not sections: continue
        copper = name.endswith('.Cu')
        for section in sections:
            if section['thickness_mm'] <= 0: raise ValueError('Nonpositive stack thickness')
            if not copper and section.get('epsilon_r', 0) < 1: raise ValueError('Missing/invalid dielectric Dk')
            section['z0_mm'] = z; z += section['thickness_mm']; section['z1_mm'] = z
        layers.append(dict(name=name, copper=copper, sections=sections,
                           z0_mm=sections[0]['z0_mm'], z1_mm=z))
    if sum(x['copper'] for x in layers) < 2: raise ValueError('Incomplete copper stack')
    return layers


def stripline_spec(stack, layer, width, gap):
    i = next(i for i, s in enumerate(stack) if s['name'] == layer)
    upper = next((j for j in range(i-1, -1, -1) if stack[j]['copper']), None)
    lower = next((j for j in range(i+1, len(stack)) if stack[j]['copper']), None)
    if upper is None or lower is None: raise ValueError('Outer-layer section is not supported')
    origin = stack[upper]['z1_mm']; end = stack[lower]['z0_mm']
    dielectrics = [dict(z0_mm=s['z0_mm']-origin, z1_mm=s['z1_mm']-origin,
                        epsilon_r=s['epsilon_r'],loss_tangent=s.get('loss_tangent')) for item in stack[upper+1:lower]
                   if not item['copper'] for s in item['sections']]
    signal = stack[i]
    return dict(width_mm=width, gap_mm=gap, thickness_mm=signal['z1_mm']-signal['z0_mm'],
                signal_z_mm=signal['z0_mm']-origin, height_mm=end-origin,
                dielectrics=dielectrics, references=[stack[upper]['name'], stack[lower]['name']])


def axis(points, pitch):
    points = sorted(set(round(float(v), 12) for v in points))
    return np.concatenate([np.linspace(a, b, max(1, math.ceil((b-a)/pitch))+1)[:-1]
                           for a, b in zip(points, points[1:])] + [np.array(points[-1:])])


def graded_x(features,extent,pitch,far_pitch):
    """Resolve conductor/coating edges, grow cells smoothly in the far field."""
    middle=axis(features,pitch)
    def tail(start,end,sign):
        out=[];value=start;step=pitch
        while abs(end-value)>1e-10:
            value+=sign*min(step,abs(end-value));out.append(value);step=min(step*1.12,far_pitch)
        return out
    return np.r_[tail(middle[0],-extent,-1)[::-1],middle,tail(middle[-1],extent,1)]


def coated_spec(stack,layer,width,gap,mask):
    if layer!='F.Cu':raise ValueError('Only top coated microstrip is supported')
    i=next(i for i,s in enumerate(stack) if s['name']==layer)
    j=next(j for j in range(i+1,len(stack)) if stack[j]['copper'])
    plane=stack[j]['z0_mm'];h=plane-stack[i]['z1_mm'];t=stack[i]['z1_mm']-stack[i]['z0_mm']
    diel=[dict(z0_mm=plane-s['z1_mm'],z1_mm=plane-s['z0_mm'],epsilon_r=s['epsilon_r'],loss_tangent=s.get('loss_tangent'))
          for item in stack[i+1:j] for s in item['sections']]
    return dict(kind='coated_microstrip',width_mm=width,gap_mm=gap,thickness_mm=t,signal_z_mm=h,
                substrate_height_mm=h,screen_height_mm=h+t,height_mm=h+t+6*max(h+t,width,gap),
                references=[stack[j]['name']],dielectrics=sorted(diel,key=lambda d:d['z0_mm']),mask=mask)


def capacitance(x, z, conductor, dielectric, timeout_s=20, rectangles=None, return_fields=False):
    """Energy-defined C (F/m) for 1 V differential excitation."""
    started = time.monotonic(); nz, nx = conductor.shape
    dx = np.diff(x); dz = np.diff(z)
    wx = np.r_[dx[0]/2, (dx[:-1]+dx[1:])/2, dx[-1]/2]
    wz = np.r_[dz[0]/2, (dz[:-1]+dz[1:])/2, dz[-1]/2]
    # Interfaces must coincide with grid lines. Each rectangular cell has
    # constant epsilon; parallel half-cell fluxes meet on nodal dual faces.
    xc=(x[:-1]+x[1:])/2; zc=(z[:-1]+z[1:])/2
    ercell=np.full((nz-1,nx-1),np.nan); labels=np.full(ercell.shape,-1,int)
    for i,(a,b,er) in enumerate(dielectric):
        rows=(zc>=a)&(zc<b);ercell[rows,:]=er;labels[rows,:]=i
    for i,(x0,x1,z0,z1,er) in enumerate(rectangles or []):
        selected=np.ix_((zc>=z0)&(zc<z1),(xc>=x0)&(xc<x1))
        ercell[selected]=er;labels[selected]=len(dielectric)+i
    if not np.all(np.isfinite(ercell)) or np.min(ercell)<1: raise ValueError('Incomplete dielectric grid')
    gh=np.zeros((nz,nx-1));gv=np.zeros((nz-1,nx))
    horizontal=ercell*dz[:,None]/(2*dx[None,:]);vertical=ercell*dx[None,:]/(2*dz[:,None])
    gh[:-1,:]+=horizontal;gh[1:,:]+=horizontal
    gv[:,:-1]+=vertical;gv[:,1:]+=vertical
    fixed = np.isfinite(conductor); fixed[[0, -1], :] = True; fixed[:, [0, -1]] = True
    potential = np.nan_to_num(conductor); unknown = ~fixed
    def apply(v):
        out = np.zeros_like(v)
        flux = gh*(v[:, :-1]-v[:, 1:]); out[:, :-1] += flux; out[:, 1:] -= flux
        flux = gv*(v[:-1, :]-v[1:, :]); out[:-1, :] += flux; out[1:, :] -= flux
        out[fixed] = 0
        return out
    diag = np.zeros_like(potential)
    diag[:, :-1] += gh; diag[:, 1:] += gh; diag[:-1, :] += gv; diag[1:, :] += gv
    r = -apply(potential); d = r/diag; rz = float(np.sum(r*d)); v = np.zeros_like(r)
    initial = max(float(np.max(np.abs(r))), 1e-30); iterations = 0
    while float(np.max(np.abs(r))) > initial*1e-9:
        if iterations > 10000 or time.monotonic()-started > timeout_s:
            raise RuntimeError('Cross-section solve exceeded work budget')
        ad = apply(d); denom = float(np.sum(d*ad))
        if denom <= 0: raise RuntimeError('Nonpositive electrostatic matrix')
        step = rz/denom; v += step*d; r -= step*ad
        pre = r/diag; new = float(np.sum(r*pre)); d = pre+(new/rz)*d; rz = new; iterations += 1
    potential[unknown] = v[unknown]
    residual = float(np.max(np.abs(apply(potential))))/initial
    if residual > 2e-9: raise RuntimeError('Electrostatic residual verification failed')
    energy2 = float(np.sum(gh*np.diff(potential, axis=1)**2)+np.sum(gv*np.diff(potential, axis=0)**2))
    check=dict(iterations=iterations, relative_residual=residual)
    if return_fields:
        eh=np.diff(potential,axis=1);ev=np.diff(potential,axis=0)
        cellenergy=horizontal*(eh[:-1,:]**2+eh[1:,:]**2)+vertical*(ev[:,:-1]**2+ev[:,1:]**2)
        fractions=np.bincount(labels.ravel(),weights=cellenergy.ravel(),
                              minlength=len(dielectric)+len(rectangles or []))/energy2
        check['energy_fractions']=fractions.tolist()
        check['_potential']=potential
    return energy2*EPS0, check


def surface_factors(x,z,conductor,potential,cv,top_is_reference=True):
    """HF vacuum-TEM current factors integral |K/I|² ds, including returns.

    Units 1/m. These fields are fixed with frequency; edge/current-factor
    convergence must be checked independently of total capacitance.
    """
    dx=np.diff(x)*1e-3;dz=np.diff(z)*1e-3
    wx=np.r_[dx[0]/2,(dx[:-1]+dx[1:])/2,dx[-1]/2]
    wz=np.r_[dz[0]/2,(dz[:-1]+dz[1:])/2,dz[-1]/2]
    labels=np.full(conductor.shape,-1,int)
    labels[np.isfinite(conductor)&(conductor>0)]=0
    labels[np.isfinite(conductor)&(conductor<0)]=1
    labels[0,:]=2;labels[-1,:]=2 if top_is_reference else 3
    labels[:,[0,-1]]=3
    factors=np.zeros(4);charges=np.zeros(4)
    for axis,dist,face in [(1,dx[None,:],wz[:,None]),(0,dz[:,None],wx[None,:])]:
        left=labels[:,:-1] if axis==1 else labels[:-1,:]
        right=labels[:,1:] if axis==1 else labels[1:,:]
        dv=np.diff(potential,axis=axis)
        flux=EPS0*dv*face/dist/cv
        for ll,rr,sign in [(left,right,-1),(right,left,1)]:
            for k in range(4):
                select=(ll==k)&(rr==-1)
                factors[k]+=float(np.sum(np.where(select,flux*flux/face,0)))
                charges[k]+=float(np.sum(np.where(select,sign*flux,0)))
    return dict(signal_1_per_m=float(factors[0]),signal_2_per_m=float(factors[1]),
                reference_per_m=float(factors[2]),artificial_boundary_per_m=float(factors[3]),
                normalized_signal_charge=charges[:2].tolist())


def solve(spec, pitch_mm=.008, margin_heights=4, cache=None):
    if spec.get('kind')=='coated_microstrip':return solve_coated(spec,pitch_mm,margin_heights,cache)
    started = time.monotonic()
    keydata = dict(version=VERSION, spec=spec, pitch_mm=pitch_mm, margin_heights=margin_heights)
    key = hashlib.sha256(json.dumps(keydata, sort_keys=True).encode()).hexdigest()
    target = None if cache is None else cache/(key+'.json')
    if target is not None and target.exists():
        result = json.loads(target.read_text()); result['cache_hit'] = True; return result
    w, g, t, zs, h = [float(spec[k]) for k in ['width_mm', 'gap_mm', 'thickness_mm', 'signal_z_mm', 'height_mm']]
    if not all(math.isfinite(v) for v in [w,g,t,zs,h,pitch_mm,margin_heights]) or min(w, g, t, zs, h-zs-t, pitch_mm) <= 0 or margin_heights < 2:
        raise ValueError('Invalid stripline section or domain')
    extent = g/2+w+margin_heights*h
    x = graded_x([-g/2-w,-g/2,0,g/2,g/2+w],extent,pitch_mm,h/5)
    slabs = [(d['z0_mm'], d['z1_mm'], d['epsilon_r']) for d in spec['dielectrics']]
    above = next(er for a, b, er in slabs if abs(b-zs) < 1e-8)
    below = next(er for a, b, er in slabs if abs(a-zs-t) < 1e-8)
    # Resin beside etched trace is not specified by native copper stackup.
    # Use the arithmetic mean of the two adjacent Dk values, recorded below.
    slabs.append((zs, zs+t, (above+below)/2)); slabs.sort()
    cursor = 0.
    for a, b, er in slabs:
        if not all(math.isfinite(v) for v in [a,b,er]) or abs(a-cursor) > 1e-8 or b <= a or er < 1: raise ValueError('Invalid dielectric gaps/overlaps/Dk')
        cursor = b
    if abs(cursor-h) > 1e-8: raise ValueError('Incomplete dielectric section')
    z = axis([0, h, zs, zs+t]+[v for a, b, er in slabs for v in [a, b]], pitch_mm)
    if len(x)*len(z) > 180000: raise ValueError('Section exceeds 180000 nodes')
    copper = np.full((len(z), len(x)), np.nan)
    vertical = (z >= zs-1e-10) & (z <= zs+t+1e-10)
    for left, right, voltage in [(-g/2-w, -g/2, .5), (g/2, g/2+w, -.5)]:
        copper[np.ix_(vertical, (x >= left-1e-10) & (x <= right+1e-10))] = voltage
    c, check = capacitance(x, z, copper, slabs,return_fields=True)
    cv, vacuum = capacitance(x, z, copper, [(0, h, 1.)],return_fields=True)
    factors=surface_factors(x,z,copper,vacuum.pop('_potential'),cv)
    check.pop('_potential');vacuum.pop('energy_fractions')
    material_weights=[]
    for slab,weight in zip(slabs,check['energy_fractions']):
        original=next((d for d in spec['dielectrics'] if abs(d['z0_mm']-slab[0])<1e-9),None)
        if original is not None: tand=original.get('loss_tangent')
        else:
            adjacent=[d.get('loss_tangent') for d in spec['dielectrics'] if abs(d['z1_mm']-zs)<1e-9 or abs(d['z0_mm']-zs-t)<1e-9]
            tand=sum(adjacent)/len(adjacent) if adjacent and all(v is not None for v in adjacent) else None
        material_weights.append(dict(epsilon_r=slab[2],loss_tangent=tand,energy_fraction=weight))
    result = dict(key=key, inputs=keydata, c_diff_pf_mm=c*1e9, c_vacuum_pf_mm=cv*1e9,
                  l_diff_nh_mm=1/(C0*C0*cv)*1e6, z_diff_ohm=1/(C0*math.sqrt(c*cv)),
                  delay_ps_mm=math.sqrt(c/cv)/C0*1e9, effective_dk=c/cv,
                  nodes=len(x)*len(z), dielectric_check=check, vacuum_check=vacuum,
                  solve_seconds=time.monotonic()-started, cache_hit=False,
                  copper_slab_background_dk=(above+below)/2,
                  dielectric_participation=material_weights,surface_factors=factors)
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True); target.write_text(json.dumps(result, indent=2)+'\n')
    return result


def solve_coated(spec,pitch_mm=.008,margin_heights=4,cache=None):
    """Explicit rectangular mask envelope; finite distant zero-potential walls.

    Uniform base coat plus side/over-trace rectangles is an input profile,
    not a prediction of the fabrication meniscus. Air-side walls are artificial.
    """
    started=time.monotonic();keydata=dict(version=VERSION,spec=spec,pitch_mm=pitch_mm,margin_heights=margin_heights)
    key=hashlib.sha256(json.dumps(keydata,sort_keys=True).encode()).hexdigest()
    target=None if cache is None else cache/(key+'.json')
    if target is not None and target.exists():
        result=json.loads(target.read_text());result['cache_hit']=True;return result
    w,g,t,h,H=[float(spec[k]) for k in ['width_mm','gap_mm','thickness_mm','substrate_height_mm','height_mm']]
    mask=spec['mask'];base,over,side=[float(mask[k]) for k in ['over_substrate_mm','over_trace_mm','side_mm']]
    if not all(math.isfinite(v) for v in [w,g,t,h,H,base,over,side,pitch_mm]) or min(w,g,t,h,pitch_mm)<=0 or min(base,over,side)<0 or H<=h+t+over:
        raise ValueError('Invalid coated section geometry')
    extent=g/2+w+margin_heights*max(h+t,w,g)
    slabs=[(d['z0_mm'],d['z1_mm'],d['epsilon_r']) for d in spec['dielectrics']]+[(h,H,1.)]
    rectangles=[]
    if base>0:rectangles.append((-extent,extent,h,h+base,float(mask['epsilon_r'])))
    for left,right in [(-g/2-w,-g/2),(g/2,g/2+w)]:
        if over>0 or side>0:rectangles.append((left-side,right+side,h,h+t+over,float(mask['epsilon_r'])))
    features=[-g/2-w,-g/2,g/2,g/2+w]+[v for a,b,c,d,er in rectangles for v in [a,b] if abs(v)<extent]
    x=graded_x(features,extent,pitch_mm,max(h+t,w)/5)
    z=axis([0,H,h,h+t]+[v for a,b,er in slabs for v in [a,b]]+[v for a,b,c,d,er in rectangles for v in [c,d]],pitch_mm)
    if len(x)*len(z)>180000:raise ValueError('Coated section exceeds 180000 nodes')
    copper=np.full((len(z),len(x)),np.nan)
    for left,right,value in [(-g/2-w,-g/2,.5),(g/2,g/2+w,-.5)]:
        copper[np.ix_((z>=h-1e-10)&(z<=h+t+1e-10),(x>=left-1e-10)&(x<=right+1e-10))]=value
    c,check=capacitance(x,z,copper,slabs,rectangles=rectangles,return_fields=True)
    cv,vacuum=capacitance(x,z,copper,[(0,H,1.)],return_fields=True)
    factors=surface_factors(x,z,copper,vacuum.pop('_potential'),cv,False)
    check.pop('_potential');vacuum.pop('energy_fractions');materials=[]
    values=[(d['epsilon_r'],d.get('loss_tangent')) for d in spec['dielectrics']]+[(1.,0.)]+[(mask['epsilon_r'],mask['loss_tangent'])]*len(rectangles)
    for (er,tand),fraction in zip(values,check['energy_fractions']):
        materials.append(dict(epsilon_r=er,loss_tangent=tand,energy_fraction=fraction))
    result=dict(key=key,inputs=keydata,c_diff_pf_mm=c*1e9,c_vacuum_pf_mm=cv*1e9,
                l_diff_nh_mm=1/(C0*C0*cv)*1e6,z_diff_ohm=1/(C0*math.sqrt(c*cv)),
                delay_ps_mm=math.sqrt(c/cv)/C0*1e9,effective_dk=c/cv,nodes=len(x)*len(z),
                dielectric_check=check,vacuum_check=vacuum,surface_factors=factors,
                dielectric_participation=materials,solve_seconds=time.monotonic()-started,cache_hit=False)
    if target is not None:
        target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(result,indent=2)+'\n')
    return result
