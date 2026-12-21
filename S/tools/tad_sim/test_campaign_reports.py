import json
import pytest
from campaign_reports import reports,export
from test_campaign import inputs,Ledger
from test_campaign_results import rate,RULE


def example(db):
    options,rows=inputs(20,True)
    db.create(db.save(dict(options,name='Q16.9 · 合成测试'),rows),'demo',
              rules=dict(version='测试',metrics=dict(lp=RULE,partial=RULE)))
    for i in range(120):
        j=db._next('demo')
        n=i//2
        status='通过' if n<(46,50)[i%2] else '失败'
        result=rate()
        result.update(run_id=j['id'],algorithm=status,locked=True,reason='碰撞' if status=='失败' else '',
                      ms=400 if status=='失败' else None)
        if n<2 and i%2:
            result['condition']='changed'
        if n==2:
            result['triggered']=False
        if n in (3,4):
            result['metrics']={}
        else:
            result['metrics']=dict(lp=dict(value=18.6 if i%2==0 else 20.1,unit='ms',ms=350))
            if n>6:
                result['metrics']['partial']=dict(result['metrics']['lp'])
        db._commit(j,result)
    return 'demo'


def test_paired(tmp_path):
    db=Ledger(tmp_path)
    batch=example(db)
    data=reports(db,batch)
    overall=data['基线总览']
    assert [(s['passed'],s['planned']) for s in overall['sides']]==[(46,60),(50,60)]
    assert overall['pairs']==60 and overall['comparable']==55
    assert overall['points']==pytest.approx(100*4/60)
    assert overall['excluded']=={'条件不同':2,'场景未触发':1,'数据缺失':2}
    assert overall['changes']['lp']['denominator']==55
    assert overall['changes']['partial']['denominator']==53
    assert data['失败用例'][0]['result']['ms']==400
    assert {'失败','不一致','新增通过','退化'}<=set(data['九类专项']['S01']['groups'][15]['tags'])
    from pathlib import Path
    files=list(Path(export(db,batch)['directory']).glob('*.json'))
    assert len(files)==6
    for file in files:
        assert json.loads(file.read_text())['data']==data[file.stem]


def test_single(tmp_path):
    db=Ledger(tmp_path)
    db.create(db.save(*inputs(1)),'one')
    db.unsupported('one',db.positions('one')[0]['cid'],0,'算法','倒车','依据01')
    data=reports(db,'one')
    assert 'pairs' not in data['基线总览']
    assert data['基线总览']['sides'][0]['executed']==0
    assert data['能力缺口'][2]['result']['basis']=='依据01'
