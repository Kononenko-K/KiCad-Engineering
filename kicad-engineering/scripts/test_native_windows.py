"""KiCad exporter integration fixture: slots, layers, graphics and FP keepouts.

Creates only a synthetic board under the supplied external --work directory.
Run with KiCad Python; does not require the scientific Python environment.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from window_geometry import export


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    a=ap.parse_args();a.work.mkdir(parents=True,exist_ok=False)
    import pcbnew as p
    import wx
    app=wx.App(False);b=p.BOARD();b.SetCopperLayerCount(4)
    def point(x,y):return p.VECTOR2I(round(x*1e6),round(y*1e6))
    def segment(start,end,layer):
        s=p.PCB_SHAPE(b);s.SetShape(p.SHAPE_T_SEGMENT);s.SetStart(point(*start));s.SetEnd(point(*end))
        s.SetWidth(100000);s.SetLayer(layer);b.Add(s);return s
    for start,end in [((0,0),(8,0)),((8,0),(8,8)),((8,8),(0,8)),((0,8),(0,0))]:
        segment(start,end,p.Edge_Cuts)
    segment((3,3),(4,3),p.F_Cu)
    f=p.FOOTPRINT(b);f.SetReference('J1');b.Add(f)
    pad=p.PAD(f);pad.SetNumber('1');pad.SetAttribute(p.PAD_ATTRIB_NPTH)
    pad.SetShape(p.PAD_SHAPE_OVAL);pad.SetDrillShape(p.PAD_DRILL_SHAPE_OBLONG)
    pad.SetSize(point(.6,1.4));pad.SetDrillSize(point(.4,1.2));pad.SetPosition(point(2,2))
    layer_set=p.LSET();layer_set.AddLayer(p.F_Cu)
    pad.SetOrientationDegrees(45);pad.SetLayerSet(layer_set);f.Add(pad)
    pad_id=pad.m_Uuid.AsString()
    pad=p.PAD(f);pad.SetNumber('2');pad.SetAttribute(p.PAD_ATTRIB_PTH)
    pad.SetShape(p.PAD_SHAPE_CIRCLE);pad.SetSize(point(1,1));pad.SetDrillSize(point(.4,.4))
    pad.SetPosition(point(6,2));pad.SetLayerSet(p.LSET.AllCuMask());f.Add(pad)
    via=p.PCB_VIA(b);via.SetPosition(point(5,5));via.SetWidth(450000);via.SetDrill(200000)
    via.SetViaType(p.VIATYPE_THROUGH);via.SetLayerPair(p.F_Cu,p.B_Cu);b.Add(via)
    track=p.PCB_TRACK(b);track.SetStart(point(1,6));track.SetEnd(point(7,6))
    track.SetWidth(150000);track.SetLayer(p.In2_Cu);b.Add(track)
    field=f.Reference();field.SetPosition(point(4,1));field.SetLayer(p.F_Cu);field.SetVisible(True)
    zone=p.ZONE(f);zone.SetLayer(p.In2_Cu);zone.SetIsRuleArea(True)
    zone.SetDoNotAllowTracks(True);zone.SetDoNotAllowVias(False)
    outline=zone.Outline();outline.NewOutline()
    for x,y in [(3,4),(4,4),(4,5),(3,5)]:outline.Append(round(x*1e6),round(y*1e6))
    f.Add(zone)
    path=a.work/'fixture.kicad_pcb';p.SaveBoard(str(path),b)
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    data=export(path,[.5,.5,7.5,7.5],2.,.001)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before
    assert len(data['holes'])==3,data['holes']
    assert set(next(r for r in data['holes'] if r['uuid']==pad_id)['layers'])==set(data['layers'])
    assert not any(r['uuid']==pad_id for r in data['solids']),'NPTH generated fictitious copper'
    assert any(r['kind']=='graphic' and r['uuid']==field.m_Uuid.AsString() for r in data['solids'])
    assert any(r['kind']=='track' and r['layer']=='In2.Cu' for r in data['solids'])
    assert len(data['keepouts'])==1 and data['keepouts'][0]['tracks'] and not data['keepouts'][0]['vias']
    assert data['board_outline']
    slot=next(r for r in data['holes'] if r['uuid']==pad_id)['polygons'][0]['outer']
    area=abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(slot,slot[1:]+slot[:1])))/2
    exact=.4*(1.2-.4)+math.pi*(.4/2)**2
    assert exact-.000001<=area<=exact+.005,(area,exact)
    (a.work/'geometry.json').write_text(json.dumps(data,indent=2)+'\n')
    report=dict(board_sha256=before,holes=3,slot_area_mm2=area,analytic_slot_area_mm2=exact,
        checks=['source unchanged','rotated NPTH slot','PTH and via holes','no NPTH copper',
                'copper field','inner-layer track','footprint keepout','closed board outline'],errors=[])
    (a.work/'checks.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))


if __name__=='__main__':main()
