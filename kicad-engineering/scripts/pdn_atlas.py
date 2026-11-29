"""Build a portable, self-contained multilayer PDN HTML atlas from solved cases.

Usage: python pdn_atlas.py --manifest atlas.json --output /external/atlas.html
Manifest paths are relative to the manifest, not the current directory.
Cases sharing a group use common colour limits and physical XY bounds.
"""
import argparse
import base64
import hashlib
import html
import io
import json
from pathlib import Path

import matplotlib
import numpy as np
from PIL import Image


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def raster(field, kind, limits):
    valid=np.isfinite(field)
    maximum=max(limits[kind],1e-12)
    if kind=='drop':
        scaled=field/maximum
    else:
        scaled=np.log10(np.maximum(field,maximum/1000)/(maximum/1000))/3
    rgba=(matplotlib.colormaps['turbo'](np.nan_to_num(np.clip(scaled,0,1)))*255).astype('uint8')
    rgba[:,:,3]=np.where(valid,255,0)
    stream=io.BytesIO()
    Image.fromarray(rgba).save(stream,format='PNG',optimize=True)
    return 'data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode('ascii')


def build(manifest_path, output):
    manifest_path=manifest_path.resolve();base=manifest_path.parent
    manifest=json.loads(manifest_path.read_text())
    cases=manifest['cases']
    if not cases:
        raise ValueError('At least one solved case is required')
    groups={};prepared=[];evidence={str(manifest_path):digest(manifest_path)}
    for number,case in enumerate(cases):
        native_path=(base/case['native']).resolve();result=(base/case['result']).resolve()
        report_path=result/'report.json';field_path=result/'fields.npz'
        native=json.loads(native_path.read_text());report=json.loads(report_path.read_text())
        if (report['board_sha256']!=native['board_sha256'] or
                report['config'].get('export_sha256')!=digest(native_path)):
            raise ValueError('Geometry/result provenance mismatch: '+str(result))
        if report['load_current_a']<=0 or not report['loads']:
            raise ValueError('A positive loaded scenario is required: '+str(result))
        for path in [native_path,report_path,field_path]:evidence[str(path)]=digest(path)
        rail=next(q for q in native['rails'] if q['net']==report['net'])
        pad_layers={q['pad']:q['mounting'] for q in rail['items'] if 'pad' in q}
        source=report['config'].get('source',dict(pad=rail['root']))
        identity=(report['net'],source['pad'],source.get('layer',pad_layers[source['pad']]),
                  tuple(sorted((q['pad'],q.get('layer',pad_layers[q['pad']]),q['current_a']) for q in report['loads'])))
        group=case.get('group',str(number))
        shared=groups.setdefault(group,dict(identity=identity,limits=dict(drop=0.,density=0.),
                                           bounds=[float('inf'),float('inf'),-float('inf'),-float('inf')]))
        if shared['identity']!=identity:
            raise ValueError('Comparison group must use the same net, source and load currents: '+group)
        pitch=report['config']['pitch_mm']
        with np.load(field_path,allow_pickle=False) as arrays:
            for layer in report['fields']:
                prefix=layer.replace('.','_');x=arrays[prefix+'_x_mm'];y=arrays[prefix+'_y_mm']
                for kind,suffix in [('drop','drop_mv'),('density','j_a_mm2')]:
                    field=arrays[prefix+'_'+suffix];finite=field[np.isfinite(field)]
                    if field.shape!=(len(y),len(x)):
                        raise ValueError('Field dimensions do not match axes: '+layer)
                    if finite.size:shared['limits'][kind]=max(shared['limits'][kind],float(finite.max()))
                bounds=[float(x[0]-pitch/2-1),float(y[0]-pitch/2-1),
                        float(x[-1]+pitch/2+1),float(y[-1]+pitch/2+1)]
                for i in range(4):
                    shared['bounds'][i]=(min if i<2 else max)(shared['bounds'][i],bounds[i])
        prepared.append((case,native,rail,report,field_path,group))

    payload=[]
    for number,(case,native,rail,report,field_path,group) in enumerate(prepared):
        shared=groups[group];pitch=report['config']['pitch_mm'];layers=[]
        with np.load(field_path,allow_pickle=False) as arrays:
            for i,stack in enumerate(native['layers']):
                layer=stack['name']
                if layer not in report['fields']:continue
                prefix=layer.replace('.','_');x=arrays[prefix+'_x_mm'];y=arrays[prefix+'_y_mm']
                layers.append(dict(name=layer,label='L'+str(i+1),z=stack['z_mm'],thickness=stack['thickness_mm'],
                    principal=any(q['layer']==layer and q['polygons'] for q in rail['fills']),
                    bounds=[float(x[0]-pitch/2),float(y[0]-pitch/2),float(x[-1]+pitch/2),float(y[-1]+pitch/2)],
                    drop=raster(arrays[prefix+'_drop_mv'],'drop',shared['limits']),
                    density=raster(arrays[prefix+'_j_a_mm2'],'density',shared['limits'])))
        if not layers:raise ValueError('No solved layers: '+str(field_path))
        if not any(l['principal'] for l in layers):
            for layer in layers:layer['principal']=True
        vias={}
        depths={q['name']:q['z_mm'] for q in native['layers']}
        for row in report['barrels']:
            current=abs(row['current_a'])
            via=vias.setdefault(row['uuid'],dict(uuid=row['uuid'],xy=row['xy_mm'],current=0.,layers={},segments=[]))
            via['current']=max(via['current'],current)
            for layer in row['layers']:via['layers'][layer]=max(via['layers'].get(layer,0),current)
            via['segments'].append(dict(z=sorted(depths[l] for l in row['layers']),current=current))
        pads={q['pad']:q for q in rail['items'] if 'pad' in q}
        source=report['config'].get('source',dict(pad=rail['root']));pad=source['pad']
        terminals=[dict(pad=pad,xy=pads[pad]['xy_mm'],layer=source.get('layer',pads[pad]['mounting']),source=True)]
        terminals.extend(dict(pad=q['pad'],xy=pads[q['pad']]['xy_mm'],
            layer=q.get('layer',pads[q['pad']]['mounting']),source=False,
            current=q['current_a'],drop=q['mean_drop_mv']) for q in report['loads'])
        payload.append(dict(id=str(number),label=case.get('label',report['net']),stage=case.get('stage',''),group=group,
            net=report['net'],layers=layers,vias=sorted(vias.values(),key=lambda q:-q['current']),terminals=terminals,
            bounds=shared['bounds'],limits=shared['limits'],totalCurrent=report['load_current_a'],
            resistance=report['equivalent_resistance_mohm'],maxDrop=max(q['mean_drop_mv'] for q in report['loads']),
            barrelLoss=100*sum(q['current_a']**2*q['resistance_ohm'] for q in report['barrels'])/report['copper_loss_w'],
            hash=report['board_sha256'],kcl=report['kcl_error_a'],energy=report['energy_relative_error'],
            pitch=pitch,plating=report['config']['barrel_plating_mm']))
    template_path=Path(__file__).resolve().parent.parent/'templates/pdn-atlas.html'
    template=template_path.read_text()
    data=json.dumps(payload,separators=(',',':'),allow_nan=False).replace('<','\\u003c')
    content=template.replace('__TITLE__',html.escape(manifest.get('title','Multilayer Power Atlas'))).replace('__DATA__',data)
    output=output.resolve()
    # Never overwrite the manifest or numerical inputs with presentation output.
    sidecar=output.with_suffix('.provenance.json')
    if str(output) in evidence or str(sidecar) in evidence:
        raise ValueError('Output overlaps an input file')
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(content)
    evidence[str(template_path)]=digest(template_path);evidence[str(Path(__file__).resolve())]=digest(Path(__file__).resolve())
    sidecar.write_text(json.dumps(dict(inputs=evidence,output_sha256=digest(output),cases=len(payload),
        groups={k:dict(limits=v['limits'],bounds=v['bounds']) for k,v in groups.items()}),indent=2)+'\n')
    print('Atlas:',len(payload),'cases;',round(len(content)/1e6,2),'MB;',output)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();build(args.manifest,args.output)


if __name__=='__main__':main()
