"""Whole-body road clearance on immutable, full-length S map references.

The ordered GP slice starts and ends at the rear axle, not at a physical road
end. These checks use the complete reference geometry. A surface check cannot
grant lane usage or a route. Those checks remain in LD, LP and NAV.
"""
from functools import partial
import math

from adapter.adapter_core import _point_segment_distance
from adapter.editable_world import ego_box
from adapter.visibility import cut
from formal import require
from formal_native_inputs import frozen_car
from representative_business_safety import Sweep, routes
from representative_s03_sweep import static
from representative_s04_map import Axis, variant
from .compiler import site_model


def _identity(state):
    return state


def _range(points, lo, hi, right, left):
    return min(min(a-lo,hi-a,b-right,left-b) for a,b in points)


def _validate_width(refs, right, left):
    for ref in refs:
        profile=ref['width']['stations']
        require(profile and all(math.isclose(a,left,abs_tol=1e-8) and
                                math.isclose(b,-right,abs_tol=1e-8) for _,a,b in profile),
                '实际道路宽度与场地横界不一致 '+ref['id'])


def _axis(refs):
    start=refs[0]['points']
    x,y=start[0][:2]
    yaw=math.atan2(start[1][1]-y,start[1][0]-x)
    return Axis((x,y),tuple(ref['id'] for ref in refs),(),heading=yaw)


def _straight(refs,right,left):
    axis=_axis(refs)
    x,y=axis.origin
    c,s=math.cos(axis.heading),math.sin(axis.heading)
    length=0.
    for ref in refs:
        require(ref['geometry']=='LineString','直道参考线含曲线')
        for j,(a,b,_) in enumerate(ref['points']):
            along=(a-x)*c+(b-y)*s
            require(abs((b-y)*c-(a-x)*s)<1.e-7 and
                    (abs(along-length)<1.e-7 if j==0 else along>length),'直道不共线或断接')
            length=along
    return axis.local,partial(_range,lo=0.,hi=length,right=right,left=left),None


def _ring(poly,x,y,r,width):
    # The inner extrema of a swept polygon may be on an EDGE, not a vertex.
    near=min(_point_segment_distance((x,y),poly[i-1],q) for i,q in enumerate(poly))
    far=max(math.hypot(u-x,v-y) for u,v in poly)
    return min(near-r+width,r+width-far)


class _Approximation:
    """Pin the cubic-vs-circle discrepancy as uncertainty, never as free space."""
    def __init__(self,margin,error):
        self.margin=margin
        self.error=error
        self.shape=frozen_car()['envelope_m']

    def road(self,a,b,travel):
        lower,hit,unknown=static(a,b,self.shape,self.margin,boundary=True)
        lower-=self.error
        if lower>=0.:
            return lower,None,unknown
        # A negative lower bound alone cannot prove a physical crossing.
        # Confirm against actual body vertices outside the union of BOTH
        # possible regions. A straddling polygon that cannot be proved
        # contained or outside remains unknown.
        for j,state in enumerate((a,b)):
            if any(self.margin([p]) < -self.error for p in ego_box(state,self.shape)):
                return lower,float(j),False
        return lower,None,True


def _loop(refs,layout,back):
    """Main strip plus two half-circle returns. The central island is not road."""
    _,y=layout['origin']
    right,left=layout['lateral']
    require(left==-right and 0.<left<6.,'环路宽度无效')
    _validate_width(refs,right,left)
    (v,yb,_),(u,ey,_)=back['points']
    r=abs(yb-y)/2.
    mid=(y+yb)/2.
    x0=refs[0]['points'][0][0]
    x1=max(ref['points'][-1][0] for ref in refs if ref['points'][-1][1]==y)
    require(ey==yb and r==6. and x0<u<v<=x1 and
            sum(ref['geometry']=='MultiPoint' for ref in refs)==4,'回环道路控制点未匹配')

    def margin(poly):
        main=_range(poly,x0,x1,y+right,y+left)
        parts=[]
        for x,plane in ((u,(-1.,0.,u)),(v,(1.,0.,-v))):
            piece=cut(poly,plane)
            if piece:
                parts.append(_ring(piece,x,mid,r,left))
        centre=cut(cut(poly,(1.,0.,-u)),(-1.,0.,v))
        if centre:
            # Split at the medial axis to include intersections through the hole.
            for side in (-1.,1.):
                piece=cut(centre,(0.,side,-side*mid))
                if piece:
                    parts.append(min(left-abs(b-mid-side*r) for _,b in piece))
        return max(main,min(parts))
    # Standard quarter-circle cubic with k = 4/3*(sqrt(2)-1).
    # max radial error < 0.000273*r (roots t=(3±sqrt(3))/6).
    return _identity,margin,_Approximation(margin,.000273*r)


