"""Additional frozen positions use the same Q28 parameters with explicit P2 world inputs."""
from functools import lru_cache

from formal import require
from business_map import BusinessMap, canonical
from formal_native_inputs import frozen_car
import pilot_yard
import pilot


@lru_cache(maxsize=1)
def yard():
    return pilot_yard.generate()


def program(data):
    draft=data['draft']
    return dict(events=draft.get('events',{}),elements=draft.get('added',{}))


def right(row):
    from copy import deepcopy
    p=row['params']
    require(row['cases'] in (['S01-02'],['S01-07']) and p['borrow']=='右' and
            p['ego_offset_m'] in (0.,3.) and p['road_m']==6. and p['lane_m']==3.,
            '右侧借道条件变化')
    original=yard()
    doc=deepcopy(original.document)
    settings=deepcopy(original.supplement)
    features=doc['features']
    edge,=[f for f in features if f['properties']['id']=='static']
    # Match the chosen reference lane. The two boundaries do not move.
    offset=p['ego_offset_m']
    if offset:
        props=edge['properties']
        props.update(leftlanenum=0,rightlanenum=1)
        for key in (props['startid'],props['endid']):
            for f in features:
                g=f['geometry']
                attrs=f['properties']
                if attrs['id']==key: g['coordinates'][1]+=offset
                if attrs.get('startid')==key: g['coordinates'][0][1]+=offset
                if attrs.get('endid')==key: g['coordinates'][-1][1]+=offset
    settings['references']['static']['permissions']=dict(forward=dict(
        borrow_left=False,cross_left=False,borrow_right=True,cross_right=True))
    model=BusinessMap(canonical(doc),settings)
    pos={name:dict(kind=name,road='static',pose=[x,330.+offset,0.]) for name,x in [('start',140.),('goal',220.)]}
    data=dict(draft={},barriers=[dict(event=f'right_{i}',at_ms=0,command=dict(op='add',id=i,
        x=130.+item['s_m'],y=330.+item['y_m'],yaw=0.,length=item['length_m'],width=item['width_m'],height=1.))
        for i,item in enumerate(p['obstacles'],1)])
    layout=((130.,330.+offset),('static',),(10.,90.),(-1.5-offset,4.5-offset))
    return model,pos,layout,data,program(data),[]


def extra(row):
    category=row['category']
    if category=='S01':
        return right(row)
    if category=='S03':
        from .narrow import scenario
        return scenario(row)
    if category=='S04':
        from .dynamic import scenario
        return scenario(row)
    if category in ('S05','S06','S07','S08','S09'):
        from .business import scenario
        return scenario(row)
    raise ValueError('未识别的正式场景类别 '+category)
