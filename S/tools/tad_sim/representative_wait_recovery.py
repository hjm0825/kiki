"""仅接受经独立复核的 S08 现场，保留原判，在新副本关联一次补测。"""
import json

from formal import BATCH, digest, require
from release_store import digest_file
from representative import ROOT, EVIDENCE, read
from representative_guard import events, usage


class WaitStop:
    HOLDS=()

    def inputs(self,out):
        from probes.representative_post import receipt
        require(out==ROOT/'runs'/self.SOURCE,'等待复算停派来源不符')
        ticket,log=read(out/'prepare'),events(out)
        starts=[(e['slot'],e['token']) for e in log if e['event']=='开始']
        holds=[e for e in log if e['event']=='写盘超限待复核']
        require(digest(ticket)==self.TICKET==read(out/'watch.json')['ticket'] and ticket==read(out/'dispatch')
                and ticket['source']==self.PREVIOUS and ticket['out']==self.SOURCE and ticket['stage_index']==2
                and digest(log)==self.LOG and tuple(n for n,_ in starts)==self.ORDER and starts[-1]==(self.SLOT,self.TOKEN)
                and tuple(map(digest,holds))==self.HOLDS,'等待复算停派票据、顺序或复核次数错配')
        if holds:
            from probes.representative_writer import audit, pinned
            pinned(out/'S',ticket)
            audit(ticket,log)
            for held in holds:
                result,=[r for r in log if r['event']=='写盘原地复核' and r['nonce']==held['nonce']]
                require(not result['stop'] and result['response']==read(out/f"writer-{held['nonce']}.json"),
                        '等待复算前写盘原地复核回执不符')
        paths=['progress.jsonl','prepare','dispatch','before.json','after.json','watch.json',
               'deployment.json','pause-request.json','pause','S/runs/tad-sim/batches.sqlite',
               'audit.log','post.log','native.log','pressure.log']
        paths.extend(self.EXTRA_INPUTS)
        paths.extend(f"writer-{h['nonce']}.json" for h in holds)
        paths.extend(f'S/runs/tad-sim/runs/{self.TOKEN}/{name}' for name in (
            'history.db','formal-finished.json','module-readback.json','map-readback.json','sdk-execution.json'))
        for n,token in starts:
            paths.extend([f'pressure/{n}-{token}.json',f'native-waits/{n}-{token}.json',
                          f'S/runs/tad-sim/runs/{token}/manifest.json'])
            if n!=self.SLOT:
                paths.extend([f'verified/position-{n}.json',f'verified/replay-{n}.json',
                              f'timing/{n}.ready',f'timing/{n}.json'])
                require(receipt(out,EVIDENCE,ticket,n,token)==read(out/f'timing/{n}.ready'),'前车凭证不符')
        require(len(paths)==len(set(paths))==self.FILES and all((out/p).resolve(strict=True)==out/p for p in paths)
                and digest({p:digest_file(out/p) for p in paths})==self.INPUTS
                and read(out/'before.json')==read(out/'after.json')==read(out.parent/self.PREVIOUS/'after.json')
                and not read(out/'after.json')['services'],'等待复算停派原件或关闭状态变化')
        return ticket


    def group(self):
        return [(3681+i,'original',i,0,i!=1) for i in range(1,4)]

    def slots(self,db,*,projected):
        rows=db.execute("""SELECT slot,kind,rep,side,result IS NULL FROM slots
                           WHERE batch=? AND cid=? ORDER BY slot""",(BATCH,self.CID))
        group=self.group()
        expected=[]
        for rep,(parent,child) in enumerate(self.LINKS,1):
            if child==self.RETRY and not projected:
                continue
            expected.append((parent,child,parent,child))
            group.append((child,'retest',rep,0,child==self.RETRY))
        links=db.execute("""SELECT r.original,r.slot,f.original,f.retry FROM retests r
                            JOIN slots s ON s.slot=r.slot LEFT JOIN formal_repairs f ON f.retry=r.slot
                            WHERE s.cid=? ORDER BY r.slot""",(self.CID,))
        require(list(map(tuple,rows))==sorted(group) and list(map(tuple,links))==expected,
                'S08 原始和补测位置或关联不符')


    def stopped(self,db):
        self.slots(db,projected=False)
        row,=db.execute("""SELECT s.result,a.id,a.result attempt FROM slots s JOIN attempts a ON s.slot=a.slot
                          WHERE s.batch=? AND s.cid=? AND s.slot=?""",(BATCH,self.CID,self.SLOT))
        result=json.loads(row['result'])
        require(row['result']==row['attempt'] and row['id']==result['run_id']==self.TOKEN
                and digest(result)==self.RESULT and result['audit']=='verified' and result['locked']
                and result['executed'] and result['platform']==result['algorithm']=='证据不足'
                and result['halt'].rstrip().endswith(self.WARNING)
                and result['frame_count']==self.FRAMES and result['last_ms']==(self.FRAMES-1)*50
                and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),
                '等待复算停派原判、运行号或台账变化')
        return result


    def verify_review(self,review,proof):
        require(digest(proof)==self.POSITION and digest(dict(review,retry_slot=self.RETRY))==self.REPAIR
                and 'retry_slot' not in review and proof['source']==self.SOURCE and proof['original']==self.TOKEN
                and proof['slot']==self.SLOT and proof['kind']==self.KIND and proof['result_sha256']==self.RESULT
                and proof['safety']==review['safety']==self.SAFETY and proof['trace']==review['trace']==self.TRACE
                and proof['wait_frames']==self.POINTS and not proof['control_rejections']
                and review['original_digest']==self.POSITION,f'{self.SLOT} 等待复核或补测依据不符')


    def verified(self):
        from probes.formal_delivery import verify_probes
        from probes.representative_post import receipt
        from recording_storage import _targets
        out=ROOT/'runs'/self.SOURCE
        ticket=self.inputs(out)
        files,links=_targets(out/'S/runs/tad-sim/runs'/self.TOKEN)
        require(digest([{n:digest_file(file) for n,file in files.items()},links])==self.RAW,f'{self.SLOT} 未压缩原件或链接变化')
        proofs={EVIDENCE/f'wait-count-{self.SLOT}.json':self.TRACE,EVIDENCE/f'safety-{self.SLOT}.json':self.SAFETY,
                EVIDENCE/f'repair-{self.SLOT}.json':self.REPAIR,EVIDENCE/f'position-{self.SLOT}.json':self.POSITION,
                out/f'verified/position-{self.SLOT}.json':self.POSITION,out/f'verified/seal-{self.SLOT}.json':self.SEAL,
                out/f'timing/{self.SLOT}.ready':self.READY}
        require(all(p.resolve(strict=True)==p and digest(read(p))==v for p,v in proofs.items())
                and read(out/f'timing/{self.SLOT}.ready')==receipt(out,EVIDENCE,ticket,self.SLOT,self.TOKEN),
                f'{self.SLOT} 补封、独立复核、时序、日志或原生回放变化')
        review=read(EVIDENCE/f'repair-{self.SLOT}.json')
        require(review.pop('retry_slot')==self.RETRY,f'{self.SLOT} 补测编号不符')
        verify_probes(review,read(EVIDENCE/f'position-{self.SLOT}.json'))
        return review


    def elapsed(self,log,receipt,pause,boot):
        start,end,audit,stop=log[-4:]
        begin=receipt['begin']
        require([v['event'] for v in log[-4:]]==['开始','回读','归档对账','异常']
                and start['slot']==end['slot']==self.SLOT and start['token']==end['token']==self.TOKEN
                and end['audit']=='verified' and audit['result']['completed']==1
                and self.WARNING in audit['result']['warning'] and self.WARNING in stop['error']
                and start['ns']<end['ns']<audit['ns']<pause['ns']<stop['ns']<begin['ns']<receipt['end_ns']
                and begin['boot']==boot['id'] and begin['token']==self.TOKEN and begin['raw']==self.RAW
                and receipt['head']==self.HEAD and receipt['inputs']==self.INPUTS,f'{self.SLOT} 停派和补封顺序不符')
        extra=receipt['end_ns']-begin['ns']
        require(audit['ns']-start['ns']==self.ACTIVE_NS and extra==self.EXTRA_NS
                and abs((receipt['wall']-begin['wall'])*1e9-extra)<1e7,
                f'{self.SLOT} 采集或补封实际用时不符')
        return extra


    def account(self,out,ticket,chain,log,*,closing):
        from representative_budget import reconcile_budget
        from probes.representative_run import verify_review_order
        require(out==ROOT/'runs'/self.SOURCE and digest(ticket)==self.TICKET and digest(log)==self.LOG,f'{self.SLOT} 停派来源错配')
        self.verified()
        supplement=read(out/f'verified/seal-{self.SLOT}.json')
        reconcile_budget(chain,ticket,log,closing=closing,supplement=supplement)
        verify_review_order(out,ticket,log[:-4],EVIDENCE)
        require(usage(log[:-4],ticket['used_ns'])==self.BEFORE_NS
                and supplement['begin']==read(out/f'verified/seal-start-{self.SLOT}.json'),f'{self.SLOT} 前车或补封用时错配')
        extra=self.elapsed(log,supplement,read(out/'pause-request.json'),ticket['boot'])
        return self.BEFORE_NS+self.ACTIVE_NS+extra,dict(source=self.SOURCE,slot=self.SLOT,original=self.TOKEN,retry=self.RETRY,
            active_ns=self.ACTIVE_NS,supplement_ns=extra,seal=self.SEAL,raw=self.RAW,inputs=self.INPUTS,position=self.POSITION,
            trace=self.TRACE,safety=self.SAFETY,repair=self.REPAIR)


    def project(self,db):
        from campaign import Ledger
        from ego_config import encode
        from representative_motion_recovery import check_destination
        check_destination(db,self.SOURCE)
        self.stopped(db)
        review=self.verified()
        target=Ledger._repair_formal(db,self.SLOT,self.TOKEN,encode(review))
        self.slots(db,projected=True)
        require(target==self.RETRY==Ledger._repair_target(db,BATCH),f'{self.SLOT} 补测未获唯一优先位置')


    def check_queue(self,ticket,after,starts,count):
        first=self.SLOT==3682
        rest=ticket['queue'][1:-1] if first else ticket['queue'][1:]
        require(count==self.RECORDS and tuple(starts)==self.ORDER and starts[self.SLOT]==self.TOKEN
                and ticket['stage_index']==after['stage_index']==2 and ticket['queue'][0]==(3682 if first else 4245)
                and (ticket['queue'][-1]==4242 if first else ticket.get('wait_retry')==4245)
                and after['next']==after['full_plan_next']==self.RETRY and not after['new_rechecks']
                and after['queue']==[self.RETRY,*rest]
                and after['queue'][1]==3683 and len(after['pending_originals'])==len(after['available_originals'])==35,
                '等待复核补测、末次 S07 诊断或第三段队列不符')


