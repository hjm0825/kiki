"""S08 全量验收的纯内存样例。只构造报告和关闭记录，禁止读取实录或写入证据。"""
from copy import deepcopy
import unittest

import acceptance_review as a


def freeze(token,cid):
    def sample(stamp,ms,seq,index,ns):
        return dict(stamp_ms=stamp,observed_ms=ms-50,frame_ms=ms,sequence=seq,monotonic_ns=ns,
                    branch_index=index,point=[5000.,0.,5000.],payload_sha256='同戳可有相同载荷')
    start,end=2_100_000_000,4_100_000_000
    request=dict(ms=1950,due=1950,stamp=1_950_000_000,speed=0.)
    frozen=dict(ms=2000,due=1950,stamp=2_000_000_000,speed=0.)
    claim=dict(request=request,frozen=frozen,cid=cid,token=token,status='resumed',
               request_ns=1_960_000_000,begin_ns=start,end_ns=end,resume=dict(token=token,phase='running'))
    controls=[dict(ms=t,stamp=2_000_000_000 if t==2000 else end+(t-2000)*1_000_000,speed=0.,
                   accepted=t==2000 or t>=2200,brake=1.,sequence=i,
                   reason='control_not_allowed' if 2000<t<2200 else 'accepted',age={})
              for i,t in enumerate(range(2000,3001,50))]
    return dict(receipt=claim,elapsed_ns=end-start,simulation_advance_ms=0,controls=controls,
                before=sample(1950,2000,21,0,1_955_000_000),after=sample(2050,2100,32,3,end+80_000_000),
                at_hold=[sample(2000,2050,23,1,end+20_000_000),sample(2000,2050,27,2,end+30_000_000)],
                received_during_hold=[])


class Fixture:
    def __init__(self):
        self.v=dict(source='关闭来源',ledger='最终账',records={})
        self.ck=dict(source=self.v['source'],sha256={'S/runs/tad-sim/batches.sqlite':self.v['ledger']},records=[])
        self.block=dict(source=self.v['source'],ledger=self.v['ledger'],runs=[],pending=[],waiting=[3820,3821,3822])
        self.parts=dict(recorded=[],deferred=[],unsupported=[],waiting=[],pending=[])
        self.original=dict(source=self.v['source'],category='S08',positions=self.parts)
        self.groups={}
        self.record={}
        self.rows={}
        self.proofs={}
        for first,clause,state in [(3682,'Q26.1','recorded'),(3703,'Q26.2','recorded'),(3715,'Q26.3','recorded'),
                                   (3799,'Q26.8','recorded'),(3820,'Q26.9','waiting'),(3706,'Q26.2','deferred'),
                                   (3727,'Q26.4','unsupported')]:
            self.groups[first]=dict(condition=dict(category='S08',clause=clause,sample=first),slots=[])
            for n in range(first,first+3):
                self.parts[state].append(n)
                self.add(first,n,'original',state)
        self.add(3682,4331,'diagnostic')
        self.add(3715,4349,'retest')
        self.coverage={k:dict(executed=sum(q['kind']==k for q in self.record.values()))
                       for k in ('original','diagnostic','retest')}

    def add(self,first,n,kind,state='recorded'):
        group=self.groups[first]
        cid=a.digest(group['condition'])
        row=self.rows[n]=dict(kind=kind,slot=n,cid=cid,result=None)
        group['slots'].append(row)
        if state=='unsupported':
            row['result']=dict(executed=False,condition=cid,algorithm='不支持',unsupported=True)
        if state!='recorded':
            return
        token=f'{n:032x}'
        self.v['records'][token]=dict(position=n)
        rec=self.record[n]=dict(token=token,slot=n,source='原始来源'+str(n%2),kind=kind)
        self.ck['records'].append(rec)
        trigger=first==3799 and n==3799
        status=dict(platform='通过',algorithm='失败' if trigger else '未触发',triggered=trigger)
        if n==3682:
            status.update(platform='证据不足',algorithm='证据不足',triggered=None)
        proof=self.proofs[n]=dict(rec,first=first,**status)
        self.block['runs'].append(proof)
        row['result']=dict(run_id=token,condition=cid,executed=True,locked=True,audit='verified',
                           last_ms=3000.,frame_count=61,**status)
        if n==3682:
            self.sync(n)
            return
        w=dict(calls=0,sequence_sha256='序列',branch_logs=[dict(calls=0,replans=[],file='模拟')],
               groups=[],intervals_ms={},stopped=[])
        d=dict(waiting=w,stops=[])
        marks={}
        row['result']['review']=dict(frames=marks,triggered=trigger,details=d,issues=[])
        proof.update(stops=[],issues=[],frames=61,timeline='时间线')
        if first==3715:
            d['alternative']=dict(authorized=None,actual_entry=[])
            if n==3716:
                w.update(calls=11,groups=[dict(calls=4,logged=1),dict(calls=12,logged=2)],intervals_ms={'100':10})
                w['branch_logs'][0]['calls']=16
                tail=w['after_frame']=dict(after_calls=5,after_cycles=5,after_sleep=1,cycles=30,observed=11,
                        end_ms=3000,offset=100,stamp=3000,tail_bytes=40,first_line=71,last_line=87,
                        wall_bounds_ns=[101000,101200],errors_sha256='错误原文',tail_sha256='尾部原文')
                proof['after_frame']=dict(proof=a.digest(tail),pairs=30,cut=100,calls=5,observed=11,error_codes=30,
                                          wall_bounds_ns=[100000,100250],first_after_ns=4000,last_after_ns=10000)
        if first==3703 and n==3703:
            # 以 12000 毫秒为清障时刻，停稳链与暂停样例互相独立。
            marks.update(remove=12000,empty_after_remove=12000)
            proof.update(frames=261,clear=dict(low=1000,confirmed=2000,remove=12000),
                         before=dict(ms=11950,box=True),after=dict(ms=12000,box=False),simultaneous=[])
            row['result'].update(last_ms=13000.,frame_count=261)
        if first==3799:
            if trigger:
                marks.update(freeze_due=1950,freeze_request=1950,freeze_frozen=2000,freeze_resumed=2050,
                             stopped=1950,simultaneous_stop_and_wait=1950,**{'wait_stop.0':2050})
                w.update(calls=4,groups=[dict(calls=4,logged=1)],intervals_ms={'50':2,'0':1},
                         stopped=[dict(stop=0,start=1950,first=1950,last=2050,calls=4,branch=None)])
                w['branch_logs'][0]['calls']=4
                d['stops']=[dict(low=950,confirmed=1950,branch=None)]
                proof['stops']=[dict(low_ms=950,confirmed_ms=1950,within_entry=False,
                                     calls=4,first_source=1950,last_source=2050)]
                d['clock_pause']=freeze(token,cid)
            else:
                d['clock_pause']=dict(receipt=dict(status='unreached',token=token,cid=cid))
            proof['pause']=deepcopy(d['clock_pause'])
        proof.update(marks=deepcopy(marks),calls=w['calls'],counts=w['sequence_sha256'],
                     logs=deepcopy(w['branch_logs']),periods=deepcopy(w['intervals_ms']),groups=deepcopy(w['groups']))
        self.sync(n)

    def sync(self,n):
        self.record[n]['result_digest']=self.proofs[n]['result']=a.digest(self.rows[n]['result'])

    def verify(self):
        section=dict(groups=list(self.groups.values()),coverage=self.coverage)
        a.block_coverage(self.v,self.ck,section,self.original,self.block)

