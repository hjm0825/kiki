"""用纯内存的帧、日志和回执测试实际接线。所有数据库、存储和路径由内存替身提供。"""
from collections import Counter
from io import BytesIO, StringIO
from pathlib import PurePosixPath
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from test_wait_source_review import Case, CODE, WAIT, frame_end
from review_index import digest, sha
import block_boundary
import wait_order_trace as recorded
import wait_pause_review as audit


class MemoryPath(PurePosixPath):
    def resolve(self):
        return self

    def exists(self):
        return self.name=='history.db'

    def is_file(self):
        return self.name=='history.db'

    def read_bytes(self):
        if self.name!='progress.jsonl':
            raise AssertionError(self)
        return b''


def run_memory(c,old=False):
    """仅通过伪造的内存对象喂给测试函数。无实际文件、数据库或服务。"""
    token = '1'*32
    path = MemoryPath('/fixture')
    claim = dict(status='unreached',token=token,cid=audit.CID)
    file = path/'glog/test/move_base/move_base_2'
    storage = NS(logs=lambda *_:[file],
                 open_log=lambda *_:StringIO(c.glog.decode()),
                 open_binary=lambda p,k:BytesIO(c.native if k=='native-planning.log' else c.glog))
    sdk = dict(steps=len(c.rows),task_start_ms=50)
    log = dict(bytes=len(c.native),frames=len(c.rows),log_sha256=sha(c.native),
               consumed_sha256=sha(c.native[:c.cut]),final=dict(offset=c.cut),manifest='test')
    seal = dict(token=token,manifest_sha256=log['manifest'],pause=claim)
    frames = []
    floor = 0
    for row in c.rows:
        t = row['ms']
        wire = {name:[r for r,frame,_,_ in records if frame==t] for name,records in c.data.wire.items()}
        floor = max([floor]+[r['sequence'] for items in wire.values() for r in items])
        status = dict(last_sequence=floor,monitor_since_ms={CODE:0,WAIT:0},
                      watched=[CODE,WAIT],unsupported={})
        frames.append(dict(sim_ms=t,sdk_ms=t,monotonic_ns=row['stamp'],speed=0,x=0,y=510,
                           task_start_ms=50 if t>=50 else None,wire_status=status,wire=wire,
                           planning_log_read=log['final'],arrived=t==400,failed=False,
                           control=dict(accepted=False,lease_age={},sequence=0,brake=1,reason='fixture'),
                           representative_business=dict(cid=audit.CID,ms=t)))
    db = NS(execute=lambda _: [(row['ms'],0) for row in c.rows],close=lambda:None)
    run = NS(path=path,run_id=token,manifest=dict(frame_count=len(c.rows)),
             _sample=lambda db,t,ref,keys:(frames[t//50],[]))
    def clock_sample(p):
        side = p.parent.name
        first,second = frame_end(0)-1,frame_end(400)+1
        a,b = c.window['wall_bounds_ns']
        return dict(token=token,slot=4266,stage=path.name,columns=[
                    'mono_ns' if side=='pressure' else 'monotonic_ns','wall_ns'],
                    samples=[[first,first+a-frame_end(400)],[second,second+b-frame_end(400)]])
    with patch.dict(sys.modules,{'recording_storage':storage}), \
         patch.object(recorded,'sqlite3',NS(connect=lambda *_a,**_k:db)), \
         patch.object(block_boundary,'read',clock_sample),patch.object(audit,'read',lambda _p:seal):
        logged,groups,indices = audit.counter_log(run.path)
        if old:
            return recorded.read_monitors(run,indices,50)
        audit.callback_order(c.waits,indices)
        q = dict(branch_logs=logged,calls=len(c.waits),first=c.waits[0],last=c.waits[-1],
                 groups=groups,sequence_sha256=digest(c.waits),
                 intervals_ms=Counter(str(b['stamp_ms']-a['stamp_ms']) for a,b in zip(c.waits,c.waits[1:])))
        result = dict(review=dict(details=dict(waiting=q,clock_pause=dict(receipt=claim)),
                                  frames={},triggered=False),last_ms=400,frame_count=len(c.rows))
        return audit.stream_check(run,path,4266,sdk,log,result)


class TestWiring(unittest.TestCase):
    def test_real_hook_both_checks(self):
        r = run_memory(Case(tail=False))
        self.assertTrue(r['source_time']['ok'])
        self.assertEqual(r['clock_samples'],4)
        self.assertEqual(r['source_time']['publishers']['writer_name'],'move_base')
        self.assertFalse(r['source_time']['publishers']['message_gid_verified'])
        self.assertEqual(set(r['source_time']['round_clock']['monitor_samples']),{'pressure','native-waits'})
        self.assertEqual(r['order']['cycles'],r['source_time']['cycles'])
        self.assertFalse(r['order_basis']['s_checked_cross_topic_order'])

    def test_old_reader_compatible_new_rule_mandatory(self):
        c = Case(tail=False)
        del c.wire(WAIT,1)['q26_observer']
        self.assertEqual(run_memory(c,old=True)[2],c.waits)
        with self.assertRaises(audit.OrderConflict) as ctx:
            run_memory(c)
        self.assertEqual(ctx.exception.facts['source_time']['conflicts'][0]['kind'],'metadata_missing')

    def test_keep_original_cross_conflict_even_with_source_failure(self):
        c = Case(tail=False)
        w,e = c.wire(WAIT,0),c.wire(CODE,2)
        # 模拟按实收顺序 E2,E3,W1,W2，两个通道内部仍正常。
        for key in ('sequence','monotonic_ns'):
            w[key],e[key] = e[key],w[key]
            c.waits[0][key],c.errors[2][key] = w[key],e[key]
        with self.assertRaises(audit.OrderConflict) as ctx:
            run_memory(c)
        facts = ctx.exception.facts
        self.assertFalse(facts['source_time']['ok'])
        self.assertFalse(facts['order']['strict_order'])
        self.assertTrue(facts['order']['per_topic_match'])

    def test_new_clock_conflict_retains_unmodified_original_order(self):
        c=Case(tail=False)
        c.meta(WAIT,0)['take_wall_ns']+=1001
        with self.assertRaises(audit.OrderConflict) as ctx:
            run_memory(c)
        facts = ctx.exception.facts
        self.assertEqual(facts['order']['error_first'],4)
        self.assertEqual(facts['source_time']['conflicts'][0]['kind'],'round_clock')
        self.assertEqual(facts['window'],c.window)

    def test_both_channels_preserve_legacy_triplet_and_identity_checks(self):
        root = MemoryPath('/fixture')
        token='t'
        def sample(p):
            return dict(stage=root.name,slot=1,token=token,
                        columns=['mono_ns' if p.parent.name=='pressure' else 'monotonic_ns','wall_ns'],
                        samples=[[1,1001],[5,1006]])
        details={}
        with patch.object(block_boundary,'read',sample):
            self.assertEqual(block_boundary.bounds(root,token,1,3),(1003,1004,4))
            self.assertEqual(block_boundary.bounds(root,token,1,3,clock_limits=details),(1003,1004,4))
            self.assertEqual(details['pressure']['max_sample_upper_ns'],1001)
            for key in [('wrong',1,3),(token,2,3),(token,1,5)]:
                with self.assertRaises(ValueError):
                    block_boundary.bounds(root,*key,clock_limits={})

    def test_probe_node_cannot_become_real_source(self):
        with self.assertRaises(audit.OrderConflict) as ctx:
            run_memory(Case(tail=False,writer_name='monitor_probe_source'))
        data = ctx.exception.facts['source_time']
        self.assertFalse(data['ok'])
        self.assertEqual(data['conflicts'][0]['kind'],'publisher_identity')

    def test_first_unknown_writer_not_repaired_by_later_discovery(self):
        c = Case(tail=False)
        c.meta(CODE,0)['publishers_at_callback'][0][1] = '_NODE_NAME_UNKNOWN_'
        with self.assertRaises(audit.OrderConflict) as ctx:
            run_memory(c)
        data = ctx.exception.facts['source_time']
        self.assertEqual(data['conflicts'][0]['kind'],'publisher_unknown')
        self.assertEqual(data['publishers']['topics'][CODE]['verified'],6)
        self.assertEqual(ctx.exception.facts['order']['error_first'],4)

    def test_unresolved_retains_timing_details(self):
        c = Case(tail=False)
        c.meta(WAIT,0)['source_timestamp_ns'] = 0
        with self.assertRaises(audit.OrderConflict) as ctx:
            run_memory(c)
        e = dict(slot=4266,result=dict(platform='通过',algorithm='失败',triggered=True))
        r = dict(source='s-q11-fixture',token='test',result_digest='r')
        row = audit.unresolved(e,r,ctx.exception)
        self.assertEqual(row['platform'],'通过')
        self.assertEqual(row['algorithm'],'失败')
        self.assertFalse(row['independent_evidence']['source_time']['ok'])


if __name__=='__main__':
    unittest.main()
