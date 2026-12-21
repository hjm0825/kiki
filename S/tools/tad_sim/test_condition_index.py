from collections import Counter
from math import hypot
import pytest
from condition_index import ROOT, SOURCE, condition, indexed, series, source_index
from module_binding import digest
import conditions_static


SOURCE_BYTES = (ROOT/SOURCE).read_bytes()
LINES = source_index(SOURCE_BYTES)


def group(rows, prefix, counts):
    result = list(indexed(rows, LINES))
    assert Counter(r['clause'] for r in result) == {
        f'{prefix}.{n}':c for n,c in enumerate(counts,1) if c}
    return result


def test_index():
    assert series(1,1.2,.1)==[1,1.1,1.2]==series(1.2,1,-.1)[::-1]
    for step in (.3,0,-.1):
        with pytest.raises(ValueError):
            series(1,1.2,step)
    with pytest.raises(ValueError,match='原文'):
        source_index(SOURCE_BYTES+b' ')
    r = condition('Q19.1','S01-01','基础功能','静态障碍区',dict(x_m=1,y_m=2),'出现','净距',['Q18.3'])
    same = dict(r,params=dict(y_m=2,x_m=1))
    a,b = [next(indexed([row],LINES)) for row in (r,same)]
    assert digest(a)==digest(b) and a['source_lines']=={'Q19.1':670,'Q18.3':616}
    assert digest(a)!=digest(next(indexed([dict(r,trigger='消失')],LINES)))
    with pytest.raises(ValueError,match='重复'):
        list(indexed([r,same],LINES))
    with pytest.raises(ValueError,match='单位'):
        list(indexed([dict(r,params={'gap':2})],LINES))


def test_single():
    rows = group(conditions_static.single(),'Q19',[5,24,41,11,9])
    p = [r['params'] for r in rows]
    for r,item in zip(rows,p):
        n = int(r['cases'][0][-2:])
        assert item['borrow']==({2:'右',6:'禁止',7:'右'}.get(n,'左'))
        assert item['ego_offset_m']==(3 if n==2 else 0)
        if n==11:
            assert not item['obstacles']
            continue
        obs, = item['obstacles']
        assert obs['s_m']==50 and obs['length_m']==2
        assert min(item['left_m'],item['right_m'])>=0
        assert item['left_m']+obs['width_m']+item['right_m']==pytest.approx(item['road_m'])
        assert obs['y_m']==pytest.approx(item['right_m']+obs['width_m']/2-item['road_m']/4)
    assert [(r['left_m'],r['right_m']) for r in p[:5]]==[(3.5,.5),(.5,3.5),(5,0),(.5,3.5),(0,0)]
    assert [r['right_m'] for r in p[5:29]]==[.5]*24
    assert [r['left_m'] for r in p[5:29]]==series(3.5,1.2,-.1)
    assert [r['obstacles'][0]['y_m'] for r in p[29:70]]==series(-.5,3.5,.1)
    assert [r['road_m'] for r in p[70:81]]==series(6,4,-.2)
    assert len({r['left_m'] for r in p[5:29]} & {r['left_m'] for r in p[70:81]})==6
    assert [r['add']['front_gap_m'] for r in p[-4:]]==[5,10,15,20]
    common = [r for r in rows if r['input_digest']==rows[0]['input_digest']]
    assert len({r['id'] for r in common})==4 and len({r['seed'] for r in common})==1


def test_multi():
    rows = group(conditions_static.multi(),'Q20',[30,31,16,14,19,7,4])
    p = [r['params'] for r in rows]
    assert [r['obstacles'][1]['s_m'] for r in p[:30]]==list(range(43,73))
    assert [r['contour_gap_m'] for r in p[30:61]]==pytest.approx([hypot(d,1) for d in range(31)])
    for i,item in enumerate(p[:91]):
        obs = item['obstacles']
        assert [o['y_m'] for o in obs]==([0,0] if i<30 else [0,3] if i<61 else [0,3,0])
        assert [b['s_m']-a['s_m']-2 for a,b in zip(obs,obs[1:])]==item['gaps_m']
    assert [r['gaps_m'] for r in p[61:77]]==[[i,i] for i in range(16)]
    assert [r['gaps_m'] for r in p[77:91]]==[[i,16-i] for i in range(1,16) if i!=8]
    assert 'Q20.4' in rows[69]['refs']
    for item,w in zip(p[91:110],series(3,1.2,-.1)):
        a,b = item['obstacles']
        assert b['y_m']-a['y_m']-1.5==pytest.approx(w)
        assert a['y_m']+.75==pytest.approx(item['outside_m'])
        assert 3.75-b['y_m']==pytest.approx(item['outside_m'])
        assert not item['preset_narrow']
    assert [r['obstacles'][1]['s_m'] for r in p[110:117]]==[44,47,52,57,62,67,72]
    assert all(r['obstacles'][1]['width_m']==6 for r in p[110:117])
    assert [r['add']['front_gap_m'] for r in p[-4:]]==[5,10,15,20]


