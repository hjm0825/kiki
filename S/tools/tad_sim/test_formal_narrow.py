"""直墙预检不能覆盖旋转、平滑过渡、动态或感知干预。"""
from collections import Counter
import gzip
import json
from pathlib import Path

import pytest

from adapter.visibility import View
from first_cases import observation
from formal_narrow import family,inputs,matches,sections,survey,verify_profile,walls


@pytest.fixture(scope='module')
def cases():
    path=Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'
    return [r for r in json.loads(gzip.decompress(path.read_bytes()))['conditions'] if r['category']=='S03']


def test_coverage_no_dynamic_substitution(cases):
    approved=[r for r in cases if matches(r)]
    assert len(cases)==390 and len(approved)==99
    assert Counter(family(r) for r in approved)=={'短门洞':53,'长直通道':13,'宽度突变':10,
                                                 '无人开口':1,'单侧与货物':12,'单侧缺口':10}
    for row in cases:
        if matches(row):
            p=row['params']
            assert not p.get('yaw_deg') and not p.get('pedestrian') and not p.get('transition_m')
            assert not any(k in p for k in ('drop_frames','script_vehicle','block'))
            assert inputs(row)['draft']=={}
            assert not matches(dict(row,seed=56))
        else:
            with pytest.raises(ValueError):
                inputs(row)


def test_mirrored_offsets_and_identical_start(cases):
    for r in cases:
        if r['clause']!='Q21.2':
            continue
        offset=r['params']['offset_m']
        a,b=[x['command'] for x in inputs(r)['barriers']]
        assert a['width']==pytest.approx(2.1-offset)
        assert b['width']==pytest.approx(2.1+offset)
        assert a['x']==b['x']==200 and a['length']==b['length']==1
        assert a['y']-a['width']/2==pytest.approx(370+offset+.9)
        assert b['y']+b['width']/2==pytest.approx(370+offset-.9)


def test_hole_does_not_split_opposite_wall(cases):
    for row in cases:
        if row['cases']!=['S03-11']:
            continue
        p=row['params']
        items=[r['command'] for r in inputs(row)['barriers']]
        continuous,=[c for c in items if c['length']==40]
        assert len(items)==3 and (continuous['y']<370)==(p['side']=='左')
        assert sum(v['length'] for v in items)==pytest.approx(80-p['hole_length_m'])


@pytest.mark.parametrize('key,value',[('op','move'),('height',2),('yaw',.1),('length',.9),('width',1.5),
                                      ('x',201),('y',369),('id',2)])
def test_reject_shifted_profile(cases,key,value):
    profile=sections(cases[0])
    fixed=walls(profile)
    fixed[0]['command'][key]=value
    with pytest.raises(ValueError):
        verify_profile(profile,fixed)


def test_one_wall_can_extend_across_road_center(cases):
    for row in cases:
        if row['cases']==['S03-09']:
            wall,=inputs(row)['barriers']
            assert row['params']['wall_m']==wall['command']['width']
            assert 6-wall['command']['width']==pytest.approx(row['params']['width_m'])


def test_range_clips_real_object_and_cloud(cases):
    cfg=observation()
    row=next(r for r in cases if r['cases']==['S03-02'])
    v=View(cfg)
    assert not survey(row,v,10)['visible']
    for s in (46,50,54):
        sample=survey(row,v,s)
        assert len(sample['visible'])==2 and sample['cloud_points'] and sample['occupied']
        assert all(o['front_m']==pytest.approx(25) and o['rear_m']==pytest.approx(-5) for o in sample['visible'])
    with pytest.raises(ValueError):
        survey(row,View(dict(cfg,mode='truth')),50)


def test_owner_receiver_do_not_certify_rejected_edges(cases):
    import yaml
    from first_trace import T100
    from probes.formal_placement import placement
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    proofs=[(family(r),placement(r,shape)) for r in cases if matches(r)]
    assert Counter(kind for kind,p in proofs if not p['accepted'])=={'宽度突变':10}
    assert sum(p['accepted'] for _,p in proofs)==89
    for kind,p in proofs:
        if p['accepted']:
            assert p['ms']==50 and p['entities']>0
        else:
            assert p['ms']==0 and '未生效' in p['receiver']
            assert [e['command']['id'] for e in p['errors']]==[2,4]
            assert all(e['effective_ms'] is None and '冲突' in e['error'] for e in p['errors'])


def test_placement_receives_all_eligible_static_starts():
    import yaml
    from first_trace import T100
    import formal_scene as scene
    from probes.formal_placement import placement
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    rows=json.loads(gzip.decompress(scene._source().read_bytes()))['conditions']
    selected=[r for r in rows if scene.implemented(r) or scene.formal_stop.matches(r)]
    assert Counter(r['category'] for r in selected)=={'S01':88,'S02':121}
    assert sum(scene.event_supported(r) for r in selected)==11
    for row in selected:
        proof=placement(row,shape)
        assert proof['accepted'] and proof['entities']==len(row['params']['obstacles'])


def test_placement_refuses_other_receiver_failures(cases,monkeypatch):
    import yaml
    from first_trace import T100
    from probes.formal_placement import Receiver,placement
    row=next(r for r in cases if family(r)=='宽度突变')
    def damaged(*args,**kwargs):
        raise RuntimeError('回读错代')
    monkeypatch.setattr(Receiver,'accept',damaged)
    with pytest.raises(RuntimeError,match='回读错代'):
        placement(row,yaml.safe_load(T100.read_bytes())['envelope_m'])