class Reset(WaitStop):
    SLOT=3682
    RETRY=4245
    LINKS=((3682,4245),)
    FILES=29
    EXTRA_INPUTS=()
    RECORDS=513
    FRAMES=3647
    WARNING='原始等待参数、计数值或余量'
    KIND='wait_count_review'
    REASON='3682 等待计数复算未按控制成功分段。保留原判，下一副本优先关联复测'
    NOTE='修复等待复算后重读，计数按控制日志划段。保留原判，旁证不转为有效实测。'
    REMEDY=('补齐 3682 的归档和独立核验。改按控制成功的日志划分等待计数，'
            '每段由参数、分支、日志和逐条消息复核。保留原判，'
            '新副本下按相同条件独立补测一次。')
    SOURCE = 's-q11-lbh8_hsj'
    PREVIOUS = 's-q11-3r0z3o8q'
    TOKEN = '017ca5fec8db488397692c66f8e5e5dd'
    CID = '9fadd11956f5436aa21b7c61d1871ef320b9f22fab558c361983714771979a55'
    RESULT = '5463a5ce2175e5bcc02e8739fdaa02a73cae12725581912c3603e6c46719e26f'
    TICKET = '724fc494158d8833fa6f4eedea6468a81bf33f663fa975fe9513e50d76ecfe12'
    LOG = '898300922f183ee48be93705fb9a358ae32e46f1496611501c9d7af390cba099'
    INPUTS = 'ca98c2b07c516ca71178cc9395585a6b14209ba232df4221dedfb3fad52491be'
    RAW = '42a36e1fdb96063e908aa440a3d48ec885a857d5ac62fddf992fc1d75f21d297'
    HEAD = 'dd02d159c59a7d98e68b50599c31f7d573774b319de5300ec1def59b76c3d541'
    ORDER = (4242,3682)
    BEFORE_NS = 76097632327159
    ACTIVE_NS = 208452258898
    POINTS = dict(before_motion=2600, first_cargo=34400, second=40300, mismatch=41000, received=41050,
                  quiet_rejected=85500, brake_accepted=85650, third=85750, first_creep=116800,
                  first_brake=116900, fourth=116950, drive=156000, peak=156150, stop=156200,
                  fifth=156250, confirmed=157200, final_count=182250)
    EXTRA_NS = 9624381952
    SEAL = '3e381b0aaaea513bbd8e53ba195e6ec43a00b659d9d3b7730476bd6e94782630'
    TRACE = '61374deb84c5f0379085b327c634925e3bfe6b5892d34e79d7c0c752cdc96928'
    SAFETY = '3addc1988d4e67f6717fd536ba9480acf5a4bf07a941a2a33454bb4bb0df753a'
    POSITION = '22d57aaf3678a3eb1abb670ffc314f27ba53d4318087705a4ebfa14151778db0'
    READY = '5c8f3cfd47474ab60c670055cd9fc7000ed0b1dd56b1bc7da976e9f7802e8840'
    REPAIR = 'e70182345f158d1e2bc258651c8c676ed47117d84383d5feec250d0a88bf193a'

    def verify_counts(self,data,wait,groups):
        require(wait['calls']==1290
                and wait['sequence_sha256']=='7df14546e39e07b249bfe2b0582abc67942ede2e998a03490a06d8354225adcc'
                and [g['calls'] for g in groups]==[2,422,256,349,261]
                and [g['reset']['line'] for g in groups]==[179,7309,15876,21086,28175]
                and [g['first_ms'] for g in groups]==[2600,40300,85750,116950,156250]
                and sum(g['logged'] for g in groups)==132 and wait['intervals_ms']['0']==5
                and data['frames']['observed_objects']==34400 and data['frames']['resume']==156150,
                '等待计数、控制重置、同戳回调或再动与原件不符')


