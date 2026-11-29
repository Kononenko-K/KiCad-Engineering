"""Exact, process-local KiCad sheet reuse. Never reorder an integer polygon union."""
from collections import OrderedDict
import hashlib
import os
import pcbnew as p


class SheetCache:
    """Return read-only assembled sheets. Keep a bounded LRU of real copper only."""
    def __init__(self, limit=64):
        self.limit = limit
        self.rows = OrderedDict()
        self.unions = self.hits = 0

    @staticmethod
    def _parts(zones, conductors, layer):
        parts = [(True,z.GetFilledPolysList(layer)) for z in zones]
        for t in conductors:
            g = p.SHAPE_POLY_SET()
            t.TransformShapeToPolygon(g,layer,0,10,p.ERROR_INSIDE)
            parts.append((False,g))
        return parts

    @staticmethod
    def _key(parts):
        if os.environ.get('KICAD_SHEET_UNION') != 'reference' and not any(g.ArcCount() for _,g in parts):
            # Format emits integer contour coordinates and AddOutline/AddHole
            # delimiters. Include operand type, boundaries and traversal order.
            h = hashlib.sha256()
            for zone,g in parts:
                s = g.Format(False).encode('ascii')
                h.update(bytes([zone])); h.update(len(s).to_bytes(8,'little')); h.update(s)
            return h.digest()

    def _get(self,parts,key):
        if not parts:return p.SHAPE_POLY_SET()
        if key is not None and key in self.rows:
            self.rows.move_to_end(key); self.hits += 1
            return self.rows[key]
        sheet = p.SHAPE_POLY_SET()
        for zone,g in parts:
            if zone:
                g = p.SHAPE_POLY_SET(g); g.Unfracture()
            sheet.BooleanAdd(g); self.unions += 1
        if key is not None:
            self.rows[key] = sheet
            if len(self.rows) > self.limit:
                self.rows.popitem(last=False)
        return sheet

    def get(self,zones,conductors,layer):
        parts=self._parts(zones,conductors,layer);return self._get(parts,self._key(parts))

    def changed_pair(self,za,ta,zb,tb,layer):
        """Skip *both* assemblies only for identical complete ordered operands.

        None is a proof of no geometric change, not an uninitialized sheet.
        Arcs/reference mode bypass the shortcut. Differing input streams may
        still have identical copper; callers must do their normal native XOR.
        """
        a,b=self._parts(za,ta,layer),self._parts(zb,tb,layer)
        ka,kb=self._key(a),self._key(b)
        if ka is not None and ka==kb:return None
        return self._get(a,ka),self._get(b,kb)