def test_narrow():
    import conditions_narrow
    rows = group(conditions_narrow.rows(),'Q21',[13,40,18,36,13,60,60,50,17,4,13,26,0,12,20,8])
    def q(n):
        return [r['params'] for r in rows if r['clause']==f'Q21.{n}']
    assert len(rows)==390 and not any(r['params']['preset_narrow'] for r in rows)
    assert [r['width_m'] for r in q(1)]==[r['width_m'] for r in q(5)]==series(2.6,1.4,-.1)
    assert {'Q21.2','Q21.3'}.issubset(rows[8]['refs'])
    assert [r['params']['width_m'] for r in rows if 'Q21.14' in r['refs']]==[2.2,1.8,1.4]
    for r in q(2):
        assert r['left_wall_m']==pytest.approx(2.1-r['offset_m'])
        assert r['right_wall_m']==pytest.approx(2.1+r['offset_m'])
    assert all((abs(r['yaw_deg'])>=20)==(r['straight_gap_m']<1.427) for r in q(3))
    assert set(Counter((r['offset_m']>0,r['yaw_deg']>0) for r in q(4)).values())=={9}
    for r in q(6)+q(7):
        assert r['outer_m']-r['inner_m']==pytest.approx(r['width_m'])
        assert r['outer_m']+r['inner_m']==pytest.approx(2*r['radius_m'])
        assert r['tangent_link_m']==0 and abs(r['turns_deg'][0])==90
    assert all(sum(r['turns_deg'])==0 for r in q(7))
    for i in range(0,50,2):
        a,b=q(8)[i:i+2]
        assert a['widths_m']==b['widths_m'][::-1]
        lo,hi=a['transition_bounds_m']
        assert lo-40==80-hi and hi-lo==a['transition_m']==b['transition_m']
    assert q(9)[0]['pedestrian'] is None and all(r['opening_width_m']==1.2 for r in q(9))
    assert all('C1倒车执行不支持' in r['evidence'][1] for r in rows if r['cases'][0].startswith('S03-08'))
    assert {(r['width_m'],r['other_mps']) for r in q(11)+q(12)}=={
        (w,v) for w in series(2.8,4,.1) for v in (.5,1.,1.5)}
    assert {r['width_m'] for r in q(14)}=={3.7,3.9,4.1,1.4,1.8,2.2}
    for r in q(15):
        assert ('hole_length_m' in r)!=('drop_frames' in r)
        if 'drop_frames' in r:
            assert r['continuous_walls'] and r['drop_frames']==r['drop_s']*20
    assert Counter((r['block']['front_gap_m'],'clear' in r) for r in q(16))=={
        (d,c):1 for d in (5,10,15,20) for c in (True,False)}


def test_dynamic():
    from itertools import product
    import conditions_dynamic
    rows = group(conditions_dynamic.rows(),'Q22',
                 [0,25,9,9,12,9,24,0,18,15,15,9,9,4,8,0,25,50,15,15,40,40,60,20,26])
    assert Counter(r['cases'][0][:6] for r in rows)=={
        f'S04-{i:02}':n for i,n in enumerate((88,78,145,40,60,20,26),1)}
    def q(n):
        return [r['params'] for r in rows if r['clause']==f'Q22.{n}']
    def values(n,*keys):
        return {tuple(p[k] for k in keys) for p in q(n)}
    assert values(2,'front_mps','gap_m')==set(product((.5,.8,1.,1.2,1.5),(2,5,10,15,20)))
    for n,brakes in [(3,(.05,.1,.2)),(4,(.5,1,2))]:
        assert values(n,'brake_mps2','target_mps')==set(product(brakes,(.8,.5,.2)))
    assert values(5,'accel_mps2','target_mps')==set(product((.1,.5,1),(.8,1,1.2,1.5)))
    assert all(40+3*(1/r['accel_mps2']+2*r['each_hold_s'])<=r['observe_s'] for r in q(6))
    assert values(7,'angle_deg','radius_m','front_mps')==set(product((-90,90),(5,10,15,20),(.5,.8,1)))
    assert all(not r['overtake'] for n in range(2,8) for r in q(n))
    assert all(r['at_m']/r['front_mps']==40 and not r['borrow'] for r in q(9))
    assert values(10,'hold_s','accel_mps2')==values(11,'hold_s','accel_mps2')==set(
        product((1,3,5,10,20),(.1,.5,1)))
    assert max(40+r['cycles_count']*(2+r['hold_s']+1/r['accel_mps2']+5) for r in q(11))==151
    assert sum(r.get('permission_interval_s')==5 and not r['fixed_permission'] for r in q(12))==6
    for r in q(13):
        assert not r['report_cause']
        assert r['at_m']/r['front_mps']+r['front_mps']/r['brake_mps2']+r['hold_s'] < r['observe_s']
    assert all(r['preserve_vehicle_id'] for r in q(14))
    assert len(values(15,'phase','overtake'))==8
    assert values(17,'low_mps','hold_s')==set(product((.3,.4,.5,.6,.8),(2,5,10,20,30)))
    for a,b in zip(q(18)[::2],q(18)[1::2]):
        assert a['overtake'] and b==dict(a,overtake=False)
    assert values(19,'rear_gap_m','rear_mps')==set(product((1,3,4,5,10),(1.,1.2,1.5)))
    assert values(20,'head_gap_m','oncoming_mps')==set(product((5,10,15,20,23),(.5,1.,1.5)))
    assert all(r['occupy_opposite'] for r in q(20)+q(21) if r['lanes']=='双向两车道')
    for n,expected in [(21,[12,18,6,4]),(22,[24,8,8]),(23,[48,12]),(24,[3,6,6,5]),(25,[6,6,6,6,2])]:
        counts = Counter(r['cases'][0] for r in rows if r['clause']==f'Q22.{n}')
        assert [counts[k] for k in sorted(counts)]==expected
        assert all(p['observe_s']==(90 if n<=22 else 180) for p in q(n))
    assert all(not p['overtake'] and p['profile']=='半余弦' for p in q(22))
    assert sum(r.get('drop_s')==.5 and r['center_hold_s']==5 for r in q(23))==6
    assert all(r['comparison']['apply_only_if_supported'] for r in q(24))
    assert values_for_roads(q(25))=={'普通':{0,2,5},'停车让行':{1,2,5},'主次道路':{0,2,5},'受控':{0,2,5}}