def _curve(refs,row):
    """Straight → 90 degree arc in either direction → perpendicular straight."""
    p=row['params']
    r=p['radius_m']
    sign=p['angle_deg']/90.
    require(abs(sign)==1 and r in (5,10,15,20),'弯道方向或曲率不明')
    _validate_width(refs,-1.5,1.5)
    first=refs[0]['points']
    require(len(first)==2 and sum(a['geometry']=='MultiPoint' for a in refs)==4,
            '弯道控制点数量不匹配')
    head=_axis(refs).heading
    axis=Axis(tuple(first[-1][:2]),(),(),heading=head)
    length=math.dist(*first)
    c,s=math.cos(head),math.sin(head)
    dx,dy=(a-b for a,b in zip(refs[-1]['points'][-1][:2],axis.origin))
    out=sign*(c*dy-s*dx)
    require(out>r and abs(c*dx+s*dy-r)<1.e-7,'弯道参考线终点位置不符')

    def margin(poly):
        parts=[]
        before=cut(poly,(-1.,0.,0.))
        if before:
            parts.append(min(min(x+length,1.5-abs(y)) for x,y in before))
        after=cut(poly,(0.,sign,-r))
        if after:
            parts.append(min(min(out-sign*y,1.5-abs(x-r)) for x,y in after))
        arc=cut(cut(poly,(1.,0.,0.)),(0.,-sign,r))
        if arc:
            parts.append(_ring(arc,0.,sign*r,r,1.5))
        return min(parts)
    # The four sub-arcs use the tangent-matching 22.5 degree cubic.
    return axis.local,margin,_Approximation(margin,1.e-6*r)


class _Fork(Sweep):
    """Reuse S's verified continuous three-branch check without P1 row selection."""
    def __init__(self,layout,model):
        from pilot_yard import ROUTES
        require(tuple(layout['roads'])==ROUTES['A'] and layout['origin']==[150.,510.] and
                layout['lateral']==[-3.,3.],'阻塞试验道路与冻结分支不符')
        keys=set().union(*ROUTES.values(),('pilot_block_approach','pilot_block_depart'))
        _validate_width([model.references[k] for k in keys],-3.,3.)
        self.shape=frozen_car()['envelope_m']
        self.radius=math.hypot(max(self.shape['front'],self.shape['rear']),
                               max(self.shape['left'],self.shape['right']))
        self.limits=507.,513.
        self.branch=True
        # Sweep.road lazily builds both sampled branch polylines at first
        # departure from the straight corridor. Prepare that same geometry
        # during world setup so a navigation tick never builds the yard.
        require(bool(routes()), '分岔试验场缺少完整的支路几何')


def boundary(case):
    """Return a world→local transform, signed body margin and optional sweep."""
    category=case['category']
    if case.get('program',{}).get('formal_walls',{}).get('source')=='P2-Q21-bend-v1':
        from .curved import margin
        return _identity,margin(case['condition']),None
    if category not in ('S04','S08') and not (
            category in ('S05','S07') and 'via' in case['positions']):
        return None
    model=site_model(case)
    layout=case['layout']
    refs=[model.references[k] for k in layout['roads']]
    row=case['condition']
    right,left=layout['lateral']
    if category=='S08':
        fork=_Fork(layout,model)
        return _identity,fork.margin,fork
    if 'via' in case['positions']:
        return _loop(refs,layout,model.references[case['positions']['via']['road']])
    kind=variant(row)
    if kind=='curve':
        return _curve(refs,row)
    if kind=='opposite':
        # graph.opposite already proves direction, adjacency, surface and map
        # permissions. The physical strip is the union of both road widths.
        require(case['graph']['edges'][0]['opposite']['source_id']=='s04_opposite'
                and (right,left)==(-1.5,4.5),'对向实体道路未核实')
        _validate_width([*refs,model.references['s04_opposite']],-1.5,1.5)
    else:
        _validate_width(refs,right,left)
    return _straight(refs,right,left)
