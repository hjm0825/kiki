"""Read-only G1 M04 follow-up. Keep the frozen report and all physical events."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from P2.tests.assessment import comparison as original
from P2.tools.catalog import Catalog, read, require
from P2.tools.assess import recorded_hashes, verify_inputs

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'S/runs/p2-mvp-pg2dqkn0'
TARGET = ROOT/'openspec/changes/implement-p2-mvp/evidence/m04-g1.json'
EXPECTED = {
    'freeze.json':'a430c225283ffbdc53e27ddfb8899809c39746cf76e10db433d4e8cb76c06235',
    'assessment.json':'1964444691dd2419cf1b2f02846327c08d5ccfd9c3048c75ade767daf090aec3',
    'comparison.json':'11cf263f1771528500ead3f9e623bcaa5c573bd29e277ea89c7297d42606ff1f',
}
REASON = '证据缺失或不一致 物理事件未匹配'


def split_events(events, previous, last, outcome):
    """A single terminal status may accompany the sole physical input.

    Do not filter by action name in general. Fail on any additional event,
    missing field, time change, prior motion, or unconfirmed terminal state.
    """
    require(len(events) == 2, '事件数量不同')
    physical, diagnostic = events
    require(physical['action']=='scene' and physical['sim_ms']==0 and physical['object_id']==1,
            '缺少唯一初始场景事件')
    t = last['sim_ms']
    p, prior = last['p2'], previous['p2']
    ctrl, u = p['control'], p['decision']['permission']
    receipt = ctrl['receipt']
    old = prior['control']['receipt']
    require(previous['sim_ms'] == t-50 and t > 0 and last['speed'] == previous['speed'] == 0
            and last['arrived'] is True and p['decision']['settled'] is True
            and not last['failed'] and not last['collision']
            and outcome == dict(status='arrived',reason='goal_stopped',collision=False,
                               arrived=True,measured_stop=True), '末帧并非停稳到达')
    require(u['phase']=='arrived' and u['reason']=='goal_stopped' and u['move'] is False
            and receipt['accepted'] is receipt['stopped'] is True
            and old['accepted'] is old['stopped'] is old['at_goal'] is True
            and old['grant']+1 == receipt['grant'] == u['grant']
            and prior['control']['reason']=='goal_hold' and prior['control']['brake']==1
            and last['control']['accepted'] is True and last['control']['source_ms']==t-50
            and last['control']['throttle']==ctrl['throttle']==0
            and last['control']['brake']==ctrl['brake']==1, '到位、撤权或制动证据不符')
    status = dict(mode='hard',reason='stop_unauthorized',required_m=None,remaining_steps=0,
                  available_m=None,brake=1.0)
    expected = dict(sim_ms=t,object_id=0,action='stop_mode',
                    params=dict(**status,grant=u['grant'],reason_code=u['reason']))
    require(original._digest(ctrl['diagnostics']['stop'])==original._digest(status)
            and original._digest(diagnostic)==original._digest(expected), '额外事件并非同一终态诊断')
    return physical, diagnostic


def check_pair(row, stored, template, catalog):
    reference, rec, _, origin = template
    token = row['run_id']
    rep = row['repeat']
    require(rep in (1,2) and stored['status']=='缺证' and stored['reason']==REASON
            and stored['p1']==reference and stored['p2']['run_id']==token
            and not stored['metrics'] and row['expected'] is True and row['audit']['ok'] is True,
            '仅可复核 G1 的两个已知事件不匹配位置')
    oldpath = ROOT/'S/runs'/origin['source']/'S/runs/tad-sim/runs'/reference['run_id']
    old,s1 = original._archive(oldpath)
    new,s2 = original._archive(SOURCE/'runs'/token)
    require(catalog.verify(new)[0] and not catalog.deadline_issue(
            read(SOURCE/'assessment.json'),row,new),'原始录制或时限证据已变')
    for name,sha in recorded_hashes(new).items():
        require(sha == row['raw_sha256'][name], '原始录制字节变化 '+name)
    require(original._sha((oldpath/'manifest.json').read_bytes())==origin['recording'],
            'P1 清单变化')
    m,n = old.manifest,new.manifest
    # Original locked versions, original event sequence and all physical frames.
    controls = original._c1(ROOT,old,new,json.loads(original._bytes(
        oldpath/'module-readback.json',origin['readback'])))
    files = original._files(ROOT,old,new,catalog.freeze)
    require(files==stored['files'],'场景输入摘要已变化')
    t = n['last_ms']
    physical,diagnostic = split_events(new.events,new.at(t-50)['frame'],new.at(t)['frame'],new.outcome)
    # Provide a read-only physical event view for this single scene check.
    # All traces and remaining evidence are read from the complete original.
    view = SimpleNamespace(manifest=n,path=new.path,events=[physical])
    scene = original._scene(old,view,s1,s2,'M04')
    second = original._trace(new,s2,scene['obstacle'],p2=True,until=t)
    key = rec['key_frames']
    end = min(m['last_ms'], key['visible']+t-second['visible_ms'])
    first = original._trace(old,s1,scene['obstacle'],p2=False,until=end)
    marked = row['metrics']['events']
    require(first['dispatch_ms']==key['dispatch'] and second['dispatch_ms']==marked['dispatch']
            and first['visible_ms']==key['visible'] and second['visible_ms']==marked['visible'],
            '收包或派发时刻不符')
    require(m['binding']['weather']==n['binding']['weather'] and
            m['weather_source']==n['weather_source']=='generated' and
            m['loaded_inputs']['scene/s-weather.xml']==n['loaded_inputs']['scene/s-weather.xml'] and
            first['weather_gap_ms'] is None and second['weather_gap_ms'] is None,
            '天气证据不全或不符')
    window,metrics = original._common(first,second,'M04',True)
    return dict(case_id='M04',repeat=rep,p1=reference,p2=token,frozen_reason=stored['reason'],
                scene=scene,control=controls,files_sha256=original._digest(files),
                events_sha256=original._digest(new.events),physical=physical,diagnostic=diagnostic,
                final_ms=t,window=window,metrics=metrics)


def review():
    files = {name:json.loads(original._bytes(SOURCE/name,sha)) for name,sha in EXPECTED.items()}
    report,stored = files['assessment.json'],files['comparison.json']
    catalog = Catalog(SOURCE)
    require(verify_inputs(catalog) and files['freeze.json']==catalog.freeze
            and report['freeze_digest']==original._digest(catalog.freeze), '冻结候选不符')
    # Execute the original verifier without changing it. It must still exclude
    # M04 #1/2 at the event check and withhold #3 due to the P1 missing trigger.
    again = original.compare(ROOT,report['runs'],source=SOURCE)
    require(original._digest(again)==original._digest(stored)==original._digest(report['comparison'])
            and stored['summary']['eligible']==3, '原比较器或证据变化')
    base,_ = original._inventory(ROOT)
    byrep = {v['repeat']:v for v in stored['pairs'] if v['case_id']=='M04'}
    rows = {r['repeat']:r for r in report['runs'] if r['case_id']=='M04'}
    require(byrep[3]['status']=='缺证' and not byrep[3]['metrics'] and
            (byrep[3]['p1']['platform']!='通过' or byrep[3]['p1']['triggered'] is not True),
            '第 3 次 P1 证据边界变化')
    pairs = [check_pair(rows[i],byrep[i],base['M04',i],catalog) for i in (1,2)]
    return dict(campaign=SOURCE.name,method='first_received_object_v1',
                status='M04 终态诊断与唯一物理事件分列复核，不改原报告，不计新增验收',
                input_sha256=EXPECTED,script_sha256=original._sha(Path(__file__).read_bytes()),
                original_summary=stored['summary'],additional_observations=pairs,
                withheld=byrep[3],limits=original.LIMITS)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true',help='首次保存独立补充件，拒绝覆盖')
    args=parser.parse_args()
    data=review()
    payload=(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    if args.write:
        with TARGET.open('xb') as sink:
            sink.write(payload)
    require(TARGET.read_bytes()==payload,'原补充件与复算不符')
    print('M04',len(data['additional_observations']),'另列，原判不变',original._sha(payload))
