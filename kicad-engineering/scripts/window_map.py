"""Clearance-aware, sampled-boundary Voronoi maps; no route search or PCB edits.

Standard Python with numpy, scipy, shapely>=2 and matplotlib. Input is the
read-only export from window_geometry.py plus an explicit JSON profile file.
"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np
from scipy.spatial import Voronoi, QhullError
from shapely.geometry import Polygon, LineString, box, mapping
from shapely.ops import unary_union

SCHEMA='kicad-window-geometry-v1'
QUADRANT_SEGMENTS=64
# GEOS round buffers approximate circles with chords. Increase the requested
# offset to prevent those chords from undercutting a positive clearance (or
# leaving excess space during erosion). This is intentionally conservative.
BUFFER_FACTOR=1/math.cos(math.pi/(4*QUADRANT_SEGMENTS))


def number(value,name,positive=False):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError(name+' must be finite numeric data')
    if value<0 or (positive and value==0):raise ValueError(name+' must be '+('positive' if positive else 'nonnegative'))
    return float(value)


def offset(geometry,distance):
    if not distance:return geometry
    return geometry.buffer(distance*BUFFER_FACTOR,quad_segs=QUADRANT_SEGMENTS)


def polygons(records):
    shapes=[]
    for record in records:
        for shape in record['polygons']:
            poly=Polygon(shape['outer'],shape.get('holes',[]))
            if not poly.is_valid:raise ValueError('Invalid exported polygon; inspect native geometry instead of silently repairing it')
            shapes.append(poly)
    return unary_union(shapes)


def members(geometry):
    if geometry.is_empty:return []
    if geometry.geom_type=='Polygon':return [geometry]
    if hasattr(geometry,'geoms'):return [p for g in geometry.geoms for p in members(g)]
    return []


def envelope(profile,layers):
    kind=profile['kind']
    def size(key):return number(profile[key],key,True)
    if kind=='trace':width=size('width_mm')
    elif kind=='pair':width=2*size('width_mm')+number(profile['gap_mm'],'gap_mm')
    elif kind=='group':
        widths=profile['widths_mm'];gaps=profile['gaps_mm']
        if not widths or len(gaps)!=len(widths)-1:raise ValueError('A group needs N widths and N-1 gaps')
        width=sum(number(v,'group width',True) for v in widths)+sum(number(v,'group gap') for v in gaps)
    elif kind=='via':
        diameter=size('diameter_mm');drill=size('drill_mm')
        overrides=profile.get('diameter_by_layer_mm',{})
        if set(overrides)-set(layers):raise ValueError('Unknown layer in via diameters')
        diameters={l:number(overrides.get(l,diameter),'via diameter',True) for l in layers}
        if any(d<=drill for d in diameters.values()):raise ValueError('Through-via annuli must be larger than the drill on every layer')
        return max(diameters.values()),diameters,drill
    else:raise ValueError('Profile kind must be trace, pair, group or via')
    if profile.get('layer') not in layers:raise ValueError('Unknown or disabled routing layer')
    return width,{profile['layer']:width},None


def validate(data,config):
    if data.get('schema')!=SCHEMA:raise ValueError('Unsupported geometry schema')
    if not str(config.get('rules_note','')).strip():raise ValueError('Document the effective rules in rules_note')
    expected=config.get('board_sha256')
    if expected is not None and expected!=data['board_sha256']:raise ValueError('Profile PCB hash does not match export')
    guard=number(config.get('guard_mm',.002),'guard_mm')
    if guard<data['polygon_error_mm']:raise ValueError('Guard must be at least the native polygon error')
    number(config.get('sampling_pitch_mm',.025),'sampling_pitch_mm',True)
    cap=config.get('max_sites',100000)
    if isinstance(cap,bool) or not isinstance(cap,int) or cap<4:raise ValueError('max_sites must be an integer >=4')
    names=set()
    if not config.get('profiles'):raise ValueError('At least one profile is required')
    for profile in config['profiles']:
        name=profile['name']
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',name) or name in names:
            raise ValueError('Profile names must be unique filename-safe identifiers')
        names.add(name);envelope(profile,data['layers'])
        seen=set()
        for ref in profile.get('references',[]):
            if ref['layer'] not in data['layers'] or ref['layer'] in seen or not ref['net']:
                raise ValueError('References need distinct enabled layers and explicit net names')
            seen.add(ref['layer'])
        for net,value in profile.get('clearance_by_net_mm',{}).items():number(value,'clearance for '+net)
    return guard


def build_map(data,config,profile):
    guard=number(config.get('guard_mm',.002),'guard_mm')
    width,diameters,drill=envelope(profile,data['layers'])
    via=profile['kind']=='via';active=set(diameters)
    def setting(key):return number(profile.get(key,config.get(key)),key)
    clearance=setting('clearance_mm');edge=setting('edge_clearance_mm')
    hole_copper=setting('hole_to_copper_mm');hole_hole=setting('hole_to_hole_mm') if via else 0.
    overrides=profile.get('clearance_by_net_mm',{})
    context_required=max(max(clearance,*overrides.values())+width/2+guard if overrides else clearance+width/2+guard,
                         hole_copper+width/2+guard,(drill or 0)/2+hole_hole+guard)
    if data['context_mm']<context_required*BUFFER_FACTOR:
        raise ValueError('Export context is too small for profile '+profile['name'])
    domain=box(*data['box_mm'])
    # Crop boundary is an artificial footprint-containment bound, not a PCB edge.
    allowed=offset(domain,-width/2-guard)
    if data['board_outline']:
        outline=polygons([dict(polygons=data['board_outline'])])
        outline_error=number(data.get('board_outline_error_mm',0),'board outline error')
        edge_distance=width/2+edge
        if via:
            drill_edge=number(profile.get('hole_to_edge_mm',config.get('hole_to_edge_mm',0)),'hole_to_edge_mm')
            edge_distance=max(edge_distance,drill/2+drill_edge)
        allowed=allowed.intersection(offset(outline,-edge_distance-guard-outline_error))
    groups={}
    records=[r for r in data['solids'] if r['layer'] in active]
    for record in records:groups.setdefault((record.get('net',''),record['layer']),[]).append(record)
    forbidden=[]
    for (net,layer),items in groups.items():
        distance=diameters[layer]/2+max(clearance,number(overrides.get(net,clearance),'net clearance'))
        if via:distance=max(distance,drill/2+hole_copper)
        forbidden.append(offset(polygons(items),distance+guard))
    holes=polygons([r for r in data['holes'] if via or active.intersection(r['layers'])])
    # Existing hole -> new copper, and existing hole -> new through-hole.
    hole_distance=max(width/2+hole_copper,(drill or 0)/2+hole_hole if via else 0)+guard
    forbidden.append(offset(holes,hole_distance))
    keepouts=polygons([r for r in data['keepouts'] if r['layer'] in active and r['vias' if via else 'tracks']])
    forbidden.append(offset(keepouts,width/2+guard))
    reserved=[]
    for reservation in config.get('reservations',[]):
        if reservation['layer']!='all' and reservation['layer'] not in data['layers']:
            raise ValueError('Unknown reservation layer')
        if reservation['layer']!='all' and reservation['layer'] not in active:continue
        poly=Polygon(reservation['points_mm'])
        if not poly.is_valid or poly.is_empty:raise ValueError('Invalid reservation polygon')
        reserved.append(offset(poly,width/2+guard+number(reservation.get('margin_mm',0),'reservation margin')))
    reserved=unary_union(reserved)
    allowed=allowed.difference(unary_union(forbidden+[reserved]))
    refs=profile.get('references',[]);supported=domain
    for ref in refs:
        fill=polygons([r for r in data['fills'] if r['layer']==ref['layer'] and r['net']==ref['net']])
        supported=supported.intersection(offset(fill,-width/2-guard))
    free=allowed.intersection(supported)
    ref_nets={r['net'] for prof in config['profiles'] for r in prof.get('references',[])}
    fills=polygons([r for r in data['fills'] if r['layer'] in active and r['net'] not in ref_nets])
    return dict(domain=domain,occupied=polygons(records),holes=holes,reserved=reserved,
        allowed=allowed,free=free,missing_reference=allowed.difference(supported),fills=fills,
        envelope_width_mm=width,layers=sorted(active),clearance_mm=clearance,
        reference_status='filled-copper coverage only' if refs else 'not assessed',
        via_reference_contacts_assessed=False if via else None)


def skeleton(free,pitch,max_sites=100000):
    sites=[]
    for poly in members(free):
        for ring in [poly.exterior,*poly.interiors]:
            count=max(4,math.ceil(ring.length/pitch))
            if len(sites)+count>max_sites:
                raise ValueError('Boundary site limit exceeded; reduce crop or explicitly choose a coarser pitch')
            sites.extend([list(ring.interpolate(i*ring.length/count).coords)[0] for i in range(count)])
    sites=np.unique(np.round(sites,8),axis=0)
    stats=dict(sites=len(sites),sampling_pitch_mm=pitch,retained_ridges=0)
    if len(sites)<4:return [],stats
    try:vor=Voronoi(sites)
    except QhullError as exc:raise ValueError('Degenerate sampled boundary; inspect the free-space mask') from exc
    rows=[]
    for pair,indices in zip(vor.ridge_points,vor.ridge_vertices):
        if len(indices)!=2 or min(indices)<0:continue
        if np.linalg.norm(sites[pair[0]]-sites[pair[1]])<2.5*pitch:continue
        a,b=vor.vertices[indices];line=LineString([a,b])
        if line.length<1e-7 or not free.covers(line):continue
        rows.append(dict(a_mm=a.tolist(),b_mm=b.tolist(),
                         centre_space_diameter_mm=2*line.distance(free.boundary)))
    stats['retained_ridges']=len(rows)
    return rows,stats


def render(data,profile,result,rows,output,pitch,labels):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.path import Path as PlotPath
    from matplotlib.patches import PathPatch
    from shapely.geometry.polygon import orient
    fig,ax=plt.subplots(figsize=(12,9),constrained_layout=True)
    def draw(geometry,color,alpha=1,hatch=None):
        for poly in members(geometry.intersection(result['domain'])):
            vertices=[];codes=[]
            for ring in [orient(poly,1).exterior,*orient(poly,1).interiors]:
                coords=list(ring.coords);vertices.extend(coords)
                codes.extend([PlotPath.MOVETO]+[PlotPath.LINETO]*(len(coords)-2)+[PlotPath.CLOSEPOLY])
            ax.add_patch(PathPatch(PlotPath(vertices,codes),facecolor=color,edgecolor=color,
                                   linewidth=.2,alpha=alpha,hatch=hatch))
    draw(result['domain'],'#fff2ee');draw(result['free'],'#e0f0df')
    draw(result['missing_reference'],'#ffc976');draw(result['reserved'],'#dfcbea',.6)
    draw(result['fills'],'#d9aa54',.2,'///');draw(result['occupied'],'#575d65')
    draw(result['holes'],'#222222')
    if rows:
        lines=LineCollection([[r['a_mm'],r['b_mm']] for r in rows],cmap='viridis',linewidths=.8)
        values=np.array([r['centre_space_diameter_mm'] for r in rows]);lines.set_array(values)
        lines.set_clim(0,max(.001,float(np.percentile(values,90))))
        ax.add_collection(lines)
        fig.colorbar(lines,ax=ax,shrink=.65,label='Conservative centre-space reserve diameter [mm]')
    x0,y0,x1,y1=data['box_mm']
    for pad in data['pads']:
        if labels and pad['ref'] not in labels:continue
        if not set(pad['layers']).intersection(result['layers']):continue
        x,y=pad['xy_mm']
        if x0<x<x1 and y0<y<y1:
            ax.text(x,y,pad['ref']+'.'+pad['number'],ha='center',va='center',fontsize=4.5,
                    bbox=dict(facecolor='white',alpha=.75,edgecolor='none',pad=.1))
    ax.set(xlim=(x0,x1),ylim=(y1,y0),aspect='equal',xlabel='X [mm]',ylabel='Y [mm]')
    ax.set_title(profile['name']+f": envelope {result['envelope_width_mm']:.5g} mm; boundary pitch {pitch:g} mm\n"
        'Green: usable centres; orange: missing reference; purple: reservations; hatch: fill review\n'
        'Sampled-boundary Voronoi; artificial crop boundary; references: '+result['reference_status'])
    ax.grid(alpha=.15)
    for suffix in ['.png','.svg']:fig.savefig(output.with_suffix(suffix),dpi=160)
    plt.close(fig)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--geometry',type=Path,required=True)
    ap.add_argument('--config',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True,help='New external directory')
    ap.add_argument('--no-images',action='store_true',help='Write JSON and GeoJSON only')
    a=ap.parse_args();raw=a.geometry.read_bytes();cfg_raw=a.config.read_bytes()
    data=json.loads(raw);config=json.loads(cfg_raw);validate(data,config)
    if a.output.resolve().is_relative_to(Path(data['board_path']).resolve().parent):
        ap.error('Write diagnostics outside the source board directory')
    if a.output.exists():ap.error('Output directory already exists')
    a.output.mkdir(parents=True)
    pitch=config.get('sampling_pitch_mm',.025);reports=[]
    for profile in config['profiles']:
        result=build_map(data,config,profile)
        rows,stats=skeleton(result['free'],pitch,config.get('max_sites',100000))
        stem=a.output/profile['name']
        report=dict(board_sha256=data['board_sha256'],profile=profile,
            envelope_width_mm=result['envelope_width_mm'],reference_status=result['reference_status'],
            clearance_only_area_mm2=result['allowed'].area,usable_area_mm2=result['free'].area,
            usable_components=len(members(result['free'])),voronoi=stats,ridges=rows)
        stem.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n')
        geo=dict(type='FeatureCollection',features=[dict(type='Feature',properties=dict(role=role),
            geometry=mapping(result[key])) for role,key in [('usable_centres','free'),
                ('clearance_only_centres','allowed'),('missing_reference','missing_reference'),('reservations','reserved')]])
        stem.with_suffix('.geojson').write_text(json.dumps(geo)+'\n')
        if not a.no_images:render(data,profile,result,rows,stem,pitch,config.get('label_refs',[]))
        reports.append({k:v for k,v in report.items() if k!='ridges'})
    summary=dict(schema='kicad-window-map-v1',board_sha256=data['board_sha256'],
        source_hashes=data['source_hashes'],geometry_sha256=hashlib.sha256(raw).hexdigest(),
        config_sha256=hashlib.sha256(cfg_raw).hexdigest(),config=config,
        buffer_quadrant_segments=QUADRANT_SEGMENTS,buffer_radius_factor=BUFFER_FACTOR,profiles=reports,
        limitations=data['limitations']+[
            'Sampled-boundary Voronoi approximates the medial axis; it is not an exact segment Voronoi solver.',
            'The polygon free-space mask is separate; small skeleton branches can be lost at the chosen pitch.',
            'All retained fixed copper is treated as foreign, including same-net endpoint landings.',
            'Filled copper is an overlay, not a carve permission; refill and island/DC audits remain required.',
            'Reference coverage does not prove electrical connection or via return contacts.',
            'Pair/group envelopes do not solve polarity order, bends, endpoint access or timing.',
            'No automatic routes, path ranking, placement edits or PCB writes.'])
    (a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(dict(board_sha256=data['board_sha256'],profiles=len(reports),output=str(a.output))))


if __name__=='__main__':main()
