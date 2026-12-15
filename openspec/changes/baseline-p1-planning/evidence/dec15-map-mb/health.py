"""S25 原装 MB 同一进程的心跳、超时事件、控制输出与恢复。"""
import json
import time
from pathlib import Path
from communication_msgs.msg import HeartBeat
import bridge as b
import probe as p


def capture():
    b.start(p.fixture(lanes=1))
    receipt = {}
    def capture_beat(msg):
        receipt[msg.process_id,msg.sequence] = time.monotonic_ns()
        b.inbox['/monitor/heartbeat'].append(msg)
    p.n.create_subscription(HeartBeat,'/monitor/heartbeat',capture_beat,10)
    b.mission()
    for i in range(5):
        b.cycle('missing',order='missing')
    for i in range(38):
        msg=b.next_input()
        b.send(msg)
    b.send(b.next_input(),reach=True)
    b.end('finished')
    p.spin(.4)
    frames=[h for h in b.inbox['/diagnostics/module_health'] if h.module_id=='move_base']
    pid=frames[-1].process_id
    for h in frames:
        ev = dict(zip(h.evidence_keys,h.evidence_values))
        p.record('health',pid=h.process_id,seq=h.snapshot_sequence,mono_ns=h.published_monotonic_ns,
                 phase=h.work_phase,health=h.health,completed=h.work_completed_sequence,
                 result=ev.get('completed_phase/CONTROL_CYCLE/request_result'),
                 issues=[[i.code_namespace,i.code,i.active,i.detected_monotonic_ns] for i in h.issues])
    beats=[h for h in b.inbox['/monitor/heartbeat'] if h.process_id==pid]
    for beat in beats:
        p.record('heartbeat',pid=beat.process_id,name=beat.node_name,seq=beat.sequence,
                 time_ns=beat.timestamp,status=beat.status,received_ns=receipt[pid,beat.sequence])
    active = [h.published_monotonic_ns for h in frames if any(i.active and i.code=='9' for i in h.issues)]
    assert len(beats)>=4
    assert any(min(active)<=receipt[pid,x.sequence]<=max(active) for x in beats)
    assert frames[-1].health=='OK'
    assert any(i.active and i.code=='9' and i.code_namespace=='MB' for h in frames for i in h.issues)
    assert any(not i.active and i.code=='9' and i.code_namespace=='MB' for h in frames for i in h.issues)


if __name__=='__main__':
    try:
        capture()
    finally:
        p.finish()
    (Path(__file__).parent/'health.json').write_text(json.dumps(p.rows,ensure_ascii=False,indent=2)+'\n')
