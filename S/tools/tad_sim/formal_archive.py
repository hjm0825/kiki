"""正式账本和各次隔离目录的只读索引。只收录已提交、已锁定且归档身份一致的运行。"""
from contextlib import closing, contextmanager
import gzip
import json
from pathlib import Path
import re
import sqlite3

from campaign import Ledger
from formal import APPROVAL, BATCH, INITIAL, PLAN, check_plan, digest, require
from formal_precheck import ledger_positions
from formal_transition import admission_matches
from history import read_run
from recording_storage import STORE, index
from release_store import digest_file


def lineage(state, root):
    """来源必须在同一工程，且每个祖先的来源列表恰好是余下的链。"""
    def previous(src):
        chain=src/'prior-archives.json'
        require(not chain.is_symlink(),'归档清单链接')
        return [Path(p) for p in json.loads(chain.read_bytes())] if chain.exists() else []
    require(state.is_relative_to(root/'runs') and state.resolve(strict=True)==state,'当前归档来源')
    sources=[state,*previous(state)]
    require(len(set(sources))==len(sources),'重复的归档来源')
    before=json.loads((state.parents[2]/'before.json').read_bytes())
    for i,src in enumerate(sources):
        require(src.is_absolute() and len(src.parents)>=3,'归档目录格式')
        stage=src.parents[2]
        require(stage.parent==root/'runs' and re.fullmatch(r's-q11-[a-z0-9_]{8}',stage.name)
                and src==stage/'S/runs/tad-sim' and src.resolve(strict=True)==src
                and not (src/'runs').is_symlink() and previous(src)==sources[i+1:],'归档目录或来源顺序')
        if i:
            require(json.loads((stage/'before.json').read_bytes())==before==
                    json.loads((stage/'after.json').read_bytes()),'原库保护不一致')
    return sources


class ReadLedger(Ledger):
    def __init__(self,state):
        self.path=state/'batches.sqlite'
        require(self.path.is_file() and not self.path.is_symlink(),'账本路径')

    @contextmanager
    def transaction(self):
        closed=(self.path.parents[3]/'after.json').is_file()
        if closed:
            require(not any(Path(str(self.path)+k).exists() for k in ('-wal','-journal')),'未合并的原库日志')
        uri=self.path.as_uri()+'?mode=ro'+('&immutable=1' if closed else '')
        with closing(sqlite3.connect(uri,uri=True,timeout=10)) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            yield db


def locate(roots,token):
    require(isinstance(token,str) and re.fullmatch('[0-9a-f]{32}',token),'运行号')
    paths=[p/'runs'/token for p in roots if (p/'runs'/token).exists() or (p/'runs'/token).is_symlink()]
    require(len(paths)==1,'缺少或重复的归档 '+token)
    path=paths[0]
    require(path.is_dir() and path.resolve(strict=True)==path and not (path/STORE).is_symlink()
            and all((path/k).is_file() and not (path/k).is_symlink() for k in
                    ('manifest.json','history.db','sdk-members.json','sdk-execution.json'))
            and not (path/'history.db-journal').exists(),'归档目录或文件不符')
    wal=path/'history.db-wal'
    require(not wal.is_symlink() and (not wal.exists() or wal.stat().st_size==0),'录制日志尚未合并')
    return path


def validate_binding(db,row,m,rules):
    info=m['formal']
    scene=json.loads(row['entry'])
    raw=dict(m['snapshot'])
    if 'native_scene_digest' in raw:
        raw['scene_digest']=raw.pop('native_scene_digest')
    ref={k:row[k] for k in ('batch','slot','kind','rep','side','cid')}
    ref.update(versions=INITIAL,**{k:scene[k] for k in ('scene_id','revision','defaults_revision')})
    require(row['result']==row['attempt'] and ref==m['campaign'] and row['cid']==info['condition_sha256']
            ==scene['frozen_cid']==digest(json.loads(row['condition'])) and info['source']==PLAN
            and info['scene_binding']==row['seal']==digest(scene)
            and [digest([m['binding'],raw])]==scene['checked'] and info['scope']==APPROVAL
            and info['plan']==rules['plan'] and info['rules']==rules['version']
            and admission_matches(db,row['id'],rules['evidence'],info['admission']),'原始条件或历史绑定')
    return ref


