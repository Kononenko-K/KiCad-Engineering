"""Read inventory.json geometry; report straight-segment overlap and endpoint cycles.

Standard Python, no CAD writes. Input is geometry.json from inventory.py.
This is a review aid, NOT native connectivity: interior contacts, track crossings,
pad-area contacts, filled copper and arcs are not resolved. Never auto-delete
reported geometry. Exact endpoints at a through-via are joined across layers.
Lengths are total planar copper, not timing/path lengths.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path


def point(xy):
    return tuple(round(x * 1000000) for x in xy)


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--geometry', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args(); g = json.loads(a.geometry.read_text())
    nets = defaultdict(list)
    for t in g['tracks']:
        nets[t['net']].append(t)
    overlaps = []; cycles = []
    for net, items in nets.items():
        ts = [t for t in items if t['kind'] == 'track']
        vs = {point(t['start']) for t in items if t.get('through_via') is True}
        parent = {}
        def find(k):
            parent.setdefault(k, k)
            if parent[k] != k:
                parent[k] = find(parent[k])
            return parent[k]
        def node(t, key):
            xy = point(t[key])
            return ('via' if xy in vs else t['layer'], xy)
        rank = 0
        for t in ts:
            u, v = find(node(t, 'start')), find(node(t, 'end'))
            if u == v:
                rank += 1
            else:
                parent[u] = v
        if rank:
            cycles.append(dict(net=net, endpoint_cycle_rank=rank))
        for i, t in enumerate(ts):
            start, end = point(t['start']), point(t['end']); d = sub(end, start)
            if d == (0, 0):
                continue
            axis = 0 if abs(d[0]) >= abs(d[1]) else 1
            lo, hi = sorted([start[axis], end[axis]])
            for q in ts[i + 1:]:
                if t['layer'] != q['layer']:
                    continue
                qs, qe = point(q['start']), point(q['end'])
                if cross(d, sub(qs, start)) or cross(d, sub(qe, start)):
                    continue
                qlo, qhi = sorted([qs[axis], qe[axis]])
                if min(hi, qhi) > max(lo, qlo):
                    overlaps.append(dict(net=net, layer=t['layer'], uuids=[t['uuid'], q['uuid']]))
    report = dict(board_sha256=g['board_sha256'], collinear_overlaps=overlaps,
                  endpoint_cycles=cycles, limitations=__doc__)
    report['vias_without_type_metadata'] = sum(t['kind']=='via' and 'through_via' not in t for t in g['tracks'])
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(overlaps=len(overlaps), cycle_nets=len(cycles))))


if __name__ == '__main__':
    main()
