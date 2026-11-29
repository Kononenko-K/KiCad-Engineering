"""Polygon topology for exported PDN copper. Requires Shapely 2 and NetworkX.

Planar components have no inferred resistance. Only real plated barrels join
layers. Cut sets count distinct physical barrels, never individual layer edges.
"""
import argparse
import hashlib
import json
from pathlib import Path
import networkx as nx
import shapely as sh
from shapely.geometry import Polygon

_HOLES_CACHE = None


def polygonal(g):
    if g.geom_type == 'Polygon':
        return [g]
    if hasattr(g, 'geoms'):
        return [p for q in g.geoms for p in polygonal(q)]
    return []


def decode(rows):
    parts = []
    for r in rows:
        if len(r['outer']) < 3:
            continue
        q = Polygon(r['outer'], r['holes'])
        if not q.is_valid:
            repaired = sh.make_valid(q)
            if abs(repaired.area-q.area)>max(1e-8, q.area*1e-10):
                raise ValueError('Polygon repair changes area')
            q = repaired
        parts.extend(polygonal(q))
    return sh.union_all(parts)


def build(native, rail):
    global _HOLES_CACHE
    layernames = [s['name'] for s in native['layers']]
    if _HOLES_CACHE is None or _HOLES_CACHE[0] is not native:
        decoded = [(r,decode(r['polygons'])) for r in native['holes']]
        holes = {l: sh.union_all([q for r,q in decoded if l in r['layers']]) for l in layernames}
        _HOLES_CACHE = (native,holes)
    holes = _HOLES_CACHE[1]
    lands = {(r['uuid'],l):decode(polys).difference(holes[l])
             for r in rail['items'] for l,polys in r['lands'].items()}
    copper = {}
    for l in layernames:
        shapes = [decode(r['polygons']) for r in rail['fills'] if r['layer']==l]
        shapes += [g for (key,ll),g in lands.items() if ll==l]
        copper[l] = sh.union_all(shapes).difference(holes[l])
    components = {}
    for l in layernames:
        for i,q in enumerate(sorted(polygonal(copper[l]),key=lambda g:(-g.area,g.bounds))):
            components[l+':'+str(i)] = dict(layer=l, geometry=q, area_mm2=q.area)
    graph = nx.Graph()
    graph.add_nodes_from(components)
    contacts = {}
    for r in rail['items']:
        bylayer = {}
        for l in r['lands']:
            g = lands[r['uuid'],l]
            bylayer[l] = [k for k,c in components.items() if c['layer']==l and g.intersects(c['geometry'])
                         and g.intersection(c['geometry']).area>1e-12]
        contacts[r['uuid']] = bylayer
        if r.get('barrel'):
            graph.add_node(r['uuid'])
            for keys in bylayer.values():
                graph.add_edges_from((r['uuid'],k) for k in keys)
    root = next(r for r in rail['items'] if r.get('pad')==rail['root'])
    roots = [k for keys in contacts[root['uuid']].values() for k in keys]
    graph.add_node('source')
    graph.add_edges_from(('source',k) for k in roots)
    return dict(copper=copper, components=components, lands=lands, contacts=contacts, graph=graph)


def topology(native, rail, model):
    graph = model['graph']; comp = model['components']
    supplied = nx.node_connected_component(graph, 'source')
    barrels = {r['uuid']:r for r in rail['items'] if r.get('barrel')}
    pads = {}
    for r in rail['items']:
        if 'pad' in r:
            for keys in model['contacts'][r['uuid']].values():
                for k in keys:
                    pads.setdefault(k, []).append(r['pad'])
    # Vertex split graph: only physical barrels have finite cut capacity.
    dg = nx.DiGraph()
    for k in graph:
        dg.add_edge((k,0),(k,1),capacity=1 if k in barrels else 1000000)
    for a,b in graph.edges:
        dg.add_edge((a,1),(b,0),capacity=1000000)
        dg.add_edge((b,1),(a,0),capacity=1000000)
    rows = []
    for k,c in comp.items():
        entry = dict(key=k, layer=c['layer'], area_mm2=c['area_mm2'], bounds_mm=list(c['geometry'].bounds),
                     pads=sorted(set(pads.get(k,[]))), fed=k in supplied,
                     barrel_contacts=[v for v in graph[k] if v in barrels])
        if k in supplied and entry['pads']:
            value,(left,right) = nx.minimum_cut(dg, ('source',1),(k,0))
            cut = [v for v in barrels if (v,0) in left and (v,1) in right]
            if value < 1000000:
                entry['min_barrel_cut'] = int(value)
                entry['cut_vias'] = [dict(uuid=v,xy_mm=barrels[v]['xy_mm']) for v in cut]
                removed = graph.copy(); removed.remove_nodes_from(cut)
                remaining = nx.node_connected_component(removed,'source')
                lost = supplied-set(remaining)-set(cut)
                entry['cut_downstream_pads'] = sorted({pad for node in lost for pad in pads.get(node,[])})
                entry['cut_downstream_area_mm2'] = sum(comp[node]['area_mm2'] for node in lost if node in comp)
            else:
                entry['min_barrel_cut'] = None  # Same planar source path.
        rows.append(entry)
    drill_void_only = [r.get('pad',r['uuid']) for r in rail['items']
                       if not any(model['lands'][r['uuid'],l].area>1e-12 for l in r['lands'])]
    disconnected = [r.get('pad',r['uuid']) for r in rail['items']
                    if r.get('pad',r['uuid']) not in drill_void_only and
                    not any(k in supplied for keys in model['contacts'][r['uuid']].values() for k in keys)]
    return dict(net=rail['net'],root=rail['root'],components=rows, disconnected_items=disconnected,
                physical_barrels=len(barrels), planar_components=len(comp),drill_void_only_items=drill_void_only,
                limitations=['Barrel-cut count is topology only, not ampacity or IR drop.',
                             'Capacitors and passive pads are inventory, not DC loads.',
                             'No inter-pin connection is inferred through a component package.'])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--native',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args(); native=json.loads(a.native.read_text())
    reports=[]
    for rail in native['rails']:
        model=build(native,rail); report=topology(native,rail,model); reports.append(report)
        print(rail['net'],'components',len(report['components']),'unfed items',len(report['disconnected_items']),flush=True)
    a.output.write_text(json.dumps(dict(board_sha256=native['board_sha256'],
                                       export_sha256=hashlib.sha256(a.native.read_bytes()).hexdigest(),rails=reports),indent=2)+'\n')


if __name__=='__main__':
    main()