def validate(db,row,run,rules):
    result=json.loads(row['result'])
    m=run.manifest
    require(result.get('executed') is True and result['locked'] and result['audit']=='verified'
            and run.run_id==m['request_id']==result['run_id']==row['id'] and run.locked
            and run.status=='complete' and m['mode']=='formal' and m['recording']=='locked'
            and result['frame_count']==m['frame_count'] and result['last_ms']==m['last_ms']
            and m['step_ms']==50 and m['last_ms']==(m['frame_count']-1)*50,'锁定状态、运行号或帧序')
    ref=validate_binding(db,row,m,rules)
    archive=index(run.path/STORE)
    require(archive['run']==run.run_id and archive['manifest']==digest_file(run.path/'manifest.json'),
            '原档索引身份')
    return dict(slot=row['slot'],origin=run.path.parents[4].name,manifest=archive['manifest'],
                result=digest(result),archive=digest(archive),campaign=ref)


class Catalog:
    def __init__(self,state,root):
        self.roots=lineage(state,root)
        self.entries={}
        self.results={}
        self.interruptions={}
        import representative_interruption as interrupted
        with ReadLedger(state).transaction() as db:
            meta,=db.execute('SELECT * FROM batches').fetchall()
            require(meta['id']==BATCH and meta['stage']=='formal','仅接受本批正式记录')
            _,_,approved=check_plan(state,Ledger._read(db,meta['config']))
            rules=json.loads(meta['rules'])
            require(rules==dict(approved,scope=APPROVAL,plan=meta['config'],evidence=rules['evidence']),
                    '原始门限或批次范围')
            slots=json.loads(gzip.decompress((state/'formal-source.gz').read_bytes()))['slots']
            ledger_positions(db,slots,BATCH)
            expected=db.execute("SELECT count(*) FROM slots WHERE json_extract(result,'$.executed')=1").fetchone()[0]
            for row in db.execute("""SELECT s.*,a.id,a.result attempt,c.data AS condition,
                    coalesce(h.data,f.data) entry,coalesce(h.seal,f.seal) seal FROM slots s
                    JOIN attempts a ON a.slot=s.slot AND a.id=json_extract(s.result,'$.run_id')
                    JOIN conditions c ON c.cid=s.cid AND c.config=?
                    JOIN formal_scenes f ON f.cid=s.cid AND f.batch=s.batch
                    LEFT JOIN formal_prior_bindings h ON h.token=a.id
                    WHERE s.batch=? AND json_extract(s.result,'$.executed')=1 ORDER BY s.slot""",
                    (meta['config'],BATCH)):
                token=row['id']
                path=locate(self.roots,token)
                require(token not in self.entries and token not in self.interruptions,'重复运行号')
                case=interrupted.matching(row['slot'],token)
                if case:
                    case.stopped(db)
                    case.verified(root)
                    require(path==root/'runs'/case.SOURCE/case.STATE/'runs'/token,'中断原件目录')
                    validate_binding(db,row,json.loads((path/'manifest.json').read_bytes()),rules)
                    self.interruptions[token]=case.marker()
                    continue
                run=read_run(path.parent,token)
                self.entries[token]=validate(db,row,run,rules)
                self.results[token]=json.loads(row['result'])
            require(len(self.entries)+len(self.interruptions)==expected and
                    list(self.interruptions.values())==[v.marker() for v in interrupted.for_sources(
                        {s.parents[2].name for s in self.roots})],
                    '完整回放、中断与台账覆盖不一致')

    def recorded_run(self,token):
        require(token in self.entries,'未经本批核验的录制')
        path=locate(self.roots,token)
        entry=self.entries[token]
        require(path.parents[4].name==entry['origin'] and digest_file(path/'manifest.json')==entry['manifest']
                and digest(index(path/STORE))==entry['archive'],'清单或归档变化')
        run=read_run(path.parent,token)
        require(run.locked and run.status=='complete','未锁定的录制')
        return run

    def listings(self):
        rows=[self.recorded_run(token).listing() for token in self.entries]
        return sorted(rows,key=lambda r:r['created_utc'],reverse=True)
