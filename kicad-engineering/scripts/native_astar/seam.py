"""Join disconnected sampled rooms through one physically certified same-layer edge.

The caller checks the swept edge (including clearance and reference) and room
membership on its current geometry. Only its end indices enter the native wave;
no obstacle cells are erased. Preserve both endpoints when serializing the path.
"""
def wave_legs(engine, kwargs, groups, link, budget, output):
    p=kwargs['w']*kwargs['h'];a,b=link
    if a==b or a//p!=b//p:raise ValueError('a seam needs two distinct sites on one layer')
    used=0;first=None
    for start,end in ((groups[0],[a]),([b],groups[1])):
        if used>=budget:return -2,used
        rc,count=engine.wave(**kwargs,groups=[start,end],budget=budget-used,output=output);used+=count
        if rc<1:return rc,used
        if first is None:
            if output[rc-1]!=a:raise RuntimeError('first wave missed seam')
            first=output[:rc];first=first.copy() if hasattr(first,'copy') else first
        else:
            if output[0]!=b:raise RuntimeError('second wave missed seam')
            size=len(first)+rc
            if size>len(output):return -3,used
            second=output[:rc];second=second.copy() if hasattr(second,'copy') else second;output[:len(first)]=first;output[len(first):size]=second;return size,used