class Tail(WaitStop):
    SLOT=4246
    RETRY=4247
    LINKS=(*Reset.LINKS,(4245,4246),(4246,4247))
    FILES=30
    EXTRA_INPUTS=('S/runs/tad-sim/incident-4245.json',)
    RECORDS=515
    FRAMES=3648
    WARNING='等待分支缺少对应消息'
    KIND='wait_boundary_review'
    SOURCE='s-q11-dpi40csk'
    PREVIOUS=Reset.SOURCE
    TOKEN='bc7282eaf8ea44ea94f7cbdbc81aaea8'
    CID=Reset.CID
    ORDER=(4245,4246)
    RESULT = '02393ffce0be45236a246e486807489998d3f765d429df9062651c302fd47dc8'
    TICKET = 'a32d807cf9d01e420d2d345918f0318ced3eddb76e7f458b24f626e0ae5804ef'
    LOG = '7b4213c69a923b5083188448a9649cec062f682b75458c97a62594808db0d140'
    INPUTS = 'd254cc66d04c4d842a747603e52b934170478dab81c8556e617cd324005970cb'
    RAW = 'c61bef71de49d18df4b0ddc5db9482b6536312ae143ce7569fbfc139c7585dec'
    HEAD = '5fc3bfce9fe71bd95c73339789b97593605c559dce6f7389be57173728bbfa3b'
    BEFORE_NS = 76538020280834
    ACTIVE_NS = 247318593467
    TRACE = '55afe8bb22af664ed12c2ba1fe613292bca17ce1795627aafc395cef13db759b'
    EXTRA_NS = 9671151973
    SEAL = 'fd9b257fb13689bbc4af58b153c4dea6d1ff95ce5f26125ea160b5bcf9d6d292'
    SAFETY = 'f2c7cf7a58d66eafd37f2f26605333a1a2b9d0e8e5e5027bcb63dd311d941bfa'
    POSITION = '73054f2aeb17de54732639b2aa2c6caeef6d5c769c8b1356bfc1f61f215b1359'
    READY = '9caf8b95a25ff0be2a0859d97c11f39c84ac3d20cebe0db4d187630024737bde'
    REPAIR = '5eed952ffd2225d8c76c28fa2925b34620092f800825ef78ee5d4044892e40d1'
    REASON='4246 末帧后追加了等待日志。保留原判，下一副本优先关联复测'
    NOTE='按末帧实际读取的字节边界和同机时钟核对。收尾日志单列，不回填，旁证不替代原判。'
    REMEDY=('已独立核实 4246 的实收消息及收尾日志。末帧后 18 次分支不计入实收或仿真等待。'
            '保留 3682、4245 和 4246 的原判，只在新库中另建一次同条件补测。')
    POINTS=dict(first_observation=34150,brake=39700,low=40000,first_wait=40100,stopped=41000,
                threshold=51000,stale=75450,drive=77000,low_peak=77050,hold=77100,
                reset_wait=77150,recovered=77250,last_wait=182250,last_receive=182300,cut=182350)

    def verify_counts(self,data,wait,groups):
        tail=wait['after_frame']
        require(wait['calls']==1401 and tail['after_calls']==18 and tail['after_sleep']==1
                and tail['cycles']==1776 and tail['after_cycles']==18 and tail['offset']==5342811
                and tail['tail_bytes']==60287 and tail['first_line']==35615 and tail['last_line']==35958
                and tail['tail_sha256']=='4feab4dfbc5e81a492218d80626f290cac5eeadacd3c2b25f9f3a5d9d37082e4'
                and wait['sequence_sha256']=='fd9f74782efc06e19644257f04f4817aeca2ffcbe456b3e720f3791c2c84c560'
                and [g['calls'] for g in groups]==[350,1069] and wait['intervals_ms']['0']==4
                and data['frames']['stopped']==41000 and 'resume' not in data['frames'],
                '末帧读取边界、日志、实收等待或实际停稳不符')


class Missing(WaitStop):
    """4249 的日志周期在末帧内，锁定流缺回调。不得套用末帧后分支。"""
    SLOT=4249
    RETRY=4255
    LINKS=(*Tail.LINKS,(SLOT,RETRY))
    SOURCE='s-q11-ja4qo03i'
    PREVIOUS='s-q11-anhsm4p0'
    TOKEN='1a226277811b41519c00a7a124cc0b36'
    CID=Reset.CID
    ORDER=(4248,4249)
    FILES=30
    EXTRA_INPUTS=()
    HOLDS=('9b15b2694687e32ef57657b34c5cd927796d37231cbdbcedff61c9c63f666f47',)
    RECORDS=520
    FRAMES=3647
    KIND='wait_missing_review'
    WARNING='两份原始控制、错误与等待日志不符'
    REASON='4249 末帧已读完整等待日志，回调各缺一次。保留证据不足，下一副本关联补测'
    NOTE=('两份日志相关行逐字一致，最后一组在末帧前已读。错误码和等待消息各少一次，'
          '不能由日志推定已收到，也不能判定未发、丢失或迟到。')
    REMEDY=('单列末帧前日志与锁定窗口内实收，复核逐帧运动、原始报文和安全。原判及七次诊断编号保留。'
            '只在新副本为 4249 关联一次同条件补测，仍执行完整等待回调核验。')
    RESULT='70a747f93cd5cea36b42096212ae5c716236ebfd98814e62b923dbc7092ca643'
    TICKET='0908fdabc463b9eac2234df911bbe9f340f2b41eb06394c839b0ddedc750c369'
    LOG='633e0198a3322ea1a9519fc8c133baf8a81aadafa4b368aef5b8e2e5e3398fb7'
    RAW='a30df5b35528fb2ee71cdd5038066f6b027976c2e3448030ef168f24c675f998'
    HEAD='a455be08cb1fbd00504ee3f94ce0b3f9a359712c4b34f265d11a181bd7026e4f'
    BEFORE_NS=77807248195227
    ACTIVE_NS=242571596583
    INPUTS='254a0b26552d5290f730943aa2e525589c70c6edb27153c9b48727c650890ab3'
    TRACE='fff58ec182fdb31bb70a9d5545416dd735f6d942245617013fb02adc796183ca'
    SEAL='4b4625b38f4cb2823c6140320c7947e7a2a613596ce2942716c5a7b866ffaa25'
    EXTRA_NS=9727427036
    SAFETY='f1c2910722e5a5121d36bfed3fd4ae547d262ca83f910595e1fc0153709dfb8b'
    POSITION='743094d6c5a668f80015ea2157cc1bbd488152c1615536c26c7960a7c1c40a9f'
    READY='648c432f52bdc88146dc429aa4a7dc7df0614dbc2203aab3aee3d50c12292184'
    REPAIR='84b33383af2093a08cd4ed4518e6d0d6435cba24d07ec31b7ce031d96ae1dc3a'
    POINTS=dict(first_observation=34100,low=39850,first_wait=40000,first_receive=40050,
                stopped=40850,last_wait=182200,last_receive=182250,cut=182300)

    def group(self):
        return ([(3681+i,'original',i,0,False) for i in range(1,4)]
                +[(4247+i,'diagnostic',i,0,i>2) for i in range(1,8)])

    def check_queue(self,ticket,after,starts,count):
        queue=ticket['queue']
        require(count==self.RECORDS and tuple(starts)==self.ORDER and starts[self.SLOT]==self.TOKEN
                and ticket['stage_index']==after['stage_index']==2 and ticket['next']==4248
                and queue[-7:]==list(range(4248,4255)) and not after['new_rechecks']
                and after['next']==after['full_plan_next']==self.RETRY
                and after['pending_originals']==after['available_originals']==queue[:-7]
                and len(queue[:-7])==33 and queue[0]==3703
                and after['queue']==[self.RETRY,*queue[:-7],*range(4250,4255)],
                '4249 关联补测、原始和剩余五次诊断顺序不符')

    def verify_counts(self,data,wait,groups):
        require(data['triggered'] is None and not data['business_metrics'] and not wait.get('after_frame')
                and wait['missing_callbacks']==dict(errors=1,waiting=1)
                and (wait['cycles'],wait['errors'],wait['logged'],wait['calls'])==(1801,1800,1424,1423)
                and [g['calls'] for g in groups]==[1424] and wait['offset']==5343787
                and wait['end_ms']==182300 and wait['stamp']==1778857293457
                and wait['last']['sequence']==117322 and wait['last']['monotonic_ns']==1778781371435,
                '4249 双日志、已收消息或末帧边界不符')


