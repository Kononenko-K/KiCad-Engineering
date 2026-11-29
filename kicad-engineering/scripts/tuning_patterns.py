"""Audit saved single-track KiCad tuning patterns. JSON to stdout; never saves or refills."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

import pcbnew as p
import sexpdata as sx


# Skip strings (including escaped quotes) and KiCad line comments. Parse only
# board-level generated blocks, not every footprint, filled polygon or image.
STRUCTURE = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"|^[ \t]*#[^\r\n]*|\(\s*(generated)(?=[\s()])|[()]', re.M | re.S)


def generator_blocks(data):
    depth, start = 0, None
    for m in STRUCTURE.finditer(data):
        c = data[m.start():m.start()+1]
        if c == b'(':
            if depth == 1 and m.group(1):
                start = m.start()
            depth += 1
        elif c == b')':
            depth -= 1
            if depth == 1 and start is not None:
                yield data[start:m.end()].decode('utf-8')
                start = None


def fields(block):
    node = sx.loads(block, nil=None, true=None, false=None, line_comment='#')
    if node[0] != sx.Symbol('generated'):
        raise ValueError('Expected a generated block')
    out = {}
    for field in node[1:]:
        if isinstance(field, list):
            name = str(field[0])
            if name in out:
                raise ValueError(f'Duplicate generator field: {name}')
            out[name] = field[1:]
    return out


def scalar(f, name):
    values = f.get(name, [])
    if len(values) != 1 or isinstance(values[0], list):
        raise ValueError(f'Expected one {name} value')
    return str(values[0])


def flag(f, name):
    value = scalar(f, name)
    if value not in ('yes', 'no'):
        raise ValueError(f'Invalid {name}: {value}')
    return value == 'yes'


def straight_base(f, items):
    """Credit a base only for a two-point line spanning one endpoint chain."""
    base = f.get('base_line', [])
    if len(base) != 1 or not isinstance(base[0], list) or len(base[0]) != 3 or base[0][0] != sx.Symbol('pts'):
        return None
    a, b = base[0][1:]
    if not all(isinstance(pt, list) and len(pt) == 3 and pt[0] == sx.Symbol('xy') for pt in (a, b)):
        return None
    scale = p.pcbIUScale.IU_PER_MM
    ends = {tuple(round(float(x)*scale) for x in pt[1:]) for pt in (a, b)}
    adj = defaultdict(list)
    for item in items:
        x, y = tuple(item.GetStart()), tuple(item.GetEnd())
        adj[x].append(y)
        adj[y].append(x)
    if len(ends) != 2 or ends != {x for x in adj if len(adj[x]) == 1} or any(len(v) > 2 for v in adj.values()):
        return None
    seen, todo = set(), [next(iter(ends))]
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x)
            todo.extend(adj[x])
    return p.ToMM(math.dist(*ends)) if len(seen) == len(adj) else None


def measure(board, gen, saved, copper):
    gid = gen.m_Uuid.AsString()
    # Generators() returns opaque pointers in 10.0.4. ResolveItem gives Format
    # a BOARD_ITEM; this serializes a single loaded generator entirely in memory.
    io = p.PCB_IO_KICAD_SEXPR()
    io.Format(gen)
    native = fields(io.GetStringOutput(True))
    for key in ('uuid', 'type', 'tuning_mode', 'layer', 'rounded', 'corner_radius_percent',
                'min_spacing', 'min_amplitude', 'max_amplitude', 'single_sided', 'base_line'):
        if saved.get(key) != native.get(key):
            raise ValueError(f'{gid}: saved and loaded {key} differ')
    ids = saved.get('members', [])
    group = p.Cast_to_PCB_GROUP(gen)
    group_ids = {u.AsString() for u in group.GetGroupMemberIds()}
    if (not ids or len(ids) != len(set(ids)) or sorted(ids) != sorted(native.get('members', []))
            or set(ids) != group_ids or group_ids != set(copper)):
        raise ValueError(f'{gid}: empty, duplicate or inconsistent members (file / group / track parents)')
    items = list(copper.values())
    layer = gen.GetLayer()
    if (scalar(saved, 'layer') != p.LayerName(layer) or not p.IsCopperLayer(layer)
            or any(t.GetLayer() != layer or t.GetClass() not in ('PCB_TRACK', 'PCB_ARC') for t in items)):
        raise ValueError(f'{gid}: expected tracks and arcs on the generator copper layer')
    nets = {t.GetNetname() for t in items}
    if len(nets) != 1 or not all(nets):
        raise ValueError(f'{gid}: expected one assigned net, found {sorted(nets)}')

    arcs = {u: t for u, t in copper.items() if isinstance(t, p.PCB_ARC)}
    length = math.fsum(p.ToMM(t.GetLength()) for t in items)
    arc_length = math.fsum(p.ToMM(t.GetLength()) for t in arcs.values())
    chords = math.fsum(p.ToMM(math.dist(tuple(t.GetStart()), tuple(t.GetEnd()))) for t in arcs.values())
    base = straight_base(saved, items)
    rounded = flag(saved, 'rounded')
    return dict(uuid=gid, net=nets.pop(), layer=p.LayerName(layer), layer_name=board.GetLayerName(layer),
                locked=gen.IsLocked(), rounded=rounded, corner_style='Fillet' if rounded else 'Chamfer',
                radius_percent=float(scalar(saved, 'corner_radius_percent')),
                spacing_mm=float(scalar(saved, 'min_spacing')), min_amplitude_mm=float(scalar(saved, 'min_amplitude')),
                max_amplitude_mm=float(scalar(saved, 'max_amplitude')), single_sided=flag(saved, 'single_sided'),
                member_uuids=dict(arc=sorted(arcs), straight=sorted(set(ids)-arcs.keys())),
                members=len(items), arcs=len(arcs), member_length_mm=length, arc_length_mm=arc_length,
                chord_undercount_mm=arc_length-chords, straight_base_mm=base,
                added_to_base_mm=None if base is None else length-base)


def audit(path, uuid=None, net=None, require_fillet=False):
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    saved = [fields(block) for block in generator_blocks(data)]
    board = p.LoadBoard(str(path.resolve()))
    gids = [scalar(f, 'uuid') for f in saved]
    if len(set(gids)) != len(saved) or len(saved) != len(board.Generators()):
        raise ValueError('Saved and loaded generator counts or UUIDs disagree')
    parents = defaultdict(dict)
    for t in board.GetTracks():
        parent = t.GetParentGroup()
        if parent:
            parents[parent.AsEdaItem().m_Uuid.AsString()][t.m_Uuid.AsString()] = t

    patterns, skipped = [], []
    for gid, f in sorted(zip(gids, saved)):
        if uuid is not None and uuid != gid:
            continue
        kind = scalar(f, 'type')
        mode = scalar(f, 'tuning_mode') if kind == 'tuning_pattern' else None
        if kind != 'tuning_pattern' or mode != 'single':
            skipped.append(dict(uuid=gid, type=kind, mode=mode))
            continue
        gen = board.ResolveItem(p.KIID(gid), True)
        if not gen or gen.Type() != p.PCB_GENERATOR_T:
            raise ValueError(f'{gid}: not a native generator')
        row = measure(board, gen, f, parents[gid])
        if net is not None and row['net'] != net:
            continue
        if require_fillet and not (row['rounded'] and row['arcs'] > 0):
            raise ValueError(f'{gid}: expected Fillet with generated copper arcs; found {row["corner_style"]}, {row["arcs"]} arcs')
        patterns.append(row)
    if not patterns and (require_fillet or uuid is not None or net is not None):
        raise ValueError('No matching single-track tuning pattern')
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError('PCB changed while reading; discard this measurement')
    return dict(board_sha256=digest, kicad_version=p.GetBuildVersion(), patterns=patterns, skipped=skipped,
                totals={k: sum(r[k] for r in patterns) for k in ('members', 'arcs', 'member_length_mm', 'chord_undercount_mm')})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board', type=Path, required=True)
    ap.add_argument('--uuid', help='Exact generator UUID')
    ap.add_argument('--net', help='Exact net name from the member copper')
    ap.add_argument('--require-fillet', action='store_true', help='Fail unless each matched pattern is rounded and owns at least one arc')
    args = ap.parse_args()
    import wx
    app = wx.App(False)
    try:
        report = audit(args.board, args.uuid, args.net, args.require_fillet)
    except (ValueError, OSError) as e:
        ap.exit(1, f'{ap.prog}: {e}\n')
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
