"""No run is created. Treat receipt, measured status and requested command independently."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from product.archive import FinalCatalog, observation, refusal_proof


ID='a'*32


class ArchiveBinding(TestCase):
    def test_presence_of_stopped_does_not_suppress_positive_throttle(self):
        ctx=dict(task=ID,ego='Ego_001')
        receipt=dict(stopped=True,accepted=True,header=dict(context=ctx,instance=ID,source='c1',stamp_ms=50))
        frame=dict(sim_ms=50,x=1,y=2,speed=0,control=dict(source_ms=0,brake=1,throttle=0),
             p2=dict(case_id='case',context=ctx,control=dict(throttle=.072,brake=0,receipt=receipt)))
        run=SimpleNamespace(run_id=ID,at=lambda ms:dict(frame=frame),
                            manifest=dict(snapshot=dict(p2_product=dict(ego='Ego_001'))))
        item=dict(run_id=ID,at_ms=50,case_id='case')
        focus=observation(run,item)
        self.assertEqual((focus['speed'],focus['receipt']['stopped'],focus['command']['throttle'],
                          focus['applied']['brake']),(0,True,.072,1))
        self.assertTrue(focus['receipt_bound'])
        receipt['header']['instance']='c'*32
        self.assertFalse(observation(run,item)['receipt_bound'])

    def test_refusal_requires_request_identity_hash_and_exact_replay_tick(self):
        with TemporaryDirectory() as folder:
            case=dict(slot=3,cid='cid',case_sha256='case')
            manifest=dict(run_id=ID,condition=case,last_ms=100,frame_count=3)
            run=SimpleNamespace(run_id=ID,path=Path(folder),manifest=manifest)
            item=dict(run_id=ID,slot=3,condition_hash='cid',evidence=dict(archive={}))
            command=dict(id='cmd',op='request',source_ms=50,closure_id=ID+'/epoch/id')
            reply=dict(id='cmd',op='request',source_ms=100,status='rejected',reason='unreachable')
            rec=dict(id='ref',source_ms=100,status='rejected',reason='unreachable',
                     evidence=dict(command=command,response=reply))
            trigger=dict(case,verified_frames=3,last_ms=100,rejected=['ref'],receipts=[rec])
            def load(data,bind=True):
                blob=json.dumps(data).encode()
                (run.path/'trigger.json').write_bytes(blob)
                if bind:
                    item['evidence']['archive']['trigger.json']=hashlib.sha256(blob).hexdigest()
                return refusal_proof(run,item)
            self.assertEqual(load(trigger)['rejections'][0]['source_ms'],100)
            for parent,key,value in [(trigger,'slot',4),(trigger,'rejected',[]),
                    (trigger,'receipts',[rec,rec]),(rec,'source_ms',35),(rec,'source_ms',150),
                    (command,'id','other'),(command,'closure_id','other/id'),(command,'source_ms',150),
                    (reply,'op','wrong'),(reply,'source_ms',50),(reply,'status','applied')]:
                with self.subTest(field=key):
                    old=parent[key]
                    parent[key]=value
                    bad=load(trigger)
                    self.assertEqual(bad['rejections'],[])
                    self.assertIn('receipt_issue',bad)
                    parent[key]=old
            self.assertIn('receipt_issue',load(trigger,False))
            self.assertNotIn('rejections',item)

    def test_visible_index_requires_matching_run_complete_frames_and_exact_menu(self):
        from product.verify import marker_evidence
        base=dict(run_id=ID,frame_count=4,last_ms=150,deceleration=dict(status='event',sim_ms=100))
        data=dict(run_id=ID,frames=4,trace=[],markers=[dict(sim_ms=100,name='事件 A'),
                  dict(sim_ms=50,name='事件 B'),dict(sim_ms=100,name='事件 C')])
        shown=dict(run=ID,frames=4,trace=0,options=[[50,'0.05 s 事件 B'],[100,'0.10 s 事件 A、事件 C、首次减速']])
        proof=marker_evidence(ID,base,data,shown)
        self.assertEqual((proof['frames'],proof['markers'],proof['options']),(4,3,2))
        self.assertEqual(len(data['markers']),3)
        for changed in (dict(run='f'*32),dict(frames=3),dict(trace=1),dict(options=[]),
                        dict(options=shown['options'][::-1]),
                        dict(options=[shown['options'][0],[100,'0.10 s 事件 A、首次减速']])):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                marker_evidence(ID,base,data,dict(shown,**changed))
        for changed in (dict(run_id='f'*32),dict(frames=1),dict(markers=[dict(sim_ms=200,name='超范围')])):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                marker_evidence(ID,base,dict(data,**changed),shown)

    def test_sealed_index_is_not_reused_after_file_replacement(self):
        from unittest.mock import patch
        with TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            path=root/'evidence'
            path.write_bytes(b'11111')
            run=SimpleNamespace(listing=lambda:dict(run_id=ID))
            view=FinalCatalog(SimpleNamespace(state=root,freeze={},get=lambda ident:run),[])
            paths=[(path,False)]
            view.items=(({},None),)
            view.scopes={ID:(paths,view.signature(paths))}
            with patch('product.channels.indexed',return_value=({},dict(run_id=ID))) as scan:
                self.assertEqual(view.replay_index(ID),view.replay_index(ID))
                self.assertEqual(scan.call_count,1)
                path.write_bytes(b'22222')
                with self.assertRaises(ValueError):
                    view.replay_index(ID)
                self.assertIsNone(view.items)

    def test_index_does_not_publish_a_gap_or_reconstruct_a_missing_motion_sample(self):
        from product.channels import IndexScan
        run=SimpleNamespace(run_id=ID,status='complete',manifest={
            'step_ms':50,'snapshot':{'p2_product':{'slot':1,'case_id':'x'}}})
        reader=IndexScan(run)
        run._sample=lambda *args:(None,{'motion':'truncated'})
        with self.assertRaises(ValueError):
            reader._sample(None,0,1,{'motion','plan'})
        run._sample=lambda *args:({'sim_ms':50,'p2':{'case_id':'x','context':{'task':ID}}},{})
        with self.assertRaises(ValueError):
            reader._sample(None,50,2,{'motion','plan'})
        reader.reducing=True
        with self.assertRaises(ValueError):
            reader._sample(None,50,2,{'motion','plan'})
        run.status='recording'
        with self.assertRaises(ValueError):
            IndexScan(run)

    def test_replaced_tree_cannot_use_prior_entry(self):
        with TemporaryDirectory() as folder:
            state=Path(folder).resolve()
            for op in ('rename','edit','symlink'):
                with self.subTest(op=op):
                    path=state/op
                    path.write_bytes(b'first')
                    view=FinalCatalog(SimpleNamespace(state=state,freeze={}),[])
                    paths=[(path,False)]
                    view.fingerprint=(paths,view.signature(paths))
                    view.items=(({},None),)
                    self.assertEqual(len(list(view.rows())),1)
                    if op=='edit':
                        path.write_bytes(b'other')
                    else:
                        path.rename(state/(op+'-previous'))
                        if op=='rename':
                            path.write_bytes(b'first')
                        else:
                            path.symlink_to(state/(op+'-previous'))
                    with self.assertRaises(ValueError):
                        list(view.rows())
                    self.assertIsNone(view.items)
                    with self.assertRaises(ValueError):
                        view.get(ID)