class Repeat(Missing):
    """4255 再次缺少一对实收回调。原派发与事后第 340 次容量复核分别核对。"""
    SLOT=4255
    RETRY=4256
    LINKS=(*Missing.LINKS,(SLOT,RETRY))
    SOURCE='s-q11-a_2ivsov'
    PREVIOUS=Missing.SOURCE
    TOKEN='326a203508c842e08be6496cc141c085'
    ORDER=(SLOT,)
    FILES=22
    HOLDS=()
    RECORDS=521
    REASON='4255 的两段等待日志已读，末帧缺少一组实收回调。保留证据不足，下一副本先做关联补测'
    REMEDY=('核对两份日志、两段等待及完整实收前缀，单列末帧缺口。保留 4249、4255 原判和七个诊断位置。'
            '仅在新副本为 4255 关联一次同条件补测，末帧核对当步就绪的回调，保持观察窗和全部配对检查。')
    RESULT='e9ae46981f6459c8cfae98d8e73d12c2f354273435652f114f9434f7223de889'
    TICKET='eeafd4f1ebdddd25a5ce08aa384c11c602476e00e0ec6030861a71eb5b3f1217'
    LOG='fc80b9b92bde67be4703ae2d6563f9cef8a4fffe4e51767fc1c69b4738a6e9a7'
    RAW='0d22ddefd2326fb5a47b00ef8d1afe3a339567bcc9b29236cc9850eebf391f31'
    HEAD='0a3d87b8edc43c7af5bb8a6a3b0ae5c50e7ec1e32269f1fe8c48bfde25e16ba1'
    BEFORE_NS=78059547218846
    ACTIVE_NS=245836965723
    INPUTS='bcb487fe51221136578d21dc436f937886d0c1148e3faf56d717e505358ce88b'
    TRACE='94065eec606b755fa6f0095b96f39e70de0ae2192e4cbf690cd6fc8497d67770'
    SEAL='122f5c48c19e6d85cb42e90645eb66351240d9b2731d42726667b567b518612c'
    EXTRA_NS=10091594164
    SAFETY='853526cc3e4c8fb755335fb8a2b0d1ad99c86e0f35008eb271b5691cfa40f49b'
    POSITION='eb4e147e9f5dd28c7f4852423036a0a715ff15f6d2148cdbe0c252589524958a'
    READY='c66ff49d09c7860e21f0d8c4bea1c87a4d5d7b1d8f2ec409e788f1f1b2587bd3'
    REPAIR='b3a869ed696af53d4454f579b3d4bed90b39d91be3d69ab93ca335525eac1f75'
    CAPACITY_HEAD='29ca1dfb1bcdd570b77f12ec8d89077fb49811657a78b71428c646c1b2c63766'
    CAPACITY_PROOF='9f6f55d416ca64b0c352c1bc2cb2c1b64ec40481b925a9ccbd31d0eaf25d86d5'
    POINTS=dict(first_wait=2600,first_receive=2650,first_observation=34400,low=40150,
                second_wait=40300,stopped=41150,first_stopped_wait=41200,
                last_wait=182200,last_receive=182200,cut=182300)

    def account(self,*args,**kwargs):
        used,proof=super().account(*args,**kwargs)
        proof['forecast_340']=self.CAPACITY_PROOF
        return used,proof

    def check_queue(self,ticket,after,starts,count):
        pending=[n+i for n in (3703,3715,3799,3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
        rest=[*pending,*range(4250,4255)]
        require(count==self.RECORDS and starts=={self.SLOT:self.TOKEN}
                and ticket['stage_index']==after['stage_index']==2
                and ticket['next']==ticket['wait_retry']==self.SLOT and ticket['queue']==[self.SLOT,*rest]
                and after['next']==after['full_plan_next']==self.RETRY and not after['new_rechecks']
                and after['pending_originals']==after['available_originals']==pending
                and after['queue']==[self.RETRY,*rest],
                '4255 关联补测、原始和剩余五次诊断顺序不符')

    def verify_counts(self,data,wait,groups):
        require(data['triggered'] is None and not data['business_metrics'] and not wait.get('after_frame')
                and wait['missing_callbacks']==dict(errors=1,waiting=1)
                and (wait['cycles'],wait['errors'],wait['logged'],wait['calls'])==(1801,1800,1423,1422)
                and [(g['calls'],g['logged']) for g in groups]==[(2,1),(1421,143)]
                and wait['offset']==5378934 and wait['transfer']['transferred']==5378980
                and wait['end_ms']==182300 and wait['stamp']==4036471894267
                and wait['last']['sequence']==117382 and wait['last']['monotonic_ns']==4036383067432
                and wait['last_wait_wall_ns']==1798258553802070000
                and wait['last_count_wall_ns']==1798258553802098000,
                '4255 双日志、分段实收或末帧边界不符')


class Unread(Missing):
    """4252 诊断停派。4256 已补测 4255，本次第 344 车只按原始派发与补封计时。"""
    SLOT=4252
    RETRY=4257
    LINKS=(*Repeat.LINKS,(SLOT,RETRY))
    SOURCE='s-q11-uuxh597u'
    PREVIOUS=Repeat.SOURCE
    TOKEN='4f525e028d1a4e5080ec3fc27d876468'
    ORDER=(4256,4250,4251,SLOT)
    TOKENS=('3e570b7b6f784b6cad4c4e6a25c8b3fb','089907bff07b4eac8e453c504c69b8d3',
            'ff5d0ed2c74c4c10ab72e0d8271de716',TOKEN)
    FILES=43
    HOLDS=()
    RECORDS=525
    FRAMES=3646
    WARNING='附加等待日志与末帧时序不清'
    TICKET='9a408574269434651c76cfbe41f1efba9a22e3a346279bd28cf44f7c14f6d5cb'
    LOG='f527740338c3e64a3ee07dabf5b0aa543cc5e99f2780a388035dd2269043543d'
    HEAD='fd780ae2e0dfccee6bb7fd408baffb0c039f83ec6a36c5d8c1c065815ff3e421'
    BEFORE_NS=79063423705836
    ACTIVE_NS=240740737651
    KIND='wait_unread_review'
    REASON='4252 最后一个等待周期的日志在末帧读取边界外，时间早于末帧结束。保留证据不足，下一副本关联补测'
    NOTE=('两份日志中最后一个周期的三行位于末帧读取边界之外，日志时间早于末帧结束。'
          '该周期的错误码与等待回调均未在锁定流内收到，不能由日志补记，也不能判断未发、丢失或迟到。')
    REMEDY=('核对末帧日志读取位置、零超时收取区间与实收前缀。单列日志时间在末帧结束前、读取边界外的周期，保留原判和七次诊断编号。'
            '仅在新副本为 4252 关联一次同条件补测，维持观察时长和全部配对核验。')
    RESULT='d6b8d3e6cff679605ac79fe1143f9dbabe138334a496537777c71c893739a855'
    RAW='2c72e8285100b3874a61395cbecc87293fba29ffd68e03f20d51979088ce30d9'
    INPUTS='7689eb2887fd957ee25b552e75c6387101df8a7b89f42683e4d412c884f3e0ce'
    POINTS=dict(first_wait=2550,first_receive=2600,first_observation=34450,low=40200,second_wait=40350,stopped=41200,first_stopped_wait=41250,last_wait=182150,last_receive=182200,cut=182250)
    TRACE='3567fb6eb928918175bd840561c36c850ee465dc1e72770f176851e2227cec2e'
    SEAL='e1802c27e02b63dfeb573c252886546e9d6d41da9a604e731043dcf15aa18d0e'
    EXTRA_NS=9452491518
    SAFETY='927a1c41867c94103fde00f6161a49cffe5341278b55b7d40f4d4307b5a80e48'
    POSITION='66e68ee6d75ca45210646a10cdea358f3f19af355af57aa117db47765ac58716'
    READY='cd7aff01dd1ea05ba4e0270582468597cfa50bfaee986cdd8acdf7b08ddddc39'
    REPAIR='49e11112e2587584361f07d0d5ca237106c241adb82806cf327dfbafed241660'

    def group(self):
        return ([(3681+i,'original',i,0,False) for i in range(1,4)]
                +[(4247+i,'diagnostic',i,0,i>5) for i in range(1,8)])

    def check_queue(self,ticket,after,starts,count):
        pending=[n+i for n in (3703,3715,3799,3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
        require(count==self.RECORDS and tuple(starts)==self.ORDER and tuple(starts.values())==self.TOKENS
                and ticket['stage_index']==after['stage_index']==2
                and ticket['next']==ticket['full_plan_next']==ticket['wait_retry']==4256
                and ticket['queue']==[4256,*pending,*range(4250,4255)]
                and after['next']==after['full_plan_next']==self.RETRY and not after['new_rechecks']
                and after['pending_originals']==after['available_originals']==pending
                and after['queue']==[self.RETRY,*pending,4253,4254],
                '4252 补测、前三车、原始和最后两次诊断顺序不符')

    def verify_counts(self,data,wait,groups):
        unread=dict(read_rows=5164,unread_rows=3,cycles=1,waiting=1,first_glog_line=36089,last_glog_line=36091)
        drain=dict(ms=182250.,dispatch_ms=2250.,offset_before=5412358,offset_after=5413222,
                   sequence_before=117371,sequence_after=117379,start_ns=7475908421854,end_ns=7475910657703)
        require(data['triggered'] is None and data['business_metrics']=={} and 'after_frame' not in wait
                and digest(wait.get('missing_callbacks'))==digest(dict(errors=1,waiting=1))
                and digest(wait.get('unread_before_end'))==digest(unread) and digest(wait.get('drain'))==digest(drain)
                and (wait['cycles'],wait['errors'],wait['logged'],wait['calls'])==(1801,1800,1422,1421)
                and [(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(2,1,220),(1420,142,36091)]
                and [(wait[k]['stamp_ms'],wait[k]['frame_ms']) for k in ('first','last')]==[(2550,2600),(182150,182200)]
                and wait['lines']==5167 and wait['last_native_line']==56859 and wait['last_glog_line']==36091
                and wait['offset']==wait['transfer']['transferred']==5413222 and wait['tail_bytes']==9263
                and wait['end_ms']==182250 and wait['stamp']==7475910686121
                and wait['last_wait_wall_ns']==1798261993239984000
                and wait['wall_bounds_ns']==[1798261993241516096,1798261993241530366],
                '4252 末帧未读日志、收取边界、实收回调或原判不符')


class Order(WaitStop):
    """3801 的跨话题收取次序只作独立旁证。原始判定、七次诊断和旧组关联均保留。"""
    SLOT=3801
    RETRY=4265
    LINKS=((SLOT,RETRY),)
    SOURCE='s-q11-q4tdl6zz'
    PREVIOUS=Unread.SOURCE
    CID='b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
    CLEAR='9d818b83783559d14226f58a5729265769446b005e620bf20c0aa8a436274d3e'
    FORK='5c693e264b715ed8afb4d1e0acb383e67cf31c37f9c84c56fae33cf124916826'
    TOKEN='1ae8b041ad4049129d8491907a9adada'
    ORDER=(4257,4253,4254,3703,3704,3705,3715,3716,3717,3799,3800,SLOT)
    TOKENS=('51823930df4f46269daf58c7a2443cd0','d85f6c8a600f4ff280596231b5790dd9',
            '44f6271332ab4e6280be010f93012d4f','9a5e8a5ebdf7479eb1d0b7d606f7c0a2',
            '8829802319e2452fb4352d6ed23142d9','43cd5f8f625e4a07a273e1e9a61b535b',
            '51f870f46a5a4f1abeaf2f8052ce6c10','7a6e157ddcb94c76abd5c42d4ad232ba',
            'd053a53681e74a9b9ddf449fba693b1d','a15d88ae3b27403dae36eaeb4338a4a0',
            'b411734092ef4ca4830171346a55ef59',TOKEN)
    FILES=100
    EXTRA_INPUTS=()
    HOLDS=('b63d7e6c342c8ef040d8a7a38ebbbf3eb45e5a079e3d89e5b9c3af4411db984a',)
    RECORDS=537
    FRAMES=3647
    TICKET='3aa286af2ecc31cbd2536df557f912f40cf1ea26efacf26e50334bc05e1eef4c'
    LOG='1a00dfec8561c950845fc949416e10d50a1b8b00d31cc24e220009315f4813a0'
    HEAD='1a9d875b90149d6887db38240e81a5d0d7d01e8f4cf7f8874a87d80ba85ab2ad'
    BEFORE_NS=81797128394750
    ACTIVE_NS=244945166147
    KIND='wait_order_review'
    WARNING='等待回调早于错误码'
    REASON='3801 等待与错误码回调的收取顺序与原核验假设不符。保留证据不足，下一副本关联补测'
    NOTE=('窗口内两路原文逐项核对，1,444 次等待回调均先于相应错误码回调到达。'
          '跨话题收取顺序不能推断发布先后。末帧后另一次等待只记日志，保留原判。')
    REMEDY=('分话题核对原文、实收序号和到达时钟，按双日志核对控制周期与末帧边界。'
            '保留 3801 原判和 4258–4264 七次诊断。仅在新副本按同一条件优先关联补测一次。')
    RESULT='a1d2b1742e95e648c660290a410d339fdf34ce82a8aae704e2a5bea63d84641f'
    RAW='9e7cb55b57dc15958d14eb889076dbb5683b9db532037d7071c45e0d7fb0622f'
    INPUTS='92db1ef05bc911c358a7db5f50d55cb98f7237ca22eb10e3f1c938a09893044f'
    POINTS=dict(first_observation=34100,low=39850,first_wait=40000,first_receive=40000,stopped=40850,freeze_request=40850,freeze_frozen=40900,freeze_resumed=40950,first_stopped_wait=40900,control_accepted=41150,last_wait=182200,last_receive=182250,cut=182300)
    TRACE='019b6c7f0c9e526a4ad98c2d77957f1fb930a0f58805363e38d5ed3ecc52e2b2'
    SEAL='8efa0bc260d48ae23d5606033794cb25b6af38cb81c10bd85d2f5332b0b2b2df'
    EXTRA_NS=9363250490
    SAFETY='86b5833648a793fc1353c1f2c489ad77eab6b032c11de7de1de555e8a5a47f0b'
    POSITION='8851ea40c00e0f1ef39ff4982cf20fd11245485e2869258ba07e811361e77cb7'
    READY='9a15958991974d714cd260b553fd0ae1dd548dbcbe9b662ba8eed23ade1d2a6a'
    REPAIR='2920771eb2ad659b4eda7a6c43d1aae5cccdfecc00bf7e74b519e2ae8685824a'

    def group(self):
        return ([(3798+i,'original',i,0,False) for i in range(1,4)]
                +[(4257+i,'diagnostic',i,0,True) for i in range(1,8)])

    def slots(self,db,*,projected):
        super().slots(db,projected=projected)
        self.prior_slots(db)

    def prior_slots(self,db):
        # 旧 3682 组的七次诊断、六次关联均已实跑。3703 和 3715 尚未到普通补测登记时点。
        rows=db.execute("""SELECT s.slot,s.kind,s.rep,s.side,s.result IS NULL,r.original,f.original
                           FROM slots s LEFT JOIN retests r ON r.slot=s.slot
                           LEFT JOIN formal_repairs f ON f.retry=s.slot
                           WHERE s.batch=? AND s.cid IN (?,?,?) ORDER BY s.slot""",
                        (BATCH,Unread.CID,self.CLEAR,self.FORK))
        prior=[(n+i,'original',i+1,0,False,None,None) for n in (3682,3703,3715) for i in range(3)]
        prior.extend((4247+i,'diagnostic',i,0,False,None,None) for i in range(1,8))
        prior.extend((n,'retest',rep,0,False,parent,parent) for rep,(parent,n) in enumerate(Unread.LINKS,1))
        require(list(map(tuple,rows))==sorted(prior),'3801 前序诊断、停派补测或普通补测时机不符')
        conditions=(Unread.CID,)*3+(self.CLEAR,)*3+(self.FORK,)*3+(self.CID,)*2
        for n,token,cid in zip(self.ORDER[:-1],self.TOKENS[:-1],conditions):
            match=db.execute("""SELECT s.result FROM slots s JOIN attempts a ON a.slot=s.slot
                              WHERE s.batch=? AND s.cid=? AND s.slot=? AND a.id=? AND a.result=s.result""",
                             (BATCH,cid,n,token)).fetchone()
            value=json.loads(match[0]) if match else {}
            require(value.get('run_id')==token and value.get('condition')==cid
                    and value['executed'] and value['locked'] and value['audit']=='verified'
                    and value['platform']=='通过' and not value.get('halt')
                    and value['algorithm']==('未触发' if cid in (self.CLEAR,self.FORK) else '失败'),
                    f'{n} 旧组补测、诊断或前车实录身份与原判不符')

    def check_queue(self,ticket,after,starts,count):
        pending=[n+i for n in (3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
        prior=[*self.ORDER[3:],*pending]
        require(count==self.RECORDS and tuple(starts)==self.ORDER and tuple(starts.values())==self.TOKENS
                and ticket['stage_index']==after['stage_index']==2
                and ticket['next']==ticket['full_plan_next']==ticket['wait_retry']==4257
                and ticket['queue']==[4257,*prior,4253,4254]
                and ticket['available_originals']==ticket['pending_originals']==prior
                and ticket['new_rechecks']==after['new_rechecks']==[]
                and ticket['waiting_for_integration']==after['waiting_for_integration']==81
                and ticket['selected_executed']==197 and after['selected_executed']==206
                and ticket['scope']==after['scope'] and ticket['blocked']==after['blocked']
                and len(after['reopen'])==8 and ticket['reopen']==sorted([*after['reopen'],self.CLEAR,self.FORK,self.CID])
                and after['next']==after['full_plan_next']==self.RETRY
                and after['available_originals']==after['pending_originals']==pending
                and after['queue']==[self.RETRY,*pending,*range(4258,4265)],
                '3801 关联补测、七次诊断、后续原始组或待接入范围不符')

    def verify_counts(self,data,wait,groups):
        tail=dict(cycles=1,waiting=1,first_glog_line=36516,last_glog_line=36518,
                  first_wall_ns=1798267266703147000,last_wall_ns=1798267266703171000)
        order=dict(wait_first=1444,same_frame=1444,min_ns=66581,max_ns=21725580,
                   monitor_since_ms={'/nav_error_code':800.,'/obstime_count':600.})
        require(data['triggered'] is None and data['business_metrics']=={}
                and 'after_frame' not in wait and 'unread_before_end' not in wait
                and digest(wait.get('missing_callbacks'))==digest(dict(errors=0,waiting=0))
                and digest(wait.get('order'))==digest(order) and digest(wait.get('after_end'))==digest(tail)
                and (wait['cycles'],wait['errors'],wait['logged'],wait['calls'])==(1821,1821,1445,1444)
                and [(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(1445,145,36518)]
                and [(wait[k]['stamp_ms'],wait[k]['frame_ms']) for k in ('first','last')]==[(40000,40000),(182200,182250)]
                and wait['lines']==5234 and wait['last_native_line']==57526 and wait['last_glog_line']==36518
                and wait['end_ms']==182300 and wait['stamp']==12749360291215
                and wait['offset']==wait['transfer']['transferred']==5475973 and wait['tail_bytes']==9497
                and wait['wall_bounds_ns']==[1798267266691121213,1798267266691147418] and wait['clock_samples']==4453,
                '3801 跨话题收取次序、窗口内实收、末帧后日志或原判不符')
        pause=data['details'].get('clock_pause')
        require(isinstance(pause,dict) and pause['receipt']['status']=='resumed'
                and pause['receipt']['token']==self.TOKEN and pause['receipt']['cid']==self.CID,
                '3801 暂停明细、运行号或条件不符')
        from representative_freeze import validate
        claim=pause['receipt']
        validate(claim,self.TOKEN)
        start,end=claim['begin_ns'],claim['end_ns']
        held=claim['frozen']['ms']
        controls=pause['controls']
        same=pause['at_hold']
        during=pause['received_during_hold']
        require(claim['resume']==dict(token=self.TOKEN,phase='running')
                and end-start==pause['elapsed_ns']>=2_000_000_000 and pause['simulation_advance_ms']==0
                and held==40900 and [v['ms'] for v in controls]==list(range(held,held+1001,50))
                and all(v['accepted'] is False and v['reason']=='control_not_allowed'
                        and v['speed']==0 and v['brake']==1 for v in controls[1:5])
                and [(v['age']['wall_only_expired'],v['age']['confirming_renewal']) for v in controls[1:5]]
                    ==[(True,False)]*2+[(False,True)]*2
                and controls[5]['accepted'] is True and controls[5]['sequence']==851
                and controls[5]['speed']==0 and controls[5]['brake']==1
                and controls[0]['stamp']==claim['frozen']['stamp']<=start<end<=controls[1]['stamp']
                and len(same)==22 and during==[] and all(x['stamp_ms']==held for x in same)
                and same[0]['monotonic_ns']<start<end<=same[1]['monotonic_ns']
                and all(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns']
                        for a,b in zip(same,same[1:])),
                '3801 暂停回执、控制序列或冻结同戳与暂停期间实收错配')


class Interleaved(WaitStop):
    """只封存旧原件。4266 只在将来获准的新副本投影，不在此发车。"""
    SLOT=4265
    RETRY=4266
    SOURCE='s-q11-9hra2esd'
    PREVIOUS='s-q11-q4tdl6zz'
    TOKEN='3acb9b3e17bf43c9964569bdad520238'
    RECORDS=538
    FILES=22
    FRAMES=3646
    TICKET='004d0c0a616062e79598886161d5684943ab02e3f3f61aa6af4108f332cff676'
    LOG='5f861302a4ffd02917f8753a0427b260c4376070dd1c0802c69c970713d1f884'
    HEAD='3a3cdfd329e2aa110a75e375a9a0dac69c0aa9f4bdf9265a76f87318e8c17771'
    BEFORE_NS=82051436811387
    ACTIVE_NS=246690568267
    RESULT='ebb3f34468437e2ee951cd0bd593847f612b1f127f744bbe279096627cb4ca2c'
    RAW='7b6f4cb3a3bd8a08248cf9ca7a4ad58a8a5b95e8bcd5c2aa06f8dcdec8294248'
    INPUTS='dd5c9fa58678ad3b16b7771e79c2ac045c9ad7c892a5a3bc127d1b56750744f7'
    CID=Order.CID
    ORDER=(SLOT,)
    LINKS=(*Order.LINKS,(SLOT,RETRY))
    EXTRA_INPUTS=()
    KIND='wait_interleave_review'
    WARNING='导航错误码或等待到达顺序不符'
    REASON='4265 等待与下一控制周期错误码交错，保留证据不足。队首补测待时序独立复核，暂停批量采集'
    NOTE=('两路各自实收与窗口内日志逐项相符。按原序位核对，控制周期 409–414 的等待回调'
          '均晚于下一错误码。两话题没有共同源端周期号。末帧后另一个周期，保留证据不足。')
    REMEDY=('分通道核对原文、控制分支、冻结前后及末帧外周期，保留原始顺序与两项证据不足。'
            '暂停批量，先独立核实接收时序。仅在后续验证副本登记同条件补测，不替换原记录。')
    POINTS=dict(first_observation=34050,low=39900,first_wait=40050,first_receive=40050,stopped=40900,freeze_request=40900,freeze_frozen=40950,freeze_resumed=41000,first_stopped_wait=40950,control_accepted=41200,last_wait=182150,last_receive=182200,cut=182250)
    TRACE='7126fe18ffa2a88402d0228b8a29fccb2b40b7a4fbeedcb33028b14d6d4a7498'
    SEAL='d6e019248cbd65289928777e500e3faa33a89066a5558900a518dabfc151e766'
    EXTRA_NS=9494593466
    SAFETY='9bdd914dce312ad9bc85eb10368be80570b251d1b94b8593575ac3ab15aa9d88'
    POSITION='39f01f661c1795de21f37b94a6515bc9f54ed2fe805402be0eed1e5dfda50cfe'
    READY='ec858c3dcb435eb9cd866e7a865404f98489a364dfc42ee9cbfc72529791c3f7'
    REPAIR='d7b411a874e3fb4a63d319d6312d57ff5eb2cf7a017bf97cad3457db79a6731d'

    def group(self):
        return ORDERED.group()

    def slots(self,db,*,projected):
        super().slots(db,projected=projected)
        ORDERED.prior_slots(db)
        parent,=db.execute('SELECT result FROM slots WHERE batch=? AND slot=? AND cid=?',
                           (BATCH,ORDERED.SLOT,self.CID))
        require(digest(json.loads(parent[0]))==ORDERED.RESULT,'3801 原判变化')

    def check_queue(self,ticket,after,starts,count):
        pending=[n+i for n in (3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
        rest=[*pending,*range(4258,4265)]
        require(count==self.RECORDS and starts=={self.SLOT:self.TOKEN}
                and ticket['stage_index']==after['stage_index']==2
                and ticket['next']==ticket['full_plan_next']==ticket['wait_retry']==self.SLOT
                and after['next']==after['full_plan_next']==self.RETRY
                and ticket['queue']==[self.SLOT,*rest] and after['queue']==[self.RETRY,*rest]
                and ticket['new_rechecks']==after['new_rechecks']==[]
                and ticket['pending_originals']==ticket['available_originals']==pending
                and after['pending_originals']==after['available_originals']==pending
                and ticket['selected_executed']==after['selected_executed']==206
                and ticket['waiting_for_integration']==after['waiting_for_integration']==81
                and ticket['reopen']==after['reopen'] and len(after['reopen'])==8
                and ticket['scope']==after['scope'] and ticket['blocked']==after['blocked'],
                '4265 补测或待执行条件、七次诊断、待接入范围不符')

    def verify_counts(self,data,wait,groups):
        order=dict(error_first=1443,wait_first=0,same_frame=1440,min_ns=25873,max_ns=46610692,
                   late_wait_cycles=list(range(409,415)),monitor_since_ms={'/nav_error_code':0.,'/obstime_count':0.},
                   first_conflict=dict(frame_ms=41500,error_sequence=26238,wait_sequence=26239,lead_ns=44639))
        tail=dict(cycles=1,waiting=1,first_glog_line=36515,last_glog_line=36517,
                  first_wall_ns=1798269573662369000,last_wall_ns=1798269573662384000)
        require(data['triggered'] is None and data['business_metrics']=={} and 'after_frame' not in wait
                and 'unread_before_end' not in wait and digest(wait['order'])==digest(order)
                and wait['missing_callbacks']==dict(errors=0,waiting=0) and wait['after_end']==tail
                and (wait['cycles'],wait['errors'],wait['logged'],wait['calls'])==(1821,1821,1444,1443)
                and [(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(1444,145,36517)]
                and [(wait[k]['stamp_ms'],wait[k]['frame_ms']) for k in ('first','last')]==[(40050,40050),(182150,182200)]
                and wait['lines']==5233 and wait['last_native_line']==57525 and wait['last_glog_line']==36517
                and wait['end_ms']==182250 and wait['stamp']==15056322277521
                and wait['offset']==wait['transfer']['transferred']==5475986 and wait['tail_bytes']==8868
                and wait['wall_bounds_ns']==[1798269573653107443,1798269573653136939] and wait['clock_samples']==4485
                and wait['dispatch_wall_bounds_ns']==[1798269573653108206,1798269573653109500]
                and wait['sequence_sha256']=='b94aa2f40b2463d83b7419c07ecd37d928a35a6dd82c81dbadf6e38ec752486e'
                and wait['errors_sha256']=='b59cb690a5661ab151ca8c6ad4d7be513fe6356577727281312965674eb3ac4b',
                '4265 两路顺序、窗口内实收、末帧后日志或原判不符')
        from representative_freeze import validate
        pause=data['details']['clock_pause']
        claim=pause['receipt']
        validate(claim,self.TOKEN)
        controls=pause['controls']
        same=pause['at_hold']
        require(claim['status']=='resumed' and claim['request']['ms']==40900 and claim['frozen']['ms']==40950
                and claim['end_ns']-claim['begin_ns']==pause['elapsed_ns']==2002160816
                and pause['simulation_advance_ms']==0 and pause['received_during_hold']==[]
                and len(same)==22 and all(q['stamp_ms']==40950 for q in same)
                and same[0]['monotonic_ns']<claim['begin_ns']<claim['end_ns']<=same[1]['monotonic_ns']
                and same[-1]['sequence']==26239 and same[-1]['frame_ms']==41500
                and [v['ms'] for v in controls]==list(range(40950,41951,50))
                and controls[0]['stamp']==claim['frozen']['stamp']<=claim['begin_ns']<claim['end_ns']<=controls[1]['stamp']
                and all(v['accepted'] is False and v['reason']=='control_not_allowed'
                        and v['speed']==0 and v['brake']==1 for v in controls[1:5])
                and [(v['age']['wall_only_expired'],v['age']['confirming_renewal']) for v in controls[1:5]]
                    ==[(True,False)]*2+[(False,True)]*2
                and controls[5]['accepted'] is True and controls[5]['sequence']==855
                and controls[5]['speed']==0 and controls[5]['brake']==1,
                '4265 冻结、恢复实收或停稳保护区间变化')


class TerminalGap(WaitStop):
    """4259 的同车前缀只用于异常旁证。原拒绝和已发生的计时均保留。"""
    SLOT=4259
    RETRY=4267
    SOURCE='s-q11-qiys2knz'
    PREVIOUS='s-q11-os3mos4a'
    TOKEN='94ab04fef38145e18659bfbb55c91a6c'
    RECORDS=541
    FRAMES=3646
    TICKET='7c3d6c383627a2e46224a54101bdf7a98befb4ebaf9725f84a203ed39d3e592b'
    LOG='7f9c30554e0d3bffe3d7e7cc54f2efca0891cb040f8352e2cc162381f631119c'
    HEAD='07f9783d0894c35f460db72ac3a2439425880eeb5ef585eb00f4c67d02dc0618'
    BEFORE_NS=82813997307830
    ACTIVE_NS=250556683692
    RESULT='d95044572f480a5775f1db26a3672c7480ad994eba7c911845df3c9a665767d7'
    RAW='9558769f686640f904c35d6f5d371ea0388bc9e24f204c201bba343556d1045f'
    INPUTS='652e541a848240609882d09f088198c403bb9d27d0e5dd7bac8112bac6f9e5fd'
    FILES=28
    DIRECTORY=f'S/runs/tad-sim/runs/{TOKEN}/'
    EXTRA_INPUTS=(DIRECTORY+'navigation-stages.jsonl',DIRECTORY+'control-processes.json',
                  DIRECTORY+'planning-processes.json',DIRECTORY+'sdk-members.json',
                  DIRECTORY+'control-registration.json',DIRECTORY+'planning-registration.json')
    CID=Order.CID
    ORDER=(SLOT,)
    LINKS=(*Interleaved.LINKS,(SLOT,RETRY))
    PRIOR_TICKETS={4266:'2f639fe289a2f4a173f8c249462b673f6943f80f4c4a60264e08789af9e9db3e',
                   4258:'54df61d54b4cb86294f62a0d6309466e4517056adf1740ae3b9bfbb512e874ec'}
    KIND='wait_terminal_gap_review'
    WARNING='两份原始控制、错误与等待日志不符'
    REASON='4259 最后一个控制周期两路缺少实收，保持两项证据不足。补测须另行派发，批量暂停'
    NOTE=('双日志在原读界内有 1822 个控制周期。前 1821 个周期对应 1821 条错误码和 1444 条等待。'
          '最后一轮错误码发布调用及等待入口早于末帧，缺少两路回调，无法确定等待发布时刻或缺失原因。')
    REMEDY=('保留原始录制、原拒绝及缺证判定。只在新副本关联同条件补测。对照同车双日志、两路实收、'
            '末步交接时钟、停稳保护与原始判定。相同部署连续三次核清后再恢复已接入的批量。')
    TRACE='72dd1af423cd044c22cac797500f13fd5cf9c3144296fab6be74d3ea7a1d5276'
    SEAL='e5138c543160f9c4c712e6b60ec08fe852c100c1c34b2156fa34213b46b2e494'
    EXTRA_NS=9345290359
    SAFETY='57725eb3234b9f539d1ab95d80cc926ec2d9433c8196bbc54325a95b45710050'
    POSITION='7ee603b03743e4c1fa2cfed82be6e8014a484eb93a697075978fa7f44cb81a4f'
    READY='8152ae1341de5f7f2be63f08d8d968b44c8a5ab1db15bf3f45c125e8244eb825'
    REPAIR='786c5f98e147652e41e1eb35dc080108acb4418708542cfd6368e2b581eaccd2'
    CAPACITY_HEAD='95da924bcf1ed6350469e0506382c6ba9c24843f0e9f090162770539ec898402'
    CAPACITY_PROOF='ae75232bbfb7572604ad11b211276fcb36917771b77894545bba6e57967fb936'
    POINTS=dict(first_observation=34050,low=39800,first_wait=39950,first_receive=39950,
                stopped=40800,freeze_request=40800,freeze_frozen=40850,freeze_resumed=40900,
                first_stopped_wait=40850,control_accepted=41100,last_wait=182150,last_receive=182200,cut=182250)

    def group(self):
        return [(n,kind,rep,side,n>self.SLOT) for n,kind,rep,side,_ in ORDERED.group()]

    def slots(self,db,*,projected):
        super().slots(db,projected=projected)
        ORDERED.prior_slots(db)
        previous={ORDERED.SLOT:ORDERED.RESULT,INTERLEAVED.SLOT:INTERLEAVED.RESULT,**self.PRIOR_TICKETS}
        for n,expected in previous.items():
            result,=db.execute("""SELECT s.result FROM slots s JOIN attempts a ON a.slot=s.slot
                    WHERE s.batch=? AND s.cid=? AND s.slot=? AND a.result=s.result
                    AND a.id=json_extract(s.result,'$.run_id')""",(BATCH,self.CID,n))
            require(digest(json.loads(result[0]))==expected,f'{n} 旧组原判或关联变化')

    def account(self,*args,**kwargs):
        used,proof=super().account(*args,**kwargs)
        proof['forecast_360']=self.CAPACITY_PROOF
        return used,proof

    def check_queue(self,ticket,after,starts,count):
        pending=[n+i for n in (3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
        require(count==self.RECORDS and starts=={self.SLOT:self.TOKEN}
                and ticket['stage_index']==after['stage_index']==2 and ticket['pause_after']==1
                and 'wait_retry' not in ticket and ticket['next']==ticket['full_plan_next']==self.SLOT
                and after['next']==after['full_plan_next']==self.RETRY
                and ticket['queue']==[*pending,*range(4259,4265)]
                and after['queue']==[self.RETRY,*pending,*range(4260,4265)]
                and ticket['new_rechecks']==after['new_rechecks']==[]
                and ticket['pending_originals']==ticket['available_originals']==pending
                and after['pending_originals']==after['available_originals']==pending
                and ticket['selected_executed']==after['selected_executed']==206
                and ticket['waiting_for_integration']==after['waiting_for_integration']==81
                and ticket['reopen']==after['reopen'] and len(after['reopen'])==8
                and ticket['scope']==after['scope'] and ticket['blocked']==after['blocked'],
                '4259 诊断、补测、S09 原始位置或待接入范围不符')

    def verify_counts(self,data,wait,groups):
        from representative_freeze import validate
        # 只复核异常现场。匹配完整前缀也不能给第 1822 周期推定一次实收。
        require(data['triggered'] is None and data['business_metrics']=={} and data['count']==self.FRAMES
                and not {'after_frame','after_end','unread_before_end'}.intersection(wait)
                and wait['missing_cycle']==wait['cycles']==1822 and wait['wait_call_before_end'] is None
                and wait['missing_callbacks']==dict(errors=1,waiting=1)
                and (wait['errors'],wait['calls'],wait['logged'])==(1821,1444,1445)
                and wait['order']==dict(error_first=1444,same_frame=1444,min_ns=136294,max_ns=801229,
                                        monitor_since_ms={'/nav_error_code':0.,'/obstime_count':0.})
                and [(g['calls'],g['logged'],g['last']['line']) for g in groups]==[(1445,145,36518)]
                and tuple(wait['last_error'])==(4,118023,21529011588672)
                and [wait['last'][k] for k in ('sequence','monotonic_ns','stamp_ms','frame_ms')]
                    ==[118024,21529011856063,182150,182200]
                and wait['source_sha256']=='bd3fd88ddc1aba8164522a78290c1750065125bcce697cb39f1edce18d136ff3'
                and wait['lines']==5234 and wait['last_native_line']==57526 and wait['last_glog_line']==36518
                and wait['stamp']==21529074326627 and wait['end_ms']==182250 and wait['tail_bytes']==6748
                and wait['offset']==wait['transfer']['transferred']==wait['transfer']['offset']==5479016
                and wait['clock_samples']==4550
                and list(wait['conservative_bounds_ns'])==[1798276046405152683,1798276046405211678]
                and wait['last_wait_wall_ns']+1000<min(wait['conservative_bounds_ns']),
                '4259 同车控制周期、实收前缀、末帧读界或缺证原判不符')
        pause=data['details']['clock_pause']
        claim=pause['receipt']
        validate(claim,self.TOKEN)
        same=pause['at_hold']
        controls=pause['controls']
        require(claim['status']=='resumed' and claim['request']['ms']==40800 and claim['frozen']['ms']==40850
                and claim['end_ns']-claim['begin_ns']==pause['elapsed_ns']==2002415311
                and pause['simulation_advance_ms']==0 and pause['received_during_hold']==[]
                and len(same)==22 and all(x['stamp_ms']==40850 and x['monotonic_ns']>claim['end_ns'] for x in same)
                and same[0]['sequence']==25396 and same[-1]['sequence']==26093
                and [x['ms'] for x in controls]==list(range(40850,41851,50))
                and controls[0]['stamp']==claim['frozen']['stamp']<=claim['begin_ns']<claim['end_ns']<=controls[1]['stamp']
                and all(x['speed']==0 and x['brake']==1 for x in controls)
                and controls[0]['accepted'] is True and controls[0]['sequence']==807
                and all(x['accepted'] is False and x['reason']=='control_not_allowed' for x in controls[1:5])
                and [(x['age']['wall_only_expired'],x['age']['confirming_renewal']) for x in controls[1:5]]
                    ==[(True,False)]*2+[(False,True)]*2
                and controls[5]['accepted'] is True and controls[5]['sequence']==858,
                '4259 暂停、同戳实收或续租保护变化')


RESET=Reset()
TAIL=Tail()
MISSING=Missing()
REPEAT=Repeat()
UNREAD=Unread()
ORDERED=Order()
INTERLEAVED=Interleaved()
TERMINAL=TerminalGap()
CASES={case.SOURCE:case for case in (RESET,TAIL,MISSING,REPEAT,UNREAD,ORDERED,INTERLEAVED,TERMINAL)}
BY_SLOT={case.SLOT:case for case in CASES.values()}
