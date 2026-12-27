"""Q28 三份指定中断按各自原件、版本和实耗独立核验。其他异常不得借用。"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path

from formal import BATCH, digest, require
from release_store import digest_file
from representative import EVIDENCE, ROOT, read

SLOT, RETRY, RECORDS = 3943, 4268, 559
SOURCE = 's-q11-_0him4ke'
PREVIOUS = 's-q11-zx67z170'
TOKEN = 'b1ce8fcbe04d4344a180e614390b39f0'
CID = '919b62807d20ac6ef57ed254bd1a6087b61d41392b199a2e5577973aac8665f2'
TICKET = '1695356392e8436316aee63021470b15696eba3c79291cc0c13a7ffebe923789'
LOG = '6aab6f6dec46ce9afb83a850b41ea4b3a2523f91bf2a8355d63ce6ddef669b9e'
HEAD = '556ec2d80cbd29bd814ade360ac141b536cd5af2246d578e13cd30b4aca2cc01'
RESULT = '9e7223d063a148366b5bc64aa9e48a6f53eb842aeae1dff87cde242350251e84'
MANIFEST = 'abcd64262022ffd73e8b005e88efe716bf950d2bcb272463fda8f9d7598a6d66'
RAW = '9fffa20c363d8a7fa3cfce9deac0ac76125468db9c4677fe6cea9e10982e678e'
PROOF = 'c61c6eb41a003c61592ce677cf45db3845e8fced8b5e20ca144c85517dc1a0ef'
REPAIR = '7f45583fbd32e92299ea365b2db282633eb2bb62e269f86597a5ef9e4e533595'
ORDER = (3902,3903,3919,3920,3921,SLOT)
REMAIN = [3944,3945,3973,3974,3975,4003,4004,4005,4021,4022,4023]
BEFORE_NS = 86018421386014
ACTIVE_NS = 58507296286
USED_NS = BEFORE_NS+ACTIVE_NS
REASON = '3943 LP 重启参数或代次未证实。独立保留中断，下一副本优先单车补测'
STATE = Path('S/runs/tad-sim')


@dataclass(frozen=True)
class Incident:
    SLOT: int
    RETRY: int
    SOURCE: str
    PREVIOUS: str
    TOKEN: str
    RECORDS: int
    NUMBER: int
    FRAMES: int
    SIZE: int
    PREFIX: int
    BEFORE_NS: int
    ACTIVE_NS: int
    HEAD: str
    TICKET: str
    LOG: str
    RESULT: str
    MANIFEST: str
    RAW: str
    PROOF: str
    REPAIR: str
    REASON: str
    ORDER: tuple
    DIAGNOSTICS: tuple=()
    KIND: str='original'
    PARENT: int=None
    REP: int=None

    @property
    def repetition(self):
        return self.SLOT-3942 if self.KIND=='original' else self.REP

    CID=CID
    STATE=STATE

    @property
    def REMAIN(self):
        return REMAIN if self.NUMBER==1 else REMAIN[2:]

    @property
    def USED_NS(self):
        return self.BEFORE_NS+self.ACTIVE_NS

    @property
    def LAST(self):
        return 50*(self.FRAMES-1)

    @property
    def COUNT(self):
        return self.RECORDS+self.NUMBER-181

    def check_result(self, v):
        require(digest(v)==self.RESULT and v['run_id']==self.TOKEN and v['locked'] is v['executed'] is True
                and v['platform']==v['algorithm']=='执行中断' and v['audit']=='missing'
                and v['frame_count']==self.FRAMES and v['last_ms']==self.LAST and v['halt']
                and v['gaps'][-1]['sim_ms']==(self.LAST+50),'LP 中断原判、位置或缺帧变化')

    def raw(self, path,root):
        """始终定位绝对原路径。逐个读取普通文件，不跟随日志链接或打开 SQLite。"""
        require(path==root/'runs'/self.SOURCE/STATE/'runs'/self.TOKEN and path.resolve(strict=True)==path,
                '中断来源错配')
        files={}
        for p in path.rglob('*'):
            if p.is_symlink():
                item=dict(link=os.readlink(p))
            elif p.is_dir():
                continue
            else:
                require(p.is_file(),'意外的文件类型')
                item=dict(bytes=p.stat().st_size,sha256=digest_file(p))
            files[str(p.relative_to(path))]=item
        require(len(files)==41 and digest(files)==self.RAW and files['manifest.json']['sha256']==self.MANIFEST
                and not (path/'formal-finished.json').exists() and not (path/'.zstd-v1').exists(),
                '中断原件、链接、未完成边界或原始清单变化')
        m=read(path/'manifest.json')
        require(m['status']=='interrupted' and m['events_complete'] is False and m['recording']=='locked'
                and m['mode']=='formal' and m['request_id']==m['run_id']==self.TOKEN
                and m['step_ms']==50 and m['last_ms']==self.LAST and m['frame_count']==self.FRAMES
                and m['write_queue']['received']==m['write_queue']['committed']==self.FRAMES,
                '中断前缀或写盘计数不符')
        return m

    def marker(self):
        return dict(slot=self.SLOT,token=self.TOKEN,kind=self.KIND,source=self.SOURCE,manifest_sha256=self.MANIFEST,
                    result_digest=self.RESULT,interruption=self.PROOF,raw=self.RAW,frames=self.FRAMES,first_ms=0,last_ms=self.LAST,
                    missing_ms=(self.LAST+50),events_complete=False,active_ns=self.ACTIVE_NS)

    def verify_review(self, review,proof):
        require(digest(proof)==self.PROOF and 'retry_slot' not in review and digest(dict(review,retry_slot=self.RETRY))==self.REPAIR
                and proof['kind']=='lp_interrupted' and proof['slot']==self.SLOT and proof['source']==self.SOURCE
                and review['original']==proof['original']==self.TOKEN and review['original_digest']==self.PROOF
                and proof['raw']==self.RAW and proof['result_sha256']==self.RESULT and proof['manifest_sha256']==self.MANIFEST
                and proof['dispatch']==self.TICKET and proof['progress']==self.LOG and proof['head']==self.HEAD
                and proof['active_ns']==self.ACTIVE_NS and proof['events_complete'] is False,
                '不能关联未核准的中断或修复材料')

    def verified(self, root=ROOT,*,check_fix=False):
        from probes.formal_delivery import verify_probes
        from representative_guard import events
        out=root/'runs'/self.SOURCE
        folder=root.parent/EVIDENCE.relative_to(ROOT.parent)
        original=out/STATE/'runs'/self.TOKEN
        proof=read(folder/f'interruption-{self.SLOT}.json')
        review=read(folder/f'repair-{self.SLOT}.json')
        require(review.pop('retry_slot')==self.RETRY,'补测号错配')
        verify_probes(review,proof)
        require(digest(proof)==self.PROOF and (out/'pause').is_file() and read(out/'before.json')==
                read(out/'after.json')==read(out.parent/self.PREVIOUS/'after.json') and not read(out/'after.json')['services']
                and digest(events(out))==self.LOG and digest(read(out/'prepare'))==digest(read(out/'dispatch'))==self.TICKET,
                '原始现场、票据或停派状态错配')
        for p in [out/'verified'/f'{kind}-{self.SLOT}.json' for kind in ('position','seal','replay')]+[
                folder/f'{kind}-{self.SLOT}.json' for kind in ('position','safety')]:
            require(not p.exists() and not p.is_symlink(),'中断出现完整回放或补封依据')
        docs=folder.parents[1]/'representative'
        for name,sha in proof['documents'].items():
            p=docs/name
            require(p.resolve(strict=True)==p and digest_file(p)==sha,'独立复核材料变化 '+name)
        audit=read(docs/f'stopped{self.SLOT}/audit.json')
        self.check_result(audit['ledger']['interrupted'])
        for name,sha in audit['hashes'].items():
            path=root.parent/name
            require(path.resolve(strict=True)==path,'停派材料路径异常')
            if name=='S/runs/Q28-R1-budget.jsonl':
                with path.open('rb') as stream:
                    actual=hashlib.sha256(stream.read(self.PREFIX)).hexdigest()
            else:
                actual=digest_file(path)
            require(actual==sha,'停派时原库、预算前缀或独立记录变化 '+name)
        for k,sha in proof['monitors'].items():
            p=out/k/f'{self.SLOT}-{self.TOKEN}.json'
            require(p.resolve(strict=True)==p and digest_file(p)==sha and read(p)['samples'],'监测原件变化')
        if check_fix:
            require(all(digest_file(root/f'tools/tad_sim/{k}.py')==v for k,v in review['fix'].items()),
                    'LP 补测前双路核验实现变化')
            if self.PARENT:
                require(review['runtime_sha256']==digest_file(root/'adapter/tad_ros_runtime.py')
                        and review['predecessor']==self.PARENT,'同帧输出核验实现或关联前驱变化')
        self.raw(original,root)
        return review

    def stopped(self, db):
        record,=db.execute("""SELECT s.*,a.id,a.result attempt FROM slots s JOIN attempts a ON a.slot=s.slot
                        WHERE s.batch=? AND s.slot=?""",(BATCH,self.SLOT))
        require(record['id']==self.TOKEN and record['result']==record['attempt'] and record['cid']==CID
                and record['kind']==self.KIND and record['rep']==self.repetition and record['side']==0,
                '中断尝试或条件错配')
        self.check_result(json.loads(record['result']))
        if self.PARENT is not None:
            upstream=SLOTS[self.PARENT]
            upstream.stopped(db)
            link,=db.execute("""SELECT t.original,f.review FROM retests t JOIN formal_repairs f
                                 ON f.original=t.original AND f.retry=t.slot WHERE t.slot=?""",(self.SLOT,))
            require(link[0]==upstream.SLOT and upstream.RETRY==self.SLOT and
                    digest(dict(json.loads(link[1]),retry_slot=self.SLOT))==upstream.REPAIR,
                    '中断补测与上游复核或关联不符')
        else:
            require(not db.execute('SELECT 1 FROM retests WHERE slot=?',(self.SLOT,)).fetchone(),
                    '中断原始位置不得冒用补测关联')

    def project(self, db):
        from campaign import Ledger
        from ego_config import encode
        from representative_motion_recovery import check_destination
        check_destination(db,self.SOURCE)
        self.stopped(db)
        require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone()
                and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==self.RETRY-1
                and db.execute("SELECT count(*) FROM slots WHERE json_extract(result,'$.executed')=1").fetchone()[0]==self.RECORDS+self.NUMBER,
                '补测不是紧接本次中断或尚有未决尝试')
        if self.NUMBER>=2:
            FIRST.stopped(db)
            first,=db.execute('SELECT retry,review FROM formal_repairs WHERE original=3943')
            require(first[0]==FIRST.RETRY and json.loads(first[1])==FIRST.verified(), '3943 原始关联被覆盖')
        if self is ALL[-1]:
            basis=self.verified(check_fix=True)
        elif self is SECOND:
            # 3945 的原有边仅用 4276 实发时的冻结版本在内存复算。
            require(not db.execute('PRAGMA database_list').fetchone()[2],'不能从旧中断回退派发')
            basis=self.verified()
            closed=ROOT/'runs'/THIRD.SOURCE
            ticket=read(closed/'dispatch')
            require(digest(ticket)==THIRD.TICKET and ticket['source']==self.SOURCE and
                    ticket['lp_retry']==ticket['next']==self.RETRY and ticket['pause_after']==1 and
                    all(digest_file(closed/f'S/tools/tad_sim/{k}.py')==v for k,v in basis['fix'].items()),
                    '历史单车派发或冻结核验版本不符')
        else:
            require(not db.execute('PRAGMA database_list').fetchone()[2],'不能从旧中断回退派发')
            # 仅对旧关闭库的内存复算，按当时真实补测的冻结版本逐个比对。
            closed=ROOT/'runs/s-q11-lkj2_b9o'
            proof=read(EVIDENCE/'lp-recovery-4268.json')
            basis=self.verified()
            require(proof['source']==closed.name and proof['slot']==self.RETRY and proof['original']==self.TOKEN
                    and proof['interruption']==self.PROOF and proof['implementation']==read(closed/'dispatch')['implementation']
                    and digest(proof)=='1502037fa1cb9747d52bb651244766a129954b10012f13b97bf187390f016c98'
                    and all(digest_file(closed/f'S/tools/tad_sim/{k}.py')==v for k,v in basis['fix'].items()),
                    '历史补测核验版本或单车证明不符')
        target=Ledger._repair_formal(db,self.SLOT,self.TOKEN,encode(basis))
        require(target==self.RETRY==Ledger._repair_target(db,BATCH),'中断补测未取得唯一优先位置')
        pending,=db.execute("""SELECT s.kind,s.rep,s.result,t.original FROM slots s JOIN retests t
                               ON t.slot=s.slot WHERE s.slot=?""",(target,))
        require(tuple(pending)==('retest',self.NUMBER,None,self.SLOT),'中断补测序号或直接前驱不符')

    def account(self, out,ticket,chain,log,*,closing):
        from representative_budget import reconcile_budget
        from representative_guard import usage
        from probes.representative_run import verify_review_order
        require(out==ROOT/'runs'/self.SOURCE and digest(ticket)==self.TICKET and digest(log)==self.LOG,'LP 停派原件错配')
        self.verified()
        reconcile_budget(chain,ticket,log,closing=closing)
        verify_review_order(out,ticket,log[:-4],EVIDENCE)
        a,r,b,e=log[-4:]
        require([v['event'] for v in (a,r,b,e)]==['开始','回读','归档对账','异常']
                and a['cid']==CID and a['slot']==r['slot']==self.SLOT and a['token']==r['token']==self.TOKEN
                and r['platform']==r['algorithm']=='执行中断' and r['audit']=='missing'
                and b['result']==dict(completed=1,warning='正式录制中断或证据缺失，暂停分派')
                and a['ns']<r['ns']<b['ns']<e['ns'] and b['ns']-a['ns']==self.ACTIVE_NS
                and usage(log[:-4],ticket['used_ns'])==self.BEFORE_NS,'中断计时或归档边界异常')
        return self.USED_NS,dict(source=self.SOURCE,slot=self.SLOT,original=self.TOKEN,retry=self.RETRY,active_ns=self.ACTIVE_NS,
                            events_complete=False,raw=self.RAW,interruption=self.PROOF,repair=self.REPAIR)

    def check_queue(self, ticket,after,starts,count):
        require(count==self.RECORDS and tuple(starts)==self.ORDER and starts[self.SLOT]==self.TOKEN
                and ticket['stage_index']==after['stage_index']==2 and ticket['queue']==[*self.ORDER,*self.REMAIN,
                *(self.DIAGNOSTICS if self.PARENT else ())]
                and after['next']==after['full_plan_next']==self.RETRY and not after['new_rechecks']
                and after['queue']==[self.RETRY,*self.REMAIN,*self.DIAGNOSTICS] and after['pending_originals']==after['available_originals']==self.REMAIN,
                '单车补测或后续 S09 队列变化')

    def require_vehicle_release(self, ck):
        """下一张批量票必须指向单车关闭凭证、独立观测复算和实际派发的容量记录。"""
        from representative_guard import events
        check_list(ck,expected=True)
        require(self.RETRY not in SLOTS,'中断补测不能签发完整放行凭证')
        item,=[v for v in ck['records'] if v['slot']==self.RETRY]
        token=item['token']
        out=ROOT/'runs'/item['source']
        ticket=read(out/'dispatch')
        single=read(EVIDENCE/f'checkpoint-R1-{out.name}.json')
        check_list(single,expected=True)
        require(ticket==read(out/'prepare') and ticket['source']==self.SOURCE and ticket['lp_retry']==self.RETRY
                and ticket['next']==self.RETRY and ticket['pause_after']==1 and single['previous']==self.SOURCE
                and single['source']==out.name and len(single['records'])==self.RECORDS+1 and item in single['records']
                and dict(original=self.SLOT,retry=self.RETRY) in single['repair_links']
                and not single['services'] and not single['pending_attempts']
                and read(out/'before.json')==read(out/'after.json') and not read(out/'after.json')['services'],
                '未完成独立单车归档及停服')
        log=events(out)
        require([(e['slot'],e['token']) for e in log if e['event']=='开始']==[(self.RETRY,token)]
                and [e['completed'] for e in log if e['event']=='容量预测']==([380] if self.NUMBER==1 else [])
                and read(out/'summary.json')['next']==(self.DIAGNOSTICS[0] if self.DIAGNOSTICS else self.REMAIN[0]),'单车运行、容量复算或后继队列变化')
        proof=read(EVIDENCE/f'position-{self.RETRY}.json')
        result=proof['result']
        report=read(EVIDENCE/f'lp-recovery-{self.RETRY}.json')
        detail=result['review']['details']['lp_restart']
        checks=report['checks']
        require(proof==read(out/f'verified/position-{self.RETRY}.json')
                and result['run_id']==token and result['platform']=='通过' and result['audit']=='verified'
                and result['locked'] and result['executed'] and result.get('storage') and result['triggered']
                and not result.get('halt') and result['condition']==CID
                and digest(result)==item['result_digest']==report['result']
                and report['original']==self.TOKEN and report['interruption']==self.PROOF and report['slot']==self.RETRY
                and report['token']==token and report['checkpoint']==digest(single)
                and report['replay']==item['replay']==digest(read(out/f'verified/replay-{self.RETRY}.json'))
                and report['observer']==detail['observer'] and detail['confirmation'] is False
                and checks==dict(archive=True,readback=True,dual=True,motion=True,replay=True,budget=True)
                and report['signed_off'] is False,'未核实单车恢复的完整证据，不得恢复批量')
        if self.PARENT:
            parent=SLOTS[self.PARENT]
            link=dict(original=parent.SLOT,retry=self.SLOT)
            direct=dict(original=self.SLOT,retry=self.RETRY)
            anchor=read(EVIDENCE/f'checkpoint-R1-{self.SOURCE}.json')
            require(single['interruptions']==anchor['interruptions']==[c.marker() for c in ALL[:self.NUMBER]]
                    and link in anchor['repair_links'] and single['repair_links']==anchor['repair_links']+[direct]
                    and all(ck['repair_links'].count(edge)==1 for edge in (link,direct))
                    and ticket.get('lp_release')==FIRST.require_vehicle_release(ck)
                    and report['identity_version']=='lp-dual-v3' and report['prior_release']==ticket['lp_release']
                    and report['lineage']==[parent.SLOT,self.SLOT,self.RETRY]
                    and report['budget']['completed']==self.COUNT+1
                    and report['budget']['closed']==single['representative']['budget']
                    and report['budget']['used_ns']==single['representative']['used_ns']>self.USED_NS,
                    '补测链、双路身份或三份中断的独立计量不符')
        else:
            require(self is FIRST and digest(report)=='1502037fa1cb9747d52bb651244766a129954b10012f13b97bf187390f016c98',
                    '首次单车恢复证明变化')
        return digest(report)



FIRST=Incident(SLOT,RETRY,SOURCE,PREVIOUS,TOKEN,RECORDS,1,1032,57376768,1180461,BEFORE_NS,ACTIVE_NS,
               HEAD,TICKET,LOG,RESULT,MANIFEST,RAW,PROOF,REPAIR,REASON,ORDER)
SECOND=Incident(
    SLOT=3945,RETRY=4276,SOURCE='s-q11-ociw3bey',PREVIOUS='s-q11-lkj2_b9o',
    TOKEN='48cb581621e84bc8875648d9d2b3d8eb',RECORDS=561,NUMBER=2,FRAMES=724,
    SIZE=49729536,PREFIX=1198033,BEFORE_NS=86508084629370,ACTIVE_NS=45569277928,
    HEAD='251c85a3a4a38aa1bb2de52ad649831ce797e70caab6362aae86243a9b1c6540',
    TICKET='f8a3fabdfb5cbaafc20db3f1ec66dae384c7e248b535ee03ce6b056db6ac77cf',
    LOG='8ec7a7b3a0ba95bc7da4c032fd59c18a751c527d39a01da00d37e9758c3370f9',
    RESULT='acacee75dca7c86948c7d4b6cb00f4bbcca7f6b341bfb2a089a9bc0f321ff125',
    MANIFEST='ea54122267dadb9d76248f352a9dab54c15b8a8f515ac80b399a81895e4f2e8f',
    RAW='930c30d140a3c32b5ad5ed1f50c95f21c1af4a8d5dd1c0f4fdb30830c567837b',
    PROOF='70729d6815d84f802f85d5e7d61e9f3078c304d65bf3089cf1c1bfe6e530d300',
    REPAIR='e609e781b78fec997aa86b59913d0e78db02cf01f96092c5759a6141f3e43d7d',
    REASON='3945 LP 启动观察期间发布者身份未证实。保全原始拒绝，优先独立补测',
    ORDER=(3944,3945),DIAGNOSTICS=tuple(range(4269,4276)))
THIRD=Incident(
    SLOT=4276,RETRY=4277,SOURCE='s-q11-v66j_8rv',PREVIOUS=SECOND.SOURCE,
    TOKEN='1203a2c8e4204101a8d750908cf80d2e',RECORDS=561,NUMBER=3,FRAMES=763,
    SIZE=52936704,PREFIX=1205290,BEFORE_NS=86553653907298,ACTIVE_NS=46197772166,
    HEAD='1bd09e9f47b8418d60c48764951167998d151eb56f87e10327f32ffd75ac97df',
    TICKET='4a27c9a6d8edc2a6b7fb51301bdf6b2db502cc10351b8a6b66381e8d41b605db',
    LOG='4ee56b13ed405ca69b40b691a85eff6772e2f040fa18e811bf436664722767aa',
    RESULT='130578dd1f4b501e5936898c9da77bce43395261069e6aa8e387e570a6946552',
    MANIFEST='7b4f83a8a3f468a2ec0d83a8f10a89dcc4191b7d84514b50abf805e6c93f1162',
    RAW='990c5d2f46e26c51df41d2608dd97f5049d5dc35fd7e09b4ae0198a73a9e322f',
    PROOF='aa2bdd90ccaeb04d100b1967cab4c87c31d2b27184ba1f820d9b3b1186799213',
    REPAIR='7f48947b5ac7f76716ded2d0eb4d747631b64590e55b3f22e55cf6bb41857368',
    REASON='4276 补测重启时共享输入身份被误判为 LP 混代。保全原始拒绝，关联独立单车补测',
    ORDER=(4276,),DIAGNOSTICS=SECOND.DIAGNOSTICS,KIND='retest',PARENT=3945,REP=2)
ALL=(FIRST,SECOND,THIRD)
CASES={v.SOURCE:v for v in ALL}
SLOTS={v.SLOT:v for v in ALL}
TOKENS={v.TOKEN:v for v in ALL}


def matching(slot,token):
    case=SLOTS.get(slot)
    require(case is TOKENS.get(token),'中断编号与运行身份不能互换')
    return case


def original(value):
    case=TOKENS.get(value.get('run_id'))
    require(case is not None,'未确认的其他中断')
    case.check_result(value)
    return case


def for_sources(names):
    known=[v for v in ALL if v.SOURCE in names]
    require(tuple(known)==ALL[:len(known)],'先期中断来源缺失')
    return known


def check_list(ck,*,expected):
    cases=[FIRST] if expected else []
    if ck.get('source'):
        path=ROOT/'runs'/ck['source']/STATE/'prior-archives.json'
        sources=[ck['source']]+[Path(x).parents[2].name for x in read(path)] if path.is_file() else [ck['source']]
        cases=for_sources(sources)
        require(bool(cases)==expected,'中断清单来源有误')
    require(ck.get('interruptions',[])==[c.marker() for c in cases]
            and all(v['slot'] not in SLOTS and v['token'] not in TOKENS for v in ck['records']),
            '中断清单与关闭来源不符或误计为完整回放')
    return cases


def require_vehicle_release(ck):
    cases=check_list(ck,expected=True)
    for case in cases:
        if case.RETRY in SLOTS:
            child=SLOTS[case.RETRY]
            require(child in cases and child.PARENT==case.SLOT and
                    ck['repair_links'].count(dict(original=case.SLOT,retry=child.SLOT))==1,
                    '前次中断补测没有独立保全或关联未闭合')
            case.verified()
    return cases[-1].require_vehicle_release(ck)


# 旧关段复核入口保留单一原件约束，不能用这些别名接受第二份或任意异常。
check_result,raw,marker=FIRST.check_result,FIRST.raw,FIRST.marker
verify_review,verified,stopped=FIRST.verify_review,FIRST.verified,FIRST.stopped
project,account,check_queue=FIRST.project,FIRST.account,FIRST.check_queue
