"""所有审定和平台状态均为测试夹具，不产生准入文件。"""
import pytest
from campaign import Ledger,digest
from campaign_gate import CHECKS,COUNTS,METRICS,check,INITIAL
from test_campaign import inputs


def sample(stage):
    plan=dict(options=dict(versions=[INITIAL],repeats=3),conditions=[
        dict(category=k,id=i) for k,n in COUNTS.items() for i in range(n if stage=='formal' else 3)])
    review=dict(checks={k:dict(result='通过',cases=dict.fromkeys('ABC','fixture')) for k in CHECKS},
                rules=dict(version='fixture',approval='fixture',metrics={
                    k:dict(dimension=d,unit=u,direction=way,limit=0,tolerance=0)
                    for k,(d,u,way) in METRICS.items()}))
    pilots=[dict(data=dict(category=k),cid=digest(dict(category=k,id=i)),kind='original',
            result=dict(platform='通过',audit='verified',triggered=True,locked=True,review='fixture',
                        run_id=k+str(i))) for k in COUNTS for i in range(3)]
    return plan,review,pilots,lambda x,**fields:x=='fixture'


@pytest.mark.parametrize('name',CHECKS)
def test_seven(name):
    args=sample('pilot')
    check('pilot',*args)
    del args[1]['checks'][name]
    with pytest.raises(ValueError,match=name):
        check('pilot',*args)


@pytest.mark.parametrize('index',range(27))
def test_27(index):
    args=sample('formal')
    check('formal',*args)
    missing=args[2].pop(index)
    args[2].append(args[2][0])
    with pytest.raises(ValueError,match=missing['data']['category']):
        check('formal',*args)


@pytest.mark.parametrize('key',['approval','version','metrics'])
def test_rules(key):
    args=sample('formal')
    del args[1]['rules'][key]
    with pytest.raises(ValueError,match='门限'):
        check('formal',*args)


@pytest.mark.parametrize('key',list(METRICS))
def test_each_metric_required_without_fallback(key):
    args=sample('formal')
    rules=args[1]['rules']['metrics']
    del rules[key]
    with pytest.raises(ValueError,match=key):
        check('formal',*args)
    assert key not in rules


@pytest.mark.parametrize('field,value',[('dimension','安全性'),('direction','higher'),('unit','s'),
                                        ('limit',None),('tolerance',None),('tolerance',-1)])
def test_no_implicit_p95(field,value):
    args=sample('formal')
    args[1]['rules']['metrics']['planning.p95'][field]=value
    with pytest.raises(ValueError,match='planning.p95'):
        check('formal',*args)


def test_gate_integrated(tmp_path):
    db=Ledger(tmp_path)
    key=db.save(*inputs(1))
    db.create(key,'日常')
    for stage in ['pilot','formal','other']:
        with pytest.raises(ValueError):
            db.create(key,'新批次',stage,rules={'version':'fixture'})
    with db.transaction() as conn:
        assert [row[0] for row in conn.execute('SELECT stage FROM batches')]==['batch']


def test_scope_and_identity():
    plan,review,pilots,verify=sample('pilot')
    before=check('pilot',plan,review,pilots,verify)
    review['trials']={'extra':True}
    assert before==check('pilot',plan,review,pilots,verify)
    args=sample('formal')
    args[2][0]['cid']='unrelated'
    with pytest.raises(ValueError,match='S01'):
        check('formal',*args)


def test_unrelated_document(tmp_path):
    import hashlib,json
    from campaign_gate import admission,review_platform
    with pytest.raises(ValueError) as exc:
        review_platform(tmp_path)
    assert all(name in str(exc.value) for name in CHECKS)
    assert not list(tmp_path.iterdir())
    folder=tmp_path/'campaign-evidence'
    folder.mkdir()
    raw=b'{}'
    (folder/'other.json').write_bytes(raw)
    link=dict(file='other.json',sha256=hashlib.sha256(raw).hexdigest())
    plan,evidence,*_=sample('pilot')
    for item in evidence['checks'].values():
        item['cases']=dict.fromkeys('ABC',link)
    (folder/'admission.json').write_text(json.dumps(evidence))
    with pytest.raises(ValueError,match='地图与场景'):
        admission(None,tmp_path,'pilot',plan)
    with pytest.raises(ValueError,match='历史回放'):
        review_platform(tmp_path)


def test_clearance_requires_real_removal_and_observation():
    from campaign_gate import clearance_evidence
    frames=dict(stable=15050,sent=20050,removed=20050,observed=20050)
    command=dict(op='remove',id=18)
    report=dict(case='C',missing={},times=dict(dispatch=3300,started=8000,low_speed=10000,
        trigger=20050,removed=20050,empty_after_removal=20050,first_objects=8500,
        first_grid=8500,first_cloud=8500,first_prediction=8500),
        trigger_clock=dict(started_ms=8000,low_ms=14050,confirmed_ms=15050,trigger_ms=20050),
        actions=[dict(event='q18_clear/1/remove',origin='event',command=command,
                      dispatch_ms=20050,effective_ms=20050,error='')],
        clearance_event=dict(actions=dict(remove=dict(command=command,sent_ms=20050,effective_ms=20050,
            observed_ms=20050,observation_source='sdk_world',status='done',error=None))))
    assert clearance_evidence(report,frames)
    for patch in [dict(actions=[]),dict(missing={'断流':1}),dict(trigger_clock=None),
                  dict(times=dict(report['times'],empty_after_removal=19000)),
                  dict(trigger_clock=dict(report['trigger_clock'],low_ms=10000))]:
        assert not clearance_evidence(dict(report,**patch),frames)
    assert not clearance_evidence(report,{k:t-4050 for k,t in frames.items()})
    report['clearance_event']['actions']['remove']['observation_source']='S.tx'
    assert not clearance_evidence(report,frames)
