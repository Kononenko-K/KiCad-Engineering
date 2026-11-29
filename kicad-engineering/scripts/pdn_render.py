"""Plot multilayer sheet drop/current density and physical barrel currents."""
import argparse
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm, Normalize


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--native',type=Path,required=True);ap.add_argument('--result',type=Path,required=True)
    a=ap.parse_args();native=json.loads(a.native.read_text());r=json.loads((a.result/'report.json').read_text())
    if native['board_sha256']!=r['board_sha256']:
        raise ValueError('Geometry/result provenance mismatch')
    rail=next(q for q in native['rails'] if q['net']==r['net']);arrays=np.load(a.result/'fields.npz')
    layers=[s['name'] for s in native['layers'] if any(q['layer']==s['name'] and q['polygons'] for q in rail['fills'])]
    if not layers:
        layers=list(r['fields'])
    bypad={q['pad']:q for q in rail['items'] if 'pad' in q}
    loads={q['pad'] for q in r['loads']};source=r['config'].get('source',dict(pad=rail['root']))['pad']
    vias={}
    for row in r['barrels']:
        if row['uuid'] not in vias or abs(row['current_a'])>abs(vias[row['uuid']]['current_a']):
            vias[row['uuid']]=row
    top=sorted(vias.values(),key=lambda q:-abs(q['current_a']))[:12]
    pitch=r['config']['pitch_mm']
    for kind,suffix,label in [('drop','drop_mv','DC drop (mV)'),('density','j_a_mm2','Sheet current density (A/mm²)')]:
        fig,axes=plt.subplots(int(np.ceil(len(layers)/2)),2,figsize=(16,5*int(np.ceil(len(layers)/2))),squeeze=False)
        vmax=max(np.nanmax(arrays[l.replace('.','_')+'_'+suffix]) for l in layers)
        norm=Normalize(0,max(vmax,1e-12)) if kind=='drop' else LogNorm(max(vmax/1000,1e-9),max(vmax,1e-8))
        image=None
        for ax,layer in zip(axes.ravel(),layers):
            prefix=layer.replace('.','_');x=arrays[prefix+'_x_mm'];y=arrays[prefix+'_y_mm'];field=arrays[prefix+'_'+suffix]
            image=ax.imshow(field,extent=[x[0]-pitch/2,x[-1]+pitch/2,y[-1]+pitch/2,y[0]-pitch/2],origin='upper',interpolation='nearest',cmap='turbo',norm=norm)
            for i,row in enumerate(top):
                x0,y0=row['xy_mm'];current=abs(row['current_a'])
                ax.scatter([x0],[y0],s=15+140*current/r['load_current_a'],facecolors='none',edgecolors='black',linewidths=.6)
                ax.annotate(str(i+1),(x0,y0),xytext=(4,4),textcoords='offset points',fontsize=7)
            for pad in [source]+sorted(loads):
                q=bypad[pad]
                if q['mounting']!=layer:
                    continue
                ax.scatter(*q['xy_mm'],marker='*' if pad==source else 'x',s=90 if pad==source else 20,c='black')
                if len(loads)<5 or pad==source:
                    ax.annotate(pad,q['xy_mm'],fontsize=8,xytext=(5,-9),textcoords='offset points')
            ax.set_title(layer);ax.set_xlabel('X (mm)');ax.set_ylabel('Y (mm)');ax.set_aspect('equal');ax.grid(alpha=.15)
        for ax in axes.ravel()[len(layers):]:ax.axis('off')
        fig.colorbar(image,ax=list(axes.ravel()),label=label,shrink=.65,pad=.02)
        fig.suptitle(r['net']+' | NORMALIZED '+str(round(r['load_current_a'],3))+' A | '+label+'\n'+
                     'h='+str(pitch)+' mm; assumed barrel plating '+str(r['config']['barrel_plating_mm']*1000)+' um; circles = ranked via currents',fontsize=13)
        fig.savefig(a.result/(kind+'.png'),dpi=150,bbox_inches='tight')
        fig.savefig(a.result/(kind+'.svg'),bbox_inches='tight');plt.close(fig)
    # All-layer barrel maximum is a magnitude summary, not a sum of segment currents.
    rows=['rank,uuid,x_mm,y_mm,peak_abs_current_a,layer_from,layer_to,segment_drop_mv']
    for i,row in enumerate(top):
        rows.append(','.join(map(str,[i+1,row['uuid'],*row['xy_mm'],abs(row['current_a']),*row['layers'],abs(row['drop_mv'])])))
    (a.result/'top_vias.csv').write_text('\n'.join(rows)+'\n')
    fig,ax=plt.subplots(figsize=(11,8))
    for layer in layers:
        prefix=layer.replace('.','_');x=arrays[prefix+'_x_mm'];y=arrays[prefix+'_y_mm'];field=arrays[prefix+'_drop_mv']
        ax.contour(x,y,np.isfinite(field).astype(float),levels=[.5],colors=['#bbbbbb'],linewidths=.3)
    vv=list(vias.values());xy=np.array([q['xy_mm'] for q in vv]);curr=np.array([abs(q['current_a']) for q in vv])
    if len(vv):
        im=ax.scatter(xy[:,0],xy[:,1],s=15+240*curr/r['load_current_a'],c=curr,cmap='plasma',vmin=0,vmax=r['load_current_a'],edgecolors='black',linewidths=.3)
        fig.colorbar(im,ax=ax,label='Maximum |current| on a barrel segment (A)')
    for i,row in enumerate(top):
        ax.annotate(f"{i+1}: {abs(row['current_a']):.3f} A",row['xy_mm'],xytext=(5,5),textcoords='offset points',fontsize=8)
    ax.invert_yaxis();ax.set_aspect('equal');ax.set_xlabel('X (mm)');ax.set_ylabel('Y (mm)')
    ax.set_title(r['net']+' | physical barrel currents | NORMALIZED 1 A scenario')
    fig.savefig(a.result/'via_current.png',dpi=160,bbox_inches='tight');fig.savefig(a.result/'via_current.svg',bbox_inches='tight');plt.close(fig)


if __name__=='__main__':main()
