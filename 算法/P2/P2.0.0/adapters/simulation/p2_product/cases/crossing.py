"""An explicitly numbered Q25.8 engineering stimulus, never the default slot."""
from copy import deepcopy
from math import atan2
from formal import digest,require


NAME='Q25.8-side-cross-v1'


def configure(case,supplement):
    row=case['condition']
    require(supplement==NAME and row['clause']=='Q25.8' and row['params']['overlap']=='目标实际横穿',
            '未登记的横穿补充条件')
    original=case['program']
    event=original['events']['q25_side']
    source=event['actions']['place']['command']
    require(source['kind']=='pedestrian' and source['speed']==1. and source['x']==190. and
            source['route']==[[190.,365.]] and event['condition']['type']=='line' and
            original['elements']['q25_area']['mode']=='left','横穿脚本基准变化')
    changed=deepcopy(original)
    changed['source_program_sha256']=digest(original)
    current=changed['events']['q25_side']
    # Independent test only. The original pedestrian crosses before its
    # outline ever touches the lateral contour. Here the same-size pedestrian
    # starts beside the car and walks diagonally to the surveyed centreline,
    # then continues to the opposite side. No observer or LD state is consulted.
    current['condition']['points']=[[189.5,367.],[189.5,373.]]
    command=current['actions']['place']['command']
    command['route']=[[193.,370.],[193.,365.]]
    command['yaw']=atan2(370.-command['y'],193.-command['x'])
    case.update(program=changed,supplement=NAME,layer='新增',source='P2-'+NAME,
                display_id=case['display_id']+'-'+NAME,label=case['label']+' '+NAME)
