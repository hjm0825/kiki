"""批次配置与运行账本。计划位置不可重用，重试只追加尝试。"""
from contextlib import closing, contextmanager
import json
import fcntl
import shutil
import sqlite3
import uuid

from ego_config import encode, ROLES
from module_binding import digest
from campaign_gate import admission


def preview(options, catalog):
    if not isinstance(options.get('name'), str) or not options['name'].strip():
        raise ValueError('请填写批次名称')
    repeats, versions = options['repeats'], options['versions']
    if type(repeats) != int or repeats < 1:
        raise ValueError('重复次数须为正整数')
    if not isinstance(versions, list) or len(versions) not in (1, 2):
        raise ValueError('请选择单版本或双版本')
    for pair in versions:
        if not isinstance(pair, dict) or set(pair) != set(ROLES) or not all(
                isinstance(v, str) and v.strip() for v in pair.values()):
            raise ValueError('每个版本须分别指定规划和控制')
    field, selected = options['by'], options['selected']
    if field not in ('zone', 'category', 'id') or not isinstance(selected, list) or not selected:
        raise ValueError('请选择区域、分类或场景')
    if any(type(x) not in (int, str) or not x for x in selected):
        raise ValueError('选择项无效')
    rows = [row for row in catalog if row[field] in selected]
    if set(selected) != {row[field] for row in rows} or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('所选范围已失效或场景编号重复')
    count = repeats * len(rows)
    return dict(options=options, conditions=rows, planned=count*len(versions),
                pairs=count if len(versions) == 2 else 0, recording='locked')


SCHEMA = """
CREATE TABLE IF NOT EXISTS configs(id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches(
 id TEXT PRIMARY KEY, config TEXT REFERENCES configs, stage TEXT, rules TEXT, warning TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS conditions(
 config TEXT REFERENCES configs, cid TEXT, data TEXT, PRIMARY KEY(config,cid));
CREATE TABLE IF NOT EXISTS slots(
 slot INTEGER PRIMARY KEY, batch TEXT REFERENCES batches, cid TEXT, rep INTEGER, side INTEGER,
 kind TEXT, result TEXT, UNIQUE(batch,cid,rep,side,kind));
CREATE TABLE IF NOT EXISTS formal_repairs(
 original INTEGER PRIMARY KEY REFERENCES slots, retry INTEGER UNIQUE REFERENCES slots, review TEXT);
CREATE TABLE IF NOT EXISTS formal_prior_bindings(
 token TEXT PRIMARY KEY REFERENCES attempts, data TEXT NOT NULL, seal TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS formal_scenes(
 batch TEXT REFERENCES batches, cid TEXT, data TEXT, seal TEXT, PRIMARY KEY(batch,cid));
CREATE TABLE IF NOT EXISTS dispatches(
 id TEXT PRIMARY KEY, batch TEXT REFERENCES batches, params TEXT, reply TEXT);
CREATE TABLE IF NOT EXISTS attempts(
 id TEXT PRIMARY KEY, slot INTEGER REFERENCES slots, parent TEXT REFERENCES attempts,
 result TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS retests(slot INTEGER PRIMARY KEY REFERENCES slots, original INTEGER REFERENCES slots);
CREATE INDEX IF NOT EXISTS per_slot ON attempts(slot);
CREATE UNIQUE INDEX IF NOT EXISTS active ON attempts(slot) WHERE result IS NULL;
"""


