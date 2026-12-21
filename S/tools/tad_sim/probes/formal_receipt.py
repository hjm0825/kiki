"""只读复核已提交位置的正式归档及回放索引，输出独立 JSON。"""
from contextlib import closing
import argparse
import json
from pathlib import Path
import sqlite3

from formal import APPROVAL,BATCH,approved,require
from history import read_run
from module_binding import digest
from recording_storage import STORE,_verify
from retention import _usage


def receipt(state,slot):
    with closing(sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute("""SELECT s.*,a.id,a.parent,a.result attempt,c.data,b.rules,f.seal FROM slots s
              JOIN batches b ON b.id=s.batch JOIN conditions c ON c.config=b.config AND c.cid=s.cid
              JOIN attempts a ON a.slot=s.slot AND json_extract(s.result,'$.run_id')=a.id
              JOIN formal_scenes f ON f.batch=b.id AND f.cid=s.cid
              WHERE b.stage='formal' AND b.id=? AND s.slot=?""",(BATCH,slot)).fetchone()
        previous=None
        if row and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='formal_prior_bindings'").fetchone():
            previous=db.execute("SELECT data,seal FROM formal_prior_bindings WHERE token=?",(row['id'],)).fetchone()
            if previous:
                require(digest(json.loads(previous['data']))==previous['seal'],'历史场景绑定损坏')
    require(row and row['attempt']==row['result'],'未提交或尝试结果不匹配')
    outcome=json.loads(row['result'])
    condition=json.loads(row['data'])
    rules=json.loads(row['rules'])
    require(not outcome.get('halt') and 'review' in outcome,'停派位置须按异常凭证复核')
    require(outcome.get('storage') and outcome['audit']=='verified' and outcome['locked'],'未封存')
    require(rules['scope']==APPROVAL and digest(approved(state)[3]['metrics'])==digest(rules['metrics']),
            '规则摘要')
    chain=state/'prior-archives.json'
    roots=[state]+([Path(k) for k in json.loads(chain.read_bytes())] if chain.exists() else [])
    base=next((s for s in roots if (s/'runs'/row['id']/STORE).is_dir()),None)
    require(base is not None,'缺少归档')
    run=read_run(base/'runs',row['id'])
    manifest=run.manifest
    ref=manifest['campaign']
    info=manifest['formal']
    from formal_transition import admission_matches
    with closing(sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        require(admission_matches(db,row['id'],rules['evidence'],info['admission']),'发车时的准入依据')
    require(all(row[key]==ref[key] for key in ('slot','batch','kind','rep','side','cid')) and
            digest(condition)==ref['cid']==info['condition_sha256'] and info['scope']==APPROVAL and
            info['scene_binding']==(previous or row)['seal'] and rules['plan']==info['plan'] and
            rules['version']==info['rules'],'绑定')
    require(manifest['mode']=='formal' and manifest['recording']=='locked' and run.locked and
            run.status=='complete' and run.audit()['status']=='verified','完整正式档案')
    if 'write_queue' in manifest or 'completion' in outcome:
        from formal_writer import completion
        require(completion(run)==outcome.get('completion'),'正式归档的双流凭证不一致')
    packed=_verify(run.path,run.path/STORE,False)
    require(packed['source_bytes']==outcome['storage']['source_bytes'],'原始容量')
    samples={}
    for ms in sorted(set(outcome['review']['frames'].values())|{0,manifest['last_ms']}):
        sample=run.at(ms,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==ms,'回放帧')
        frame=sample['frame']
        samples[ms]={key:frame[key] for key in ('x','y','speed','target_speed','collision')}
    return dict(run_id=run.run_id,parent=row['parent'],root=base.parents[2].name,campaign=ref,
                condition=condition['id'],result_sha256=digest(outcome),archive_sha256=digest(packed),
                bytes_on_disk=_usage(run.path),replayed=samples,result=outcome)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('slot',type=int)
    args=parser.parse_args()
    print(json.dumps(receipt(args.directory.resolve()/'S/runs/tad-sim',args.slot),
                     ensure_ascii=False,allow_nan=False,indent=2))
