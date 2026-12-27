"""专项交接只限离线准备。核对清单、假设、异常和不可跨用的授权边界。"""
from copy import deepcopy
import pytest

from probes import representative_intake as check
from representative import CHANGE, read


@pytest.fixture(scope='module')
def intake():
    return check.verify()


def test_full_intake(intake):
    d = intake
    assert d['positions']==270 and d['groups']==90
    assert len(set(n for r in d['records'] for n in r['slots']))==270
    assert d['categories']['S04']['blockers']==72
    assert sum(d['categories']['S0'+str(k)]['blockers'] for k in range(5,10))==30
    assert d['offline']['s03_messages']==107 and d['offline']['s04_messages']==115
    assert d['offline']['s04_frames']==97241 and d['offline']['business_frames']==7313
    assert d['offline']['s03_geometry_intervals']>750
    assert d==read(CHANGE/'representative/intake.json')


def test_historical_blockers_are_never_replaced_with_current_admission():
    root=CHANGE/'representative'
    row=next(g['condition'] for g in read(root/'selection.json')['groups'] if g['first']==3799)
    item=next(x for x in read(root/'business/preflight.json')['records'] if x['slots'][0]==3799)
    assert check.checked_scene(item,row,item['slots'],'slots')['blockers']==['协调器冻结与恢复回读']
    with pytest.raises(ValueError):
        check.checked_scene(dict(item,blockers=[]),row,item['slots'],'slots')


@pytest.mark.parametrize('group,filename,key',[
    (1066,'s03/scenes','inputs'), (652,'s03/scenes','maps'),
    (1837,'s04/scenes','script'),(1837,'s04/scenes','slots'),
    (3181,'business/preflight','files'),(3406,'business/preflight','condition')])
def test_scene_identity(group,filename,key):
    root = CHANGE/'representative'
    plan=read(root/'selection.json')
    row=next(g['condition'] for g in plan['groups'] if g['first']==group)
    field = 'positions' if filename.startswith('s03') else 'slots'
    item=next(i for i in read(root/(filename+'.json'))['records'] if i[field][0]==group)
    positions=list(range(group,group+3))
    assert check.checked_scene(item,row,positions,field)['cid']==item['cid']
    changed = deepcopy(item)
    if key=='inputs':
        changed[key]['s03_walls'][0]['side']='invalid'
    elif key=='script':
        changed[key]['observation_ms']=1
    elif key=='files':
        changed[key]['start'][0]+=1
    else:
        changed[key]='invalid'
    with pytest.raises(ValueError):
        check.checked_scene(changed,row,positions,field)
    with pytest.raises(ValueError):
        check.checked_scene(item,dict(row,sensor_seed=3),positions,field)
