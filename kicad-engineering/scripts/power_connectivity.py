"""Read-only power connectivity through individual filled islands and conductors.

Unlike treating a ZONE as one vertex, each filled island has its own node.
Used for explicitly recorded multilayer power repairs after signal routing.
"""
import pcbnew as p


def uid(item):return str(item.m_Uuid.AsString())


def net_conductors(board,net):
    """Pads, tracks/vias and net-aware copper shapes; never whole zones."""
    shapes=list(board.GetDrawings())
    for footprint in board.GetFootprints():shapes.extend(footprint.GraphicalItems())
    return ([q for f in board.GetFootprints() for q in f.Pads() if q.GetNetname()==net]
        +[t for t in board.GetTracks() if t.GetNetname()==net]
        +[q for q in shapes if isinstance(q,p.PCB_SHAPE) and p.IsCopperLayer(q.GetLayer()) and q.GetNetname()==net])


def audit_power_net(board,net,source):
    conn=board.GetConnectivity()
    conductors=net_conductors(board,net)
    items={uid(t):t for t in conductors};graph={key:set() for key in items}
    def edge(a,c):graph[a].add(c);graph[c].add(a)
    for key,item in items.items():
        # Shapes may form pad-to-shape-to-shape-to-track chains. Query all
        # direct native contacts, but exclude ZONE objects from this graph:
        # filled islands are added individually below.
        for other in conn.GetConnectedItems(item):
            if uid(other) in items:edge(key,uid(other))
    # Connectivity's per-layer flag may be false for a fill wholly contained
    # within an enabled annulus. FlashLayer describes actual land presence.
    # Keep drill voids out of the geometric contact test (1-nm outer polygon).
    holes={}
    for key,item in items.items():
        if isinstance(item,(p.PCB_VIA,p.PAD)):
            hole=item.GetEffectiveHoleShape()
            if hole and hole.GetWidth()>0:
                poly=p.SHAPE_POLY_SET();hole.TransformToPolygon(poly,1,p.ERROR_OUTSIDE)
                holes[key]=poly
    lands={};islands=[];island_shapes=[]
    for zone in board.Zones():
        if zone.GetNetname()!=net or zone.GetIsRuleArea():continue
        for layer in zone.GetLayerSet().Seq():
            if not p.IsCopperLayer(layer):continue
            fill=zone.GetFilledPolysList(layer)
            for i in range(fill.OutlineCount()):
                key=uid(zone)+':'+str(layer)+':'+str(i);graph[key]=set();shape=fill.UnitSet(i)
                for itemkey,item in items.items():
                    if not item.IsOnLayer(layer):continue
                    if isinstance(item,(p.PCB_VIA,p.PAD)) and not item.FlashLayer(layer):continue
                    # An annulus or land may overlap a filled island even when its
                    # centre lies outside it (notably at a short pour's endpoint).
                    effective=item.GetEffectiveShape(layer)
                    if not p.SHAPE.Collide(shape,effective,0):continue
                    contact=shape
                    if itemkey in holes:
                        # Clip the small land first; subtracting a drill from an
                        # entire board-sized ground island for every via is costly.
                        landkey=(itemkey,layer)
                        if landkey not in lands:
                            land=p.SHAPE_POLY_SET()
                            item.TransformShapeToPolygon(land,layer,0,1,p.ERROR_INSIDE)
                            land.BooleanSubtract(holes[itemkey]);lands[landkey]=land
                        contact=p.SHAPE_POLY_SET(lands[landkey]);contact.BooleanIntersection(shape)
                    if contact.OutlineCount() and p.SHAPE.Collide(contact,effective,0):edge(key,itemkey)
                for otherkey,otherlayer,othershape in island_shapes:
                    if layer==otherlayer and p.SHAPE.Collide(shape,othershape,0):edge(key,otherkey)
                island_shapes.append((key,layer,shape))
                islands.append(dict(key=key,layer=board.GetLayerName(layer),contacts=len(graph[key])))
    origin=next(q for f in board.GetFootprints() if f.GetReference()==source[0] for q in f.Pads() if q.GetNumber()==source[1])
    if origin.GetNetname()!=net:raise RuntimeError('Power source net mismatch')
    todo=[uid(origin)];seen=set()
    while todo:
        key=todo.pop()
        if key in seen:continue
        seen.add(key);todo.extend(graph[key]-seen)
    disconnected=[dict(uuid=key,kind=type(item).__name__,xy=[p.ToMM(v) for v in item.GetPosition()],
                       pad=(item.GetParentFootprint().GetReference()+'.'+item.GetNumber()) if isinstance(item,p.PAD) else None)
                   for key,item in items.items() if key not in seen]
    components=[];remaining=set(graph)
    while remaining:
        todo=[next(iter(remaining))];component=set()
        while todo:
            key=todo.pop()
            if key in component:continue
            component.add(key);todo.extend(graph[key]-component)
        remaining-=component
        components.append(dict(conductors=sorted(component&set(items)),islands=sorted(component-set(items)),fed=uid(origin) in component))
    return dict(net=net,source=source,conductors=len(items),islands=islands,
                disconnected=disconnected,unfed_islands=[r['key'] for r in islands if r['key'] not in seen],components=components)


def verify_repairs(board,records,before_path):
    before=p.LoadBoard(str(before_path));before.BuildConnectivity()
    zones={uid(z):z for z in board.Zones()};errors=[];reports=[];seen=set()
    for rec in records:
        net=rec['net'];z=zones.get(rec['uuid'])
        if z is None or z.GetNetname()!=net or z.GetLayer()!=rec['layer']:
            errors.append(net+' missing declared auxiliary power pour');continue
        if net in seen:continue
        seen.add(net)
        old=audit_power_net(before,net,rec['source']);new=audit_power_net(board,net,rec['source'])
        previous={r['uuid'] for r in old['disconnected']}
        lost=[r for r in new['disconnected'] if r['uuid'] not in previous]
        if lost:errors.append(net+' newly disconnected power conductors: '+str(lost))
        if any(r['kind']=='PCB_VIA' for r in new['disconnected']):errors.append(net+' unfed power vias')
        if new['unfed_islands']:errors.append(net+' unfed filled islands: '+str(new['unfed_islands']))
        new['previously_unrouted']=old['disconnected'];reports.append(new)
    return dict(errors=errors,rails=reports)
