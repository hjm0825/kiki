"""Connected variants of S's test yard. No source map, SDK export or past run is edited."""
from functools import lru_cache
import math

from adapter.adapter_core import Pose2D
from business_map import BusinessMap, canonical
from formal import require
from formal_bend import Arc
from formal_bend_export import controls
import pilot_yard
from pilot_yard import _turn
from representative_s04_map import Axis


class Strip:
    def __init__(self, key):
        self.base=base=pilot_yard.generate()
        self.key=key
        self.refs=base.supplement['references']
        self.features=base.document['features']
        original=base.edges[key]
        self.features.remove(original)
        del self.refs[key]
        self.template=original['properties']
        self.nodes={tuple(p[:2]):name for name,p in base.nodes.items()}
        self.points={}

    def _node(self, p):
        q=tuple(round(v,10) for v in p)
        if q not in self.nodes:
            name=f'p2_{self.key}_{len(self.nodes)}'
            self.nodes[q]=name
            self.features.append(dict(type='Feature',properties=dict(id=name,name=name,yaw=0.),
                                      geometry=dict(type='Point',coordinates=q)))
        return self.nodes[q]

    def add(self,key,*points,junction=None):
        require(key not in self.refs and len(points) in (2,4),'试验道路重复或控制点数不对')
        attrs=dict(self.template,id=key,name=key,startid=self._node(points[0]),endid=self._node(points[-1]))
        geom=dict(type='MultiPoint' if len(points)==4 else 'LineString',coordinates=points)
        self.features.append(dict(type='Feature',geometry=geom,properties=attrs))
        self.points[key]=points
        self.refs[key]=dict(surface=key,level=0,material='asphalt')
        if junction: self.refs[key]['junction']=junction

    def model(self):
        return BusinessMap(canonical(self.base.document),self.base.supplement)


@lru_cache(maxsize=3)
def revisit(key,y):
    """Re-enter exactly the same physical region; do not synthesize a second visit."""
    out=Strip(key)
    r=6.
    eps=1. if y!=420. else -1.
    u,v=171.,245. if y!=370. else 224.
    back=y+2*eps*r
    side=y+eps*r
    left=f'p2_{key}_merge'
    right=f'p2_{key}_fork'
    out.add('re_entry',(150.,y),(166.,y))
    out.add('re_merge',(166.,y),(u,y),junction=left)
    out.add(key,(u,y),(v,y))
    out.add('re_keep',(v,y),(v+2.,y),junction=right)
    out.add('re_out',(v+2.,y),(250.,y))
    out.add('re_turn1',*_turn((v,y),(v+r,y),(v+r,side)),junction=right)
    out.add('re_turn2',*_turn((v+r,side),(v+r,back),(v,back)))
    out.add('re_back',(v,back),(u,back))
    out.add('re_turn3',*_turn((u,back),(u-r,back),(u-r,side)))
    out.add('re_turn4',*_turn((u-r,side),(u-r,y),(u,y)),junction=left)
    keys=('re_entry','re_merge',key,'re_turn1','re_turn2','re_back','re_turn3','re_turn4',key)
    if y==370.:
        keys+=('re_keep','re_out')
        end,extent=240.,3.
    else:
        end,extent=215.,1.5
    waypoints=dict(start=dict(kind='start',road=keys[0],pose=[160.,y,0.]),
                   via=dict(kind='waypoint',order=1,road='re_back',pose=[195.,back,math.pi]),
                   goal=dict(kind='goal',road=keys[-1],pose=[end,y,0.]))
    info=out.base.document['s_yard']
    info['pilot']['roads']['revisit']=keys
    info['pilot']['origins']['revisit']=[150.,y]
    return out.model(),waypoints,((150.,y),keys,(10.,end-150.),(-extent,extent))


@lru_cache(maxsize=8)
def curve_map(radius,sign):
    """Drive the Q22.7 rear axle path on an attached extension north of the existing test road."""
    require(radius in (5,10,15,20) and sign in (-1,1),'弯道跟车几何无效')
    out=Strip('pilot_block_depart')
    # Replace the return road after the 100 m test road. It stays connected at each end.
    out.add('pilot_block_depart',(250.,510.),(270.,510.))
    out.add('curve_approach',*_turn((270.,510.),(300.,510.),(300.,540.)))
    out.add('curve_in',(300.,540.),(300.,620.))
    arc=Arc(Pose2D(300.,620.,math.pi/2),sign,radius,3.)
    middle=tuple(f'curve_{j}' for j in range(4))
    for j,name in enumerate(middle):
        out.add(name,*controls(arc,j,4))
    entry=arc.pose(math.pi/2)
    y=620.+radius
    x=entry.x-215.*sign
    out.add('curve_out',(entry.x,entry.y),(x,y))
    dy=20.*sign
    out.add('curve_reset1',*_turn((x,y),(x-dy,y),(x-dy,y+dy)))
    out.add('curve_reset2',*_turn((x-dy,y+dy),(x-dy,y+2*dy),(x,y+2*dy)))
    out.add('curve_back',(x,y+2*dy),(330.-15.*sign,y+2*dy))
    out.add('curve_reset3',*_turn((330.-15.*sign,y+2*dy),(330.,y+2*dy),(330.,y+2*dy-15.)))
    out.add('curve_drop',(330.,y+2*dy-15.),(330.,530.))
    out.add('curve_reset4',*_turn((330.,530.),(330.,510.),(350.,510.)))
    out.add('curve_connect',(350.,510.),(360.,510.))
    path=('curve_in',*middle,'curve_out')
    # The connector template belongs to the 6 m blockage yard. Q22.7 has a
    # single 3 m lane throughout both straights and the four curved references.
    for feature in out.features:
        props=feature['properties']
        if props['id'] in path:
            props.update(lanewidth=3.,roadwidth=3.,leftlanenum=0,rightlanenum=0)
    info=out.base.document['s_yard']
    info['pilot']['roads']['curve']=path
    info['pilot']['origins']['curve']=[300.,620.]
    info['zones'].append(dict(id='p2_curve',name='动态弯道跟车',bounds=[30,535,575,695],road=path[0]))
    return out.model(),path


def curve_layout(p,car):
    sign=int(p['angle_deg']/90)
    radius=p['radius_m']
    model,path=curve_map(radius,sign)
    start=-p['front_rear_axle_to_entry_m']-car['dimensions']['length_m']-p['gap_m']
    axis=Axis((300.,620.),path,(start,radius*math.pi/2+145.),heading=math.pi/2)
    pos=dict(start=dict(kind='start',road=path[0],pose=[*axis.xy(start,0.),axis.heading]),
             goal=dict(kind='goal',road=path[-1],pose=[*axis.xy(radius,sign*(radius+145.)),
                                                       axis.heading+sign*math.pi/2]))
    return model,axis,pos
