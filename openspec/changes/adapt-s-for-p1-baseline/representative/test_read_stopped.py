"""仅内存替身，禁止真实 SQLite 访问、服务、文件写入。"""
from io import BytesIO,StringIO
import json
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import patch

import read_stopped as stop
import block_boundary
import wait_order_trace
from test_wait_source_integration import MemoryPath
from test_wait_source_review import Case,CODE,WAIT,frame_end,BASE,MONO

TOKEN='a'*32
ROOT=MemoryPath('/s-q11-fixture')


def evidence(case, bad_monitor=False, no_clock=False):
    rows=case.rows
    path=ROOT/'S/runs/tad-sim/runs'/TOKEN
    file=path/'glog/test/move_base/move_base_2'
    storage=NS(logs=lambda *_:[file],open_log=lambda *_:StringIO(case.glog.decode()),
               open_binary=lambda p,k:BytesIO(case.native if k=='native-planning.log' else case.glog))
    frames=[]
    floor=0
    for row in rows:
        t=row['ms']
        wire={key:[r for r,frame,_,_ in v if frame==t] for key,v in case.data.wire.items()}
        floor=max([floor]+[r['sequence'] for stream in wire.values() for r in stream])
        status=dict(last_sequence=floor,monitor_since_ms={CODE:0,WAIT:50 if bad_monitor else 0},
                    watched=[CODE,WAIT],unsupported={})
        frames.append(dict(sim_ms=t,sdk_ms=t,monotonic_ns=row['stamp'],speed=0,x=0,y=510,
                    task_start_ms=50 if t>=50 else None,wire_status=status,wire=wire,
                    planning_log_read=dict(offset=case.cut,transferred=case.cut),arrived=t==400,failed=False,
                    control=dict(accepted=False,lease_age={},sequence=0,brake=1,reason='case'),
                    representative_business=dict(cid=stop.CID,ms=t)))
    def fake_connect(path_arg,*,uri):
        assert uri and path_arg==str((path/'history.db').as_uri())+'?mode=ro&immutable=1'
        def query(sql):
            assert sql=='SELECT t,block FROM frames ORDER BY t'
            return [(r['ms'],0) for r in rows]
        return NS(execute=query,close=lambda:None)
    def clock(p):
        first,last=frame_end(0)-1,frame_end(400)+1
        side=p.parent.name
        if side=='native-waits' and no_clock:
            raise FileNotFoundError('native-waits')
        return dict(token=TOKEN,slot=4266,stage=ROOT.name,
                    columns=['mono_ns' if side=='pressure' else 'monotonic_ns','wall_ns'],
                    samples=[[first,first+BASE-MONO+100],[last,last+BASE-MONO+1000]])
    def sample(db,t,ref,keys):
        assert keys=={'motion','control','wire:'+WAIT,'wire:'+CODE}
        return frames[t//50],[]
    run=NS(path=path,run_id=TOKEN,manifest=dict(frame_count=len(rows)),_sample=sample)
    sdk=dict(steps=len(rows),task_start_ms=50,last_sdk_ms=400)
    seal=dict(pause=dict(token=TOKEN,cid=stop.CID,status='unreached'))
    anchors=[dict(ns=t,wall=(t+BASE-MONO)/1e9) for t in (MONO-10000,MONO-1,frame_end(400)+1)]
    with patch.dict(sys.modules,{'recording_storage':storage}), \
         patch.object(wait_order_trace,'sqlite3',NS(connect=fake_connect)), \
         patch.object(block_boundary,'read',clock):
        doc=stop.diagnose(run,ROOT,4266,seal,sdk,anchors)
    assert doc['diagnostic_only'] and not doc['signed_off'] and not doc['allow_continue'] and doc['unresolved']
    json.dumps(doc,allow_nan=False)
    return doc


def guard(services=(),bad_token=False,late=False,wrong=False):
    log=[dict(event='发车写盘检查',ns=1,ok=True),
         dict(event='开始',ns=2,cid=stop.CID,slot=4266,token=TOKEN,recover=False,rep=2),
         dict(event='回读',ns=3,audit='verified',slot=4266,token='b'*32 if bad_token else TOKEN,
              platform='证据不足',algorithm='通过' if wrong else '证据不足'),
         dict(event='归档对账',ns=4,result=dict(completed=1,warning='等待异常')),
         dict(event='异常',ns=5,error='ValueError 等待异常')]
    if late:
        log.append(dict(event='开始',ns=6,slot=4258,token='b'*32))
    ticket=dict(source='s-q11-older',out=ROOT.name,implementation='fixture',scope=[stop.CID],
                queue=[4266],stage_index=2,preview_only=False)
    docs={'watch.json':dict(ticket=stop.digest(ticket)),'dispatch':ticket,'prepare':ticket,
          'before.json':dict(services=services),'after.json':dict(services=services)}
    with patch.object(MemoryPath,'read_bytes',lambda p:b'\n'.join(json.dumps(r).encode() for r in log)), \
         patch.object(stop,'read',lambda p:docs[p.name]):
        return stop.preflight(ROOT,4266,TOKEN)


class TestReadStopped(unittest.TestCase):
    def test_never_approves(self):
        for tail in (False,True):
            doc=evidence(Case(tail))
            self.assertEqual(doc['gaps'],[])
            self.assertEqual(doc['window']['after_end_waits'],int(tail))
            self.assertEqual(doc['source_time']['cycles'],7)
            self.assertEqual(doc['strict_order']['waits'],4)
            self.assertFalse(doc['source_time']['publishers']['message_gid_verified'])
            self.assertEqual(doc['cycle_evidence'][1]['candidate'][1]['received']['stamp_ms'],100)

    def test_cross_cycle(self):
        c=Case()
        w,e=c.wire(WAIT,0),c.wire(CODE,2)
        for key in ('sequence','monotonic_ns'):
            w[key],e[key]=e[key],w[key]
        doc=evidence(c)
        self.assertFalse(doc['source_time']['ok'])
        self.assertNotIn('strict_order',doc)
        self.assertEqual(doc['order_conflict']['cross_cycle_indices'],[[2,3]])
        self.assertTrue(doc['order_conflict']['per_topic_match'])
        self.assertEqual([e['topic'] for e in doc['order_conflict']['first_block']['events']],[CODE,WAIT])

    def test_count_gap_stays_unmatched(self):
        c=Case()
        c.data.wire[WAIT].pop()
        doc=evidence(c)
        self.assertEqual(doc['source_time']['conflicts'][0]['kind'],'count')
        self.assertEqual(doc['wire_excerpt'][WAIT]['collected'],3)
        self.assertNotIn('order_conflict',doc)
        self.assertNotIn('cycle_evidence',doc)

    def test_source_clock_and_missing_endpoint(self):
        c=Case()
        c.meta(WAIT,0)['source_timestamp_ns']=0
        c.meta(CODE,0)['publishers_at_callback'][0][1]='_NODE_NAME_UNKNOWN_'
        doc=evidence(c)
        self.assertFalse(doc['source_time']['ok'])
        self.assertEqual(doc['strict_order']['error_first'],4)
        self.assertIn('publisher_unknown',{v['kind'] for v in doc['source_time']['conflicts']})

    def test_unread_before_end(self):
        c=Case()
        c.cut=c.native.rfind(b'\n',0,c.cut-1)+1
        doc=evidence(c)
        self.assertEqual(doc['window']['unread_before_end'],1)
        self.assertFalse(doc['source_time']['ok'])
        self.assertNotIn('cycle_evidence',doc)
        self.assertIn('terminal',{x['check'] for x in doc['gaps']})

    def test_missing_monitors_and_side_clock(self):
        for opt in ('bad_monitor','no_clock'):
            doc=evidence(Case(),**{opt:True})
            self.assertNotIn('source_time',doc)
            self.assertTrue(doc['gaps'])
            self.assertEqual(doc['wire_excerpt'][CODE]['complete_scan'],opt=='no_clock')

    def test_pause_stamp_is_not_callback_time(self):
        ms=10**6
        due=1050
        rows=[dict(ms=t,speed=.1 if not t else 0,x=160,y=510,
                   stamp=MONO+(t+2000*(t>due))*ms,due=due if t>=due else None,
                   accepted=False,sequence=0,brake=1,reason='fixture',
                   age=dict(wall_only_expired=False,confirming_renewal=False)) for t in range(0,1501,50)]
        t0=rows[due//50]['stamp']
        frozen=dict(ms=due,due=due,speed=0,stamp=t0)
        claim=dict(status='resumed',token=TOKEN,cid=stop.CID,resume=dict(phase='running',token=TOKEN),
                   request=frozen,frozen=frozen,request_ns=t0,begin_ns=t0+1,end_ns=t0+2000*ms+1)
        waits=[dict(stamp_ms=due,monotonic_ns=t) for t in [t0-1,t0+2000*ms+2]]
        data=stop.pause_details(rows,waits,[],claim,TOKEN,Case().lines,(BASE-MONO,BASE-MONO+100),
                                rows[-1]['stamp'])
        self.assertEqual(data['held'],dict(before=1,during=0,after=1))
        self.assertEqual(data['anchors']['freeze_resumed'],1100)
        claim['end_ns']+=50*ms
        with self.assertRaises(ValueError):
            stop.pause_details(rows,waits,[],claim,TOKEN,Case().lines,(BASE-MONO,BASE-MONO+100),
                               rows[-1]['stamp'])

    def test_disjoint_control_logs(self):
        c=Case()
        c.glog=c.glog.replace(b'error_code:0',b'error_code:1',1)
        doc=evidence(c)
        self.assertNotIn('window',doc)
        self.assertIn('两份原始日志',doc['gaps'][-1]['reason'])
        self.assertEqual(doc['publisher_context']['topics'][WAIT]['verified'],4)

    def test_preflight(self):
        self.assertEqual(guard()[1]['warning'],'等待异常')
        for key in ('services','bad_token','late','wrong'):
            with self.assertRaises(ValueError):
                guard(**{key:True})

    def test_single_run_identity(self):
        sdk=dict(first_sdk_ms=0,last_sdk_ms=400,steps=9)
        queue=dict(committed=9,received=9,live_frames=9)
        seal=dict(sdk=queue.copy(),diagnostics=dict(received=3,committed=3),
                  token=TOKEN,manifest_sha256='e'*64,pause=dict(token=TOKEN,cid=stop.CID))
        campaign=dict(slot=4266,rep=2,kind='retest',cid=stop.CID,
                      versions=dict(planning='P1.0.0',control='C1.0.0'))
        manifest=dict(campaign=campaign,schema=2,events_complete=True,mode='formal',recording='locked',
                      run_id=TOKEN,formal=dict(condition_sha256=stop.CID,observation_ms=180000),
                      binding=dict(planning=dict(values={'move_base/obs_time':5000.})),
                      step_ms=50,last_ms=400,frame_count=9,event_count=0,write_queue=queue)
        run=NS(manifest=manifest,run_id=TOKEN,sdk_error=None,status='complete')
        def check():
            return stop.identity(run,campaign['slot'],TOKEN,'e'*64,seal,sdk,dict(rep=campaign['rep']))
        check()
        campaign.update(slot=4258,rep=1,kind='diagnostic')
        check()
        for case,key,value in [(manifest,'recording','auto'),(seal,'manifest_sha256','a'*64),
                               (seal['sdk'],'received',8),(seal['diagnostics'],'received',4),
                               (campaign,'slot',4265),(campaign,'rep',2)]:
            with patch.dict(case,{key:value}),self.assertRaises(ValueError):
                check()

    def test_snapshot_refuses_side_files_and_busy_locks(self):
        path=ROOT/'S/runs/tad-sim/runs'/TOKEN
        side_files=set()
        retention=NS(active=lambda _:False)
        binary=NS(diagnostics_active=lambda _:False)
        fake={'evidence_blocks':binary,'retention':retention,'recording_storage':NS(STORE='.zstd-v1')}
        st=NS(st_dev=1,st_ino=3,st_size=12,st_mtime_ns=100,st_ctime_ns=100)
        fake_os=NS(path=NS(lexists=lambda p:p.name in side_files))
        def snap():
            return stop.snapshot(ROOT,path,4266,TOKEN)
        with patch.dict(sys.modules,fake),patch.object(stop,'os',fake_os), \
             patch.object(MemoryPath,'glob',lambda p,k:[p/'glog/a/move_base/move_base_2'],create=True), \
             patch.object(MemoryPath,'stat',lambda p:st,create=True), \
             patch.object(MemoryPath,'resolve',lambda p,strict:p), \
             patch.object(MemoryPath,'is_file',lambda p:True):
            self.assertTrue(snap())
            for key in ['history.db-wal','history.db-journal','history.db-shm','.zstd-v1']:
                side_files.add(key)
                with self.assertRaises(ValueError):
                    snap()
                side_files.clear()
            for target,key in [(retention,'active'),(binary,'diagnostics_active')]:
                with patch.object(target,key,return_value=True),self.assertRaises(ValueError):
                    snap()

    def test_readonly_exit(self):
        import io
        args=['read_stopped','--source','s-q11-new','--slot','4266','--token',TOKEN,
              '--manifest-sha256','b'*64]
        for blocked in (False,True):
            with patch.object(sys,'argv',args),patch.object(sys,'stdout',io.StringIO()) as buf, \
                 patch.object(stop,'inspect',return_value=stop.SCOPE,side_effect=ValueError('缺件') if blocked else None):
                self.assertEqual(stop.main(),2 if blocked else 1)
                self.assertFalse(json.loads(buf.getvalue())['allow_continue'])


if __name__=='__main__':
    unittest.main()
