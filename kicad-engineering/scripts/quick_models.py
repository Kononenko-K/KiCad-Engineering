"""Small, explicit engineering models; no board mutation or routing search.

SI quantities describe one scalar mode: single-ended or differential, never a
mixture. The DC model is a single uniform-thickness copper sheet, not a thermal
or multilayer power-distribution model. NumPy is the only dependency.
"""
import math
import time
import numpy as np


def positive(value, name, zero=False):
    value = float(value)
    if not math.isfinite(value) or (value < 0 if zero else value <= 0):
        raise ValueError('Invalid ' + name)
    return value


def solve_sheet(mask, fixed, loads, pitch_mm, thickness_mm,
                rho_ohm_m=1.724e-8, horizontal=None, vertical=None,
                timeout_s=30, max_iterations=10000):
    """Square-cell finite-volume DC sheet. fixed={flat_cell: V}, loads={cell: A}.

    Positive load current leaves the sheet. Edges use R=rho/thickness (one
    square); optional face masks prevent crossing sampled gaps. Floating copper
    is reported and excluded; a load on it is an error. No hidden regularizer.
    """
    pitch = positive(pitch_mm, 'pitch')
    thickness = positive(thickness_mm, 'thickness')
    rho = positive(rho_ohm_m, 'resistivity')
    positive(timeout_s, 'timeout')
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2 or not mask.any() or not fixed:
        raise ValueError('A nonempty 2-D mesh and voltage terminals are required')
    h, w = mask.shape
    grid = np.arange(mask.size).reshape(mask.shape)
    eh = mask[:, :-1] & mask[:, 1:]
    ev = mask[:-1, :] & mask[1:, :]
    if horizontal is not None: eh &= horizontal
    if vertical is not None: ev &= vertical
    aa = np.concatenate((grid[:, :-1][eh], grid[:-1, :][ev]))
    bb = np.concatenate((grid[:, 1:][eh], grid[1:, :][ev]))
    active = mask.ravel()
    for k, v in dict(fixed, **{}).items():
        if not 0 <= k < mask.size or not active[k] or not math.isfinite(v):
            raise ValueError('Voltage terminal is outside sampled copper')
    for k, v in loads.items():
        if not 0 <= k < mask.size or not active[k] or not math.isfinite(v) or v < 0:
            raise ValueError('Invalid load terminal/current')
        if k in fixed: raise ValueError('Source and load contacts overlap')
    adjacency = [[] for _ in range(mask.size)]
    for a, b in zip(aa, bb): adjacency[a].append(b); adjacency[b].append(a)
    seen = set(fixed); todo = list(seen)
    while todo:
        for q in adjacency[todo.pop()]:
            if q not in seen: seen.add(q); todo.append(q)
    if any(k not in seen and v > 0 for k, v in loads.items()):
        raise ValueError('A loaded copper island has no voltage source')
    supplied = np.zeros(mask.size, dtype=bool); supplied[list(seen)] = True
    floating = int(np.count_nonzero(active & ~supplied))
    keep = supplied[aa] & supplied[bb]; aa, bb = aa[keep], bb[keep]
    fixed_mask = np.zeros(mask.size, dtype=bool); fixed_mask[list(fixed)] = True
    unknown = np.flatnonzero(supplied & ~fixed_mask)
    index = np.full(mask.size, -1, dtype=int); index[unknown] = np.arange(len(unknown))
    ia, ib = index[aa], index[bb]; ua, ub = ia >= 0, ib >= 0
    g = thickness * 1e-3 / rho
    v = np.full(mask.size, np.nan); v[list(fixed)] = list(fixed.values())
    rhs = np.array([-loads.get(int(k), 0.) for k in unknown])
    diag = g * (np.bincount(ia[ua], minlength=len(unknown)) + np.bincount(ib[ub], minlength=len(unknown)))
    if len(unknown) and np.any(diag == 0): raise ValueError('Isolated unknown node')
    np.add.at(rhs, ia[ua & ~ub], g * v[bb[ua & ~ub]])
    np.add.at(rhs, ib[ub & ~ua], g * v[aa[ub & ~ua]])
    both = ua & ub; u, z = ia[both], ib[both]
    def multiply(x):
        return diag*x - g*(np.bincount(u, weights=x[z], minlength=len(x)) + np.bincount(z, weights=x[u], minlength=len(x)))
    # Solve for deviation from a source voltage, avoiding a large DC residual.
    base = float(next(iter(fixed.values())))
    residual = rhs - multiply(np.full(len(unknown), base))
    x = np.zeros(len(unknown)); tolerance = max(1e-12, sum(loads.values())*1e-10)
    direction = residual/diag if len(unknown) else residual.copy()
    rz = float(np.dot(residual, direction)); start = time.monotonic(); iterations = 0
    while len(residual) and np.max(np.abs(residual)) > tolerance:
        if iterations >= max_iterations or time.monotonic()-start > timeout_s:
            raise RuntimeError('DC solve did not converge within the work budget')
        ad = multiply(direction); denominator = float(np.dot(direction, ad))
        if denominator <= 0: raise RuntimeError('DC matrix lost positive definiteness')
        step = rz/denominator; x += step*direction; residual -= step*ad
        pre = residual/diag; new_rz = float(np.dot(residual, pre))
        direction = pre + (new_rz/rz)*direction; rz = new_rz; iterations += 1
    v[unknown] = base+x
    current = g*(v[aa]-v[bb])
    balance = np.bincount(aa, weights=current, minlength=mask.size)-np.bincount(bb, weights=current, minlength=mask.size)
    for k, value in loads.items(): balance[k] += value
    kcl = float(np.max(np.abs(balance[unknown]))) if len(unknown) else 0.
    if kcl > tolerance*5: raise RuntimeError('DC residual failed the explicit KCL check')
    # Face current / copper cross-section. Average signed faces per axis at
    # each cell, then take vector magnitude; retain face maxima separately.
    jface = np.abs(current)/(pitch*thickness)
    jpeak = np.zeros(mask.size); np.maximum.at(jpeak, aa, jface); np.maximum.at(jpeak, bb, jface)
    axes=[]
    for select in [aa//w == bb//w, aa//w != bb//w]:
        count=np.bincount(np.concatenate([aa[select],bb[select]]),minlength=mask.size)
        total=np.bincount(np.concatenate([aa[select],bb[select]]),weights=np.tile(current[select],2),minlength=mask.size)
        axes.append(total/np.maximum(count,1)/(pitch*thickness))
    density=np.hypot(axes[0],axes[1])
    loss = float(np.sum(current*current/g))
    source_current = {str(k): float(balance[k]) for k in fixed}
    source_power = sum(fixed[k]*balance[k] for k in fixed)
    load_power = sum(v[k]*value for k, value in loads.items())
    return dict(voltage=v.reshape(mask.shape), current_density=density.reshape(mask.shape),
                max_face_density=jpeak.reshape(mask.shape),
                supplied=supplied.reshape(mask.shape), floating_cells=floating,
                source_current_a=source_current, copper_loss_w=loss,
                energy_balance_error_w=float(source_power-load_power-loss),
                kcl_error_a=kcl, iterations=iterations, solve_seconds=time.monotonic()-start)


def channel_transfer(frequency_hz, config):
    """ABCD cascade of distributed RLGC lines, series R/L and shunt G/C.

    Line Z0 and delay define total L=Z0*delay and C=delay/Z0. Explicit total
    R/G add frequency-independent loss. An explicit loss_model replaces R/G
    with causal geometry-backed metal/dielectric terms. Mode conversion,
    coupling and nonlinear clamps are not inferred.
    Returns Vreceiver/VThevenin, and input impedance via V/I factors.
    """
    f = np.asarray(frequency_hz, dtype=float)
    if np.any(~np.isfinite(f)) or np.any(f < 0): raise ValueError('Invalid frequencies')
    omega = 2j*np.pi*f
    a = np.ones(len(f), complex); b = np.zeros(len(f), complex)
    c = b.copy(); d = a.copy()
    elements = config['elements']
    if not elements: raise ValueError('Empty channel')
    for element in elements:
        kind = element['type']
        if kind == 'line':
            z0 = positive(element['z0_ohm'], 'line impedance')
            delay = positive(element['delay_ps'], 'line delay')*1e-12
            zz = positive(element.get('r_ohm', 0), 'line resistance', True)+omega*z0*delay
            yy = positive(element.get('g_s', 0), 'line conductance', True)+omega*delay/z0
            if 'loss_model' in element:
                from si_losses import line_zy
                zz,yy=line_zy(f,element)
            gamma = np.sqrt(zz*yy); ratio = np.ones(len(f), complex)
            nz = np.abs(gamma) > 1e-12; ratio[nz] = np.sinh(gamma[nz])/gamma[nz]
            aa = dd = np.cosh(gamma); bb = zz*ratio; cc = yy*ratio
        elif kind == 'series':
            aa = dd = 1; cc = 0
            bb = positive(element.get('r_ohm', 0), 'series resistance', True)+omega*positive(element.get('l_nh', 0), 'series inductance', True)*1e-9
        elif kind == 'shunt':
            aa = dd = 1; bb = 0
            cc = positive(element.get('g_s', 0), 'shunt conductance', True)+omega*positive(element.get('c_pf', 0), 'shunt capacitance', True)*1e-12
        else: raise ValueError('Unsupported element: '+kind)
        a, b, c, d = a*aa+b*cc, a*bb+b*dd, c*aa+d*cc, c*bb+d*dd
    rs = positive(config['source_ohm'], 'source resistance')
    rl = config.get('load_ohm')
    yl = (0 if rl is None else 1/positive(rl, 'load resistance'))+omega*positive(config.get('load_pf', 0), 'load capacitance', True)*1e-12
    vin = a+b*yl; iin = c+d*yl
    transfer = 1/(vin+rs*iin)
    if np.any(~np.isfinite(transfer)): raise ValueError('Nonfinite channel response')
    return transfer, vin, iin


def unique_path(edges, source, sink):
    """Return a tree path and topology diagnostics; never tune a shortest cycle.

    Each edge is (u, v, metadata). Parallel edges are retained as cycles.
    """
    graph = {}
    for i, (u, v, _) in enumerate(edges):
        graph.setdefault(u, []).append((v, i)); graph.setdefault(v, []).append((u, i))
    if source not in graph or sink not in graph: raise ValueError('Missing endpoint')
    parent = {source: (None, None)}; todo = [source]; component_edges = set()
    while todo:
        u = todo.pop()
        for v, i in graph[u]:
            component_edges.add(i)
            if v not in parent: parent[v] = (u, i); todo.append(v)
    if sink not in parent: raise ValueError('Endpoints are disconnected')
    cycles = len(component_edges)-len(parent)+1
    branches = [u for u in parent if len(graph[u]) > 2]
    if cycles: return dict(path=None, cycles=cycles, branches=branches, off_path_edges=None)
    path = []; u = sink
    while u != source:
        v, i = parent[u]; path.append(i); u = v
    path.reverse()
    return dict(path=path, cycles=0, branches=branches,
                off_path_edges=sorted(component_edges-set(path)))
