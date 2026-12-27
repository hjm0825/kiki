"""保留两条末尾协调器诊断和独立对照，原始终止包缺少的端点身份不推断。"""
from contextlib import closing
import json
import sqlite3

from audit_incident import (HERE,P,SOURCE,TOKEN,blocks,read,raw_inventory,
                            require,digest_file,history,BUDGET,HEAD,events)
from test_boundary import A95,A96,FAIL,TOPIC
from discovery import frozen_endpoints


def inspect():
    a=read(HERE/'audit.json')
    require(a['raw_files']==raw_inventory() and (P/'history.db-wal').stat().st_size==0 and
            not (P/'history.db-journal').exists() and not a['allow_continue'] and
            history(BUDGET,True)[-1]['hash']==HEAD,'现场变化')
    rows=[]
    with closing(sqlite3.connect((P/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        for block,t in db.execute("SELECT id,t FROM blocks WHERE stream='diagnostics' AND t>=36150 ORDER BY id"):
            data,gaps=blocks.read(P,db,block,t)
            require(not gaps and set(data)=={'diagnostics'},'诊断块缺失')
            v=blocks.unpack(data)
            rows.append(dict(block=block,t=t,**v))
        require(not db.execute('SELECT 1 FROM frames WHERE t>=36200').fetchone(),'存在额外 SDK 帧')
    previous,failed=rows
    first,last=previous['packet'],failed['packet']
    error,=[m for m in last['moduleStatus'] if m['ec']]
    end=events(SOURCE)[-3]
    require(previous['t']==first['stepMessage']['timestamp']==36150 and first['ec']==0
            and failed['t']==last['stepMessage']['timestamp']==36200 and last['ec']==3000
            and last['stepMessage']['msgInfo']==[] and error['msg']==FAIL
            and error['name']=='P1_Planning' and error['ec']==3 and error['feedback']==''
            and any(TOKEN in m['feedback'] for m in last['moduleStatus'])
            and previous['monotonic_ns']<failed['monotonic_ns']<end['ns']
            and end['event']=='回读' and end['token']==TOKEN and end['audit']=='missing'
            and (P/'worker-error.log').read_text().strip().endswith('ValueError: '+FAIL)
            and not any(q in str(last) for q in ('endpoint_gid','_NODE_NAME_UNKNOWN_','_NODE_NAMESPACE_UNKNOWN_')),
            '诊断、报错或锁定结果不符')
    probe=read(A95)
    i,=probe['rejected_indices']
    point,next_point=probe['raw_changes'][i:i+2]
    seen=point['raw']
    gid=seen['primary'][TOPIC][-1][2]
    require(frozen_endpoints(seen['primary'])=={'refusal':FAIL}
            and gid==seen['fresh'][TOPIC][0][2]==next_point['raw']['primary'][TOPIC][-1][2]
            and not probe['confirmed_incident_identity'] and probe['domain']!=a['committed_prefix']['observer']['domain']
            and not probe['formal'] and a['raw_files']==raw_inventory(),'隔离域与中断混淆')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,source=SOURCE.name,
                token=TOKEN,slot=3945,terminal_diagnostics=rows,incident_endpoint_identity=None,
                incident_observer_side=None,incident_topic=None,online_receipt=False,
                inputs={p.name:digest_file(p) for p in (HERE/'audit.json',HERE/'capture.json',HERE/'vehicles.json',
                        A95,A96,P/'worker-error.log',P/'diagnostics.blocks',P/'sdk.blocks')},
                comparison_only=dict(domain=probe['domain'],candidate=gid,topic=TOPIC,
                    placeholder_seen=point['ms_to'],resolved_seen=next_point['ms_to'],
                    observation_ms_apart=next_point['ms_to']-point['ms_to'],
                    raw_placeholder=seen['primary'][TOPIC][-1],raw_peer=seen['fresh'][TOPIC][0],
                    raw_resolved=next_point['raw']['primary'][TOPIC][-1],readback_ms=probe['readback_ms']))


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))