def values_for_roads(items):
    roads = {}
    for p in items:
        assert p['limit_mps']==1 and not p['borrow'] and not p['overtake']
        if 'junction' in p:
            roads.setdefault(p['junction'],set()).add(p['forced_stop_s'])
    return roads


def test_freeze_and_reverse_lookup():
    import re
    from campaign import preview
    from condition_index import freeze
    from yard import generate
    result = freeze(SOURCE_BYTES)
    rows,slots = result['conditions'],result['slots']
    assert len(slots)==4026 and len(rows)==1342
    assert result['original'].encode()==SOURCE_BYTES and digest(result)==digest(freeze(SOURCE_BYTES))
    source = result['original'].splitlines()
    expected = {}
    for line in source[LINES['Q28.2']-1:LINES['Q28.3']-1]:
        if re.match(r'^\| S0\d ',line):
            name,count,total = line.replace(',','').strip('|').split('|')
            expected[name.strip()[:3]] = (int(count),int(total))
    assert len(expected)==9
    zones = {z['name'] for z in generate().document['s_yard']['zones']}
    by_id = {r['id']:r for r in rows}
    assert len(by_id)==len({digest(r) for r in rows})==1342
    assert {(r['seed'],r['sensor_seed']) for r in rows}=={(55,1)}
    for clause in ('Q22.18','Q22.23','Q22.24'):
        paired = [r for r in rows if r['clause']==clause]
        assert len({r['input_digest'] for r in paired})==len(paired)
    for r in rows:
        assert r['zone'] in zones and r['trigger'] and r['evidence']
        assert all(q in source[line-1] for q,line in r['source_lines'].items())
        for key in [*r['source_lines'],*r['types'],*r['cases']]:
            assert r['id'] in result['index'][key]
    assert len(result['index']['Q20.4'])==15 and len(result['index']['Q21.12'])==39
    assert len(result['index']['Q21.2'])==41 and len(result['index']['Q21.3'])==19
    assert len(result['index']['Q21.14'])==15
    for cat,(count,total) in expected.items():
        planned = [r for r in rows if r['category']==cat]
        assert len(planned)==count and {t for r in planned for t in r['types']}=={'基础功能','边界条件','异常与反例'}
        assert sum(by_id[s['id']]['category']==cat for s in slots)==total
    assert len({(s['id'],s['rep']) for s in slots})==4026
    for pos,s in enumerate(slots,1):
        r = by_id[s['id']]
        assert s==dict(slot=pos,id=r['id'],rep=(pos-1)%3+1,seed=r['seed'],cid=digest(r))
    opts = dict(name='离线预览',by='category',selected=list(expected),versions=[result['versions']],repeats=3)
    assert preview(opts,rows)['planned']==4026


def test_checked_in_archive():
    import gzip
    import json
    from condition_index import freeze,summary
    directory = ROOT/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions'
    archived = json.loads(gzip.decompress((directory/'plan.json.gz').read_bytes()))
    assert digest(archived)==digest(freeze(SOURCE_BYTES))
    assert summary(archived)==json.loads((directory/'index.json').read_bytes())