class Ledger:
    def __init__(self, state):
        self.path = state/'batches.sqlite'
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE')
            yield db

    def save(self, options, catalog):
        plan = preview(options, catalog)
        key = digest(plan)
        with self.transaction() as db:
            db.execute('INSERT OR IGNORE INTO configs VALUES(?,?)', (key, encode(options)))
            db.executemany('INSERT OR IGNORE INTO conditions VALUES(?,?,?)',
                           [(key, digest(r), encode(r)) for r in plan['conditions']])
        return key

    @staticmethod
    def _read(db, key):
        row = db.execute('SELECT data FROM configs WHERE id=?', (key,)).fetchone()
        if not row:
            raise ValueError('批量配置不存在')
        rows = db.execute('SELECT data FROM conditions WHERE config=? ORDER BY rowid', (key,))
        plan = preview(json.loads(row[0]), [json.loads(r[0]) for r in rows])
        if digest(plan) != key:
            raise ValueError('批量配置或条件已变化')
        return plan

    def read(self, key):
        with self.transaction() as db:
            return self._read(db, key)

    def create(self, key, batch, stage='batch', rules=None):
        if not isinstance(batch, str) or not batch.strip():
            raise ValueError('缺少批次编号')
        with self.transaction() as db:
            plan = self._read(db, key)
            if stage != 'batch':
                rules = admission(db,self.path.parent,stage,plan)
            values = (key, stage, encode(rules or {}))
            old = db.execute('SELECT config,stage,rules FROM batches WHERE id=?', (batch,)).fetchone()
            if old:
                if tuple(old) != values:
                    raise ValueError('批次编号冲突')
                return batch
            db.execute('INSERT INTO batches(id,config,stage,rules) VALUES(?,?,?,?)', (batch, *values))
            db.executemany("""INSERT INTO slots(batch,cid,rep,side,kind)
                              VALUES(?,?,?,?,'original')""",
                           ((batch, digest(c), rep, side) for c in plan['conditions']
                            for rep in range(1, plan['options']['repeats']+1)
                            for side in range(len(plan['options']['versions']))))
        return batch

    def positions(self, batch):
        with self.transaction() as db:
            return self._positions(db,batch)

    @staticmethod
    def _positions(db,batch):
        rows = db.execute("""SELECT s.*, c.data FROM slots s JOIN batches b ON s.batch=b.id
             JOIN conditions c ON c.config=b.config AND s.cid=c.cid WHERE s.batch=? ORDER BY slot""",
                          (batch,)).fetchall()
        if not rows:
            raise ValueError('批次不存在')
        return [dict(row, data=json.loads(row['data']), result=json.loads(row['result'] or 'null'))
                for row in rows]

    def progress(self, batch):
        with self.transaction() as db:
            info = db.execute('SELECT * FROM batches WHERE id=?', (batch,)).fetchone()
            if not info:
                raise ValueError('批次不存在')
            rows = db.execute("""SELECT s.kind,s.rep,s.side,s.result,a.id,c.data FROM slots s
                JOIN conditions c ON c.cid=s.cid AND c.config=?
                LEFT JOIN attempts a ON a.slot=s.slot AND a.result IS NULL WHERE batch=?""",
                              (info['config'],batch))
            out = dict(batch=batch, stage=info['stage'], planned=0, remaining=0, passed=0,
                       failed=0, completed=0, extra=0, current=None, warning=info['warning'],
                       free=shutil.disk_usage(self.path.parent).free)
            for row in rows:
                if row['id']:
                    out['current'] = dict(scene=json.loads(row['data'])['name'], rep=row['rep'],
                                          side=row['side'], run_id=row['id'])
                if row['kind'] != 'original':
                    out['extra'] += 1
                    continue
                out['planned'] += 1
                if not row['result']:
                    out['remaining'] += 1
                    continue
                status = json.loads(row['result'])['algorithm']
                out['passed'] += status == '通过'
                out['failed'] += status == '失败'
                out['completed'] += 1
            return out

    @staticmethod
    def _repair_target(db,batch):
        """逐边核对停派链。编号递增排除环，未知、缺失和未复核的终点继续拦截。"""
        pending=[]
        for row in db.execute("""SELECT s.slot,s.result,f.review,r.slot child,r.result outcome,
                   r.batch child_batch,r.kind,r.cid,r.side,s.cid expected,s.side version,t.original,
                   EXISTS(SELECT 1 FROM attempts a WHERE a.slot=s.slot AND a.result=s.result
                       AND a.id=json_extract(s.result,'$.run_id')) source_matched,
                   EXISTS(SELECT 1 FROM attempts a WHERE a.slot=r.slot AND a.result=r.result
                       AND a.id=json_extract(r.result,'$.run_id')) matched
                FROM slots s LEFT JOIN formal_repairs f ON f.original=s.slot
                LEFT JOIN slots r ON r.slot=f.retry LEFT JOIN retests t ON t.slot=r.slot
                WHERE s.batch=? AND (json_extract(s.result,'$.halt') IS NOT NULL OR f.retry IS NOT NULL)
                ORDER BY s.slot""",(batch,)):
            source=json.loads(row['result'] or '{}')
            if not (source.get('halt') and row['source_matched'] and row['review'] and row['review'].strip()
                    and row['child_batch']==batch and row['kind']=='retest'
                    and row['child']>row['slot']==row['original'] and row['cid']==row['expected']
                    and row['side']==row['version']):
                raise ValueError(str(source.get('halt') or '复测关联异常')+'，须先复核修复结果')
            if row['outcome'] is None:
                pending.append(row['child'])
                continue
            outcome=json.loads(row['outcome'])
            if not row['matched'] or not (outcome.get('halt') or
                    outcome.get('platform')=='通过' and outcome.get('audit')=='verified'
                    and outcome.get('locked') and outcome.get('executed') and outcome.get('storage')):
                raise ValueError('复测未完整通过平台核验，须先复核修复结果')
        return min(pending) if pending else None

    def _next(self, batch, *, allow_new=True):
        with self.transaction() as db:
            target=self._repair_target(db,batch)
            row = db.execute("""SELECT s.*,c.data,b.stage,b.rules,f.data options,a.id FROM slots s
                JOIN batches b ON b.id=s.batch JOIN configs f ON f.id=b.config
                JOIN conditions c ON c.config=f.id AND c.cid=s.cid
                LEFT JOIN attempts a ON a.slot=s.slot AND a.result IS NULL
                WHERE s.batch=? AND (? IS NULL OR s.slot=?) AND s.result IS NULL AND (a.id IS NOT NULL OR b.stage!='formal'
                    OR json_extract(b.rules,'$.scope') IS NULL
                    OR EXISTS(SELECT 1 FROM formal_scenes x WHERE x.batch=b.id AND x.cid=s.cid))
                ORDER BY a.id IS NULL, EXISTS(SELECT 1 FROM formal_repairs f WHERE f.retry=s.slot) DESC,
                         s.slot LIMIT 1""",
                             (batch,target,target)).fetchone()
            if row is None and target:
                raise ValueError('复测场景未绑定，保持停派')
            if row is None or (not allow_new and not row['id']):
                return
            job = dict(row)
            for key in ('data','options','rules'):
                job[key] = json.loads(row[key])
            job['versions'] = job.pop('options')['versions'][job['side']]
            job['recording'] = 'locked'
            job['recover'] = bool(row['id'])
            if job['stage']=='formal' and job['rules'].get('scope'):
                from formal import bound
                job['formal_scene']=bound(db,batch,job['cid'])
            if not job['recover']:
                job['id'] = uuid.uuid4().hex
                db.execute("""INSERT INTO attempts(id,slot,parent) VALUES(?,?,
                    (SELECT id FROM attempts WHERE slot=? ORDER BY rowid DESC LIMIT 1))""",
                           (job['id'], row['slot'], row['slot']))
            return job

    def _commit(self, job, result, retry=False):
        from campaign_results import OUTCOMES
        if result.get('algorithm') not in OUTCOMES or result.get('platform') not in OUTCOMES:
            raise ValueError('缺平台或算法结果')
        with self.transaction() as db:
            raw = encode(result)
            if db.execute('UPDATE attempts SET result=? WHERE id=? AND slot=? AND result IS NULL',
                          (raw, job['id'], job['slot'])).rowcount != 1:
                raise ValueError('尝试已提交或编号错误')
            if not retry:
                db.execute('UPDATE slots SET result=? WHERE slot=?', (raw, job['slot']))
                if job['kind']=='original':
                    key=(job['batch'],job['cid'],job['side'])
                    rows=db.execute("""SELECT result FROM slots WHERE batch=? AND cid=? AND side=?
                                      AND kind='original'""",key).fetchall()
                    if len(rows)==3 and all(row[0] for row in rows) and len({
                            json.loads(row[0])['algorithm'] for row in rows})>1:
                        db.executemany("""INSERT OR IGNORE INTO slots(batch,cid,side,rep,kind)
                                          VALUES(?,?,?,?,'diagnostic')""",
                                       [(*key,i) for i in range(1,8)])

    def dispatch(self, batch, request, runner, *, limit, reserve, estimate):
        """单台调度器串行运行。进程退出释放文件锁，未提交尝试先查原档再决定是否重试。"""
        if any(type(v) != int or v < 1 for v in (limit, reserve, estimate)) or not request:
            raise ValueError('分批次数、预留字节和单次估算须为正整数，并提供请求编号')
        with self.path.with_suffix('.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('已有批次在运行')
            params = encode([limit,reserve,estimate])
            with self.transaction() as db:
                old = db.execute('SELECT * FROM dispatches WHERE id=?', (request,)).fetchone()
                if old:
                    if (old['batch'],old['params']) != (batch,params):
                        raise ValueError('分派请求编号冲突')
                    return json.loads(old['reply']) if old['reply'] else dict(warning='原请求中断，请续跑')
                info = db.execute('SELECT * FROM batches WHERE id=?',(batch,)).fetchone()
                if not info:
                    raise ValueError('批次不存在')
                self._repair_target(db,batch)
                if info['stage']=='formal' and json.loads(info['rules']).get('scope'):
                    from formal import BATCH, GIB
                    if batch!=BATCH or reserve<50*GIB or estimate<GIB or limit>30:
                        raise ValueError('正式批次、分段或空间预算不符')
                if info['stage']!='batch':
                    rules = admission(db,self.path.parent,info['stage'],self._read(db,info['config']))
                    if encode(rules)!=info['rules']:
                        raise ValueError('准入依据已变化，请重新核验')
                db.execute('INSERT INTO dispatches VALUES(?,?,?,NULL)', (request,batch,params))
                db.execute("UPDATE batches SET warning='' WHERE id=?", (batch,))
            warning = ''
            completed = 0
            while completed < limit:
                free = shutil.disk_usage(self.path.parent).free
                # A published archive may still have its original copy after a power loss.
                # Finish that token without reserving another drive or allocating a new ID.
                allow_new = free >= reserve + estimate
                job = self._next(batch,allow_new=allow_new)
                if not job:
                    if not allow_new:
                        warning = f'剩余空间不足，暂停分派。可用 {free}，需 {reserve+estimate} 字节'
                    break
                result = runner(job)
                if result is None:
                    if not job['recover']:
                        raise ValueError('缺少执行结果')
                    self._commit(job, dict(platform='执行中断',algorithm='执行中断',
                                           reason='上次写入中断，未找到完整锁定档案'), retry=True)
                    continue
                path=self.path.parent/'runs'/job['id']
                # 未完成初始化的残留目录不声明已锁定，必须留在原位置并停派。
                interrupted=(job['stage']=='formal' and result.get('halt') and result.get('locked') is False
                             and result.get('algorithm')==result.get('platform')=='执行中断'
                             and result.get('audit')=='missing' and result.get('executed') is None
                             and path.is_dir() and not (path/'manifest.json').exists())
                if result.get('run_id') != job['id'] or not (result.get('locked') or interrupted):
                    raise ValueError('运行编号或锁定证据缺失，暂停分派')
                if (job['stage'] in ('pilot','formal') and result.get('audit')=='verified'
                        and not result.get('halt') and result.get('platform')!='执行中断'):
                    from history import read_run
                    from recording_storage import seal
                    run = read_run(self.path.parent/'runs',job['id'])
                    ref = run.manifest.get('campaign',{})
                    if (run.manifest.get('mode')!=job['stage'] or
                            any(ref.get(k)!=job[k] for k in ('batch','slot','kind','cid','rep','side'))):
                        raise ValueError('归档与批次位置不一致')
                    try:
                        result['storage'] = seal(run,reserve)
                    except (OSError,ValueError) as exc:
                        # Keep the attempt pending. Recovery audits the same token before retrying.
                        warning = f'无损归档暂停，保留同一运行编号重试：{exc}'
                        break
                self._commit(job, result)
                completed += 1
                if result.get('halt'):
                    warning = result['halt']
                    break
            reply = dict(completed=completed, warning=warning)
            with self.transaction() as db:
                db.execute('UPDATE batches SET warning=? WHERE id=?', (warning,batch))
                db.execute('UPDATE dispatches SET reply=? WHERE id=?', (encode(reply),request))
            return reply

    def unsupported(self,batch,cid,side,owner,reason,basis):
        if owner not in ('平台','算法') or not reason or not basis:
            raise ValueError('需要能力归属、原因和依据')
        result=dict(algorithm='不支持',platform='不支持' if owner=='平台' else '待判定',
                    owner=owner,reason=reason,basis=basis,executed=False)
        with self.transaction() as db:
            n=db.execute("""UPDATE slots SET result=? WHERE batch=? AND cid=? AND side=?
                AND kind='original' AND result IS NULL
                AND NOT EXISTS (SELECT 1 FROM attempts a WHERE a.slot=slots.slot)""",
                         (encode(result),batch,cid,side)).rowcount
            return n

    def repair_formal(self,slot,token,review):
        """保留原停派。显式复核后只能优先派发同条件复测，完整复测前不恢复其它位置。"""
        with self.transaction() as db:
            return self._repair_formal(db,slot,token,review)

    @staticmethod
    def _repair_formal(db,slot,token,review):
        """内存演练和新副本事务复用同一套关联及优先派发规则。"""
        from formal import BATCH,require
        prior=db.execute("""SELECT s.* FROM slots s JOIN batches b ON s.batch=b.id
            WHERE b.stage='formal' AND s.batch=? AND s.slot=?""",(BATCH,slot)).fetchone()
        outcome=json.loads(prior['result'] or '{}') if prior else {}
        require(outcome.get('halt') and outcome.get('run_id')==token and
                isinstance(review,str) and review.strip(),'须核查原停派记录并提供修复依据')
        require(not db.execute('SELECT 1 FROM formal_repairs WHERE original=?',(slot,)).fetchone(),
                '该次停派已关联复测，须复核末次异常')
        key=(BATCH,prior['cid'],prior['side'])
        n=db.execute("""SELECT coalesce(max(rep),0)+1 FROM slots WHERE batch=? AND cid=? AND side=?
                     AND kind='retest'""",key).fetchone()[0]
        new=db.execute("INSERT INTO slots(batch,cid,side,rep,kind) VALUES(?,?,?,?,'retest')",
                       (*key,n)).lastrowid
        db.execute('INSERT INTO retests VALUES(?,?)',(new,slot))
        db.execute('INSERT INTO formal_repairs VALUES(?,?,?)',(slot,new,review))
        return new

    def retest(self,slot):
        with self.transaction() as db:
            prior=db.execute('SELECT * FROM slots WHERE slot=?',(slot,)).fetchone()
            if not prior or not prior['result'] or prior['kind']!='original':
                raise ValueError('请选择已结束的原始位置')
            key=(prior['batch'],prior['cid'],prior['side'])
            n=db.execute("""SELECT coalesce(max(rep),0)+1 FROM slots
                           WHERE batch=? AND cid=? AND side=? AND kind='retest'""",key).fetchone()[0]
            new=db.execute("""INSERT INTO slots(batch,cid,side,rep,kind) VALUES(?,?,?,?,'retest')""",
                           (*key,n)).lastrowid
            db.execute('INSERT INTO retests VALUES(?,?)',(new,slot))
            return new
