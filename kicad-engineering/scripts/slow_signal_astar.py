"""JSON CLI and Python adapter for the single-layer mode of native_astar."""
import argparse
from array import array
from functools import lru_cache
import json
import math
import os
from pathlib import Path

from native_astar.backend import Backend, require_slow


@lru_cache(maxsize=4)
def _load(path):
    return Backend(path)


def _backend(library):
    path = library or os.environ.get('SIGNAL_ASTAR_LIB')
    if not path:
        raise ValueError('Build native_astar and set SIGNAL_ASTAR_LIB or pass --library')
    return _load(Path(path).resolve())


def search(start, goal, width, height, edge_ok, max_nodes, max_length, *, library=None):
    """Low-level geometry API: lengths in grid steps; caller classifies the net."""
    return _backend(library).window(start, goal, width, height, edge_ok, max_nodes, max_length)


def propose(spec, *, library=None):
    require_slow(spec['net'], spec['allowed_slow_nets'], spec['routing_class'], spec['controlled_impedance'])
    grid = spec['grid']
    if not grid or not grid[0] or any(len(r)!=len(grid[0]) or set(r)-set('.#') for r in grid):
        raise ValueError('Expected rectangular rows: . free, # blocked')
    pitch, limit = spec['pitch_mm'], spec['max_length_mm']
    if not all(math.isfinite(v) and v>0 for v in (pitch,limit)):
        raise ValueError('Invalid physical grid scale or length limit')
    occ = array('h', (-1 if c=='#' else 0 for row in grid for c in row))
    out = _backend(library).window(spec['start'], spec['goal'], len(grid[0]), len(grid), None,
                                   spec['max_nodes'], limit/pitch, occ)
    if 'length_steps' in out:
        out['length_mm'] = out['length_steps']*pitch
    return dict(out, net=spec['net'], layer=spec['layer'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--library', help='compiled slow_astar library (default: SIGNAL_ASTAR_LIB)')
    args = parser.parse_args()
    try:
        print(json.dumps(propose(json.loads(args.input.read_text()), library=args.library), indent=2))
    except (OSError, ValueError, KeyError, AttributeError) as exc:
        parser.exit(2, f'{parser.prog}: {exc}\n')