class TestS08(unittest.TestCase):
    def test_whole_group_and_independent_clocks(self):
        x=Fixture()
        x.verify()
        # 源戳相同、载荷相同但序号不同的回调不能去重。
        p=x.proofs[3799]['pause']
        p['at_hold'][0]['monotonic_ns']=p['receipt']['begin_ns']+8000
        p['received_during_hold']=[deepcopy(p['at_hold'][0])]
        x.rows[3799]['result']['review']['details']['clock_pause']=deepcopy(p)
        x.sync(3799)
        x.verify()

    def test_entire_slot_coverage_and_partitions(self):
        for name in ('source','ledger','pending','waiting','waiting_to_deferred','unsupported',
                     'extra','stopped','token','kind','result','first','trigger','duplicate'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                x=Fixture()
                if name in ('source','ledger'):
                    x.block[name]='过期'
                elif name=='pending':
                    x.block['pending']=[4349]
                elif name=='waiting':
                    x.block['waiting'].pop()
                elif name=='waiting_to_deferred':
                    x.block['waiting'][0]=3706
                elif name=='unsupported':
                    x.rows[3727]['result']['unsupported']=False
                elif name=='extra':
                    x.block['runs'].append(dict(x.proofs[3704],slot=3706,token='无实录'))
                elif name=='stopped':
                    x.proofs[3682].update(frames=61,calls=0)
                elif name=='duplicate':
                    x.block['runs'].append(deepcopy(x.proofs[3799]))
                elif name=='trigger':
                    x.proofs[3799]['triggered']=False
                else:
                    x.proofs[3716][name]='错误原件'
                x.verify()

    def test_missing_original_diagnostic_or_retest(self):
        for n in (3704,3716,3799,4331,4349):
            with self.subTest(slot=n),self.assertRaisesRegex(ValueError,'缺少关闭记录'):
                x=Fixture()
                x.block['runs'].remove(x.proofs[n])
                x.verify()

    def test_missing_from_both_lists(self):
        x=Fixture()
        x.block['runs'].remove(x.proofs[4349])
        x.groups[3715]['slots'].remove(x.rows[4349])
        with self.assertRaisesRegex(ValueError,'实录全集'):
            x.verify()

    def test_timing_and_receipt_cannot_move_between_slots(self):
        for name in ('remove','entry','origin','stale','frame','marks','groups','calls','absent','unreached'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                x=Fixture()
                if name=='remove':
                    x.proofs[3703]['after']['ms']+=50
                elif name=='entry':
                    x.rows[3716]['result']['review']['details']['alternative']['authorized']=True
                    x.sync(3716)
                elif name=='origin':
                    x.proofs[3716]['source']='关闭来源'
                elif name=='stale':
                    x.proofs[3799]['pause']['controls'][0]['reason']='替换'
                elif name=='frame':
                    x.proofs[3704]['frames']+=1
                elif name=='marks':
                    x.proofs[3799]['marks']['freeze_resumed']+=50
                elif name=='groups':
                    x.proofs[3716]['groups'].reverse()
                elif name=='calls':
                    x.proofs[3716]['calls']+=5
                elif name=='absent':
                    del x.proofs[3799]['pause']
                else:
                    x.proofs[3800]['pause']['controls']=[]
                    x.rows[3800]['result']['review']['details']['clock_pause']=deepcopy(x.proofs[3800]['pause'])
                    x.sync(3800)
                x.verify()

    def test_rehashed_pause_contradictions(self):
        for key in ('token','cid','resumed','duration','advance','early','controls','received','source',
                    'duplicate','clock','point','order','same','speed','missing','frozen','skipped','late'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                x=Fixture()
                p=x.proofs[3799]['pause']
                c=p['receipt']
                if key in ('token','cid'):
                    c[key]='另一任务'
                elif key=='resumed':
                    c['resume']['token']='错配'
                elif key=='duration':
                    c['end_ns']-=1
                    p['elapsed_ns']-=1
                elif key=='advance':
                    p['simulation_advance_ms']=50
                elif key=='early':
                    p['controls'][1]['stamp']=c['end_ns']-1
                elif key=='controls':
                    p['controls'].pop()
                elif key=='received':
                    p['received_during_hold']=deepcopy(p['at_hold'])
                elif key=='source':
                    p['at_hold'][1]['stamp_ms']=2050
                elif key=='duplicate':
                    p['at_hold'][1]['sequence']=p['at_hold'][0]['sequence']
                elif key=='clock':
                    p['at_hold'][0]['monotonic_ns']=c['begin_ns']+1000
                elif key=='point':
                    p['at_hold'][0]['point'][1]=5.
                elif key=='order':
                    p['at_hold'].reverse()
                elif key=='same':
                    p['at_hold'][0]['observed_ms']=1950
                elif key=='speed':
                    c['request']['speed']=.1
                elif key=='missing':
                    p['controls'].pop(0)
                elif key=='skipped':
                    p['at_hold'].pop()
                elif key=='late':
                    p['at_hold'][-1]['monotonic_ns']=p['controls'][1]['stamp']+1
                else:
                    c['frozen']['ms']+=50
                x.rows[3799]['result']['review']['details']['clock_pause']=deepcopy(p)
                x.sync(3799)
                x.verify()

    def test_rehashed_tail_and_reset_contradictions(self):
        for name in ('missing','sleep','calls','offset','clock','threshold','observed','cycles','group','proof','extra'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                x=Fixture()
                b=x.proofs[3716]
                w=x.rows[3716]['result']['review']['details']['waiting']
                q=w['after_frame']
                if name=='missing':
                    del b['after_frame']
                elif name=='extra':
                    x.proofs[3704]['after_frame']=deepcopy(b['after_frame'])
                elif name=='group':
                    w['groups'][1]['logged']=b['groups'][1]['logged']=1
                elif name=='clock':
                    b['after_frame']['first_after_ns']=500
                elif name=='threshold':
                    q['wall_bounds_ns']=[104000,104300]
                elif name=='proof':
                    q['errors_sha256']='另一运行'
                else:
                    field={'sleep':'after_sleep','calls':'after_calls','cycles':'after_cycles'}.get(name,name)
                    q[field]-=1
                if name not in ('proof','missing'):
                    b['after_frame']['proof']=a.digest(q)
                x.sync(3716)
                x.verify()


if __name__=='__main__':
    unittest.main()
