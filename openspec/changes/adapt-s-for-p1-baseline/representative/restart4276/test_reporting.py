"""用 4276 原始关闭点核对实际六份报告、两类中断、台账尝试及固定分母。"""
from representative_interruption import ALL
from formal import BATCH
from formal_archive import ReadLedger
import json
from representative import ROOT
from representative_interruption import THIRD as stop
from campaign_reports import reports
from probes.formal_delivery import verify_groups, verify_retests
from probes.formal_representative_check import verify
import pytest


def test_actual_report_before_second_replacement():
    out=ROOT/'runs'/stop.SOURCE
    ledger=ReadLedger(out/stop.STATE)
    data=reports(ledger,BATCH)
    with ledger.transaction() as db:
        rows=ledger._positions(db,BATCH)
        links=dict(db.execute('SELECT slot,original FROM retests'))
        for row in rows:
            if row['kind']=='retest':
                row['retest_of']=links[row['slot']]
        repairs={r['original']:dict(retry=r['retry'],review=json.loads(r['review']))
                 for r in db.execute('SELECT * FROM formal_repairs')}
    overall=data['基线总览']
    counts=overall['coverage']
    assert counts['original']['planned']==4026
    assert [(counts[k]['executed'],counts[k]['platform']['执行中断'])
            for k in ('original','diagnostic','retest')]==[(321,2),(168,0),(75,1)]
    version=data['基线版本']
    assert len(version['attempts'])==565 and len(version['recordings'])==561
    assert sum(t['result']['executed'] for t in version['attempts'])==564
    assert version['recordings'].keys().isdisjoint(version['interruptions'])
    assert set(version['interruptions'])=={c.TOKEN for c in ALL}
    assert overall['interruptions']==data['九类专项']['S09']['interruptions']==[c.marker() for c in ALL]
    assert verify_retests(rows,repairs)==dict(links=66,unresolved_stops=[4276])
    assert verify_groups(data,rows)==dict(inconsistent=25,diagnostic_groups=25,unresolved=3460)
    scope=verify(out,rows,data)
    assert scope['deferred']==3363 and scope['positions']['待接入']==81
    assert scope['positions']['实跑']==221 and scope['positions']['专项重开待绑定']==9
    stopped,=[r for r in data['失败用例'] if r['slot']==4276]
    assert (stopped['kind'],stopped['rep'],stopped['retest_of'])==('retest',2,3945)
    assert stopped['result']['run_id']==stop.TOKEN
    with pytest.raises(ValueError):
        verify_groups(dict(data,失败用例=[dict(r,retest_of=3943) if r is stopped else r
                                       for r in data['失败用例']]),rows)
    with pytest.raises(ValueError):
        verify_retests([dict(r,retest_of=3943) if r['slot']==4276 else r for r in rows],repairs)
