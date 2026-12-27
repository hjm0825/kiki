"""只读比较已关闭的发车实现、运行环境和当前静障校验。无迁移写入或登记授权。"""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

import formal
from formal import BATCH,PLAN,digest,require
from formal_archive import Catalog,ReadLedger
import formal_scene
from probes.formal_migration_check import world
from probes.isolated import ROOT
from release_store import digest_file


def source_files(source):
    """只解析字面量名单，不加载旧目录中的 Python 模块。"""
    node, = [f for f in ast.parse(source).body if isinstance(f,ast.FunctionDef) and f.name=='implementation']
    require(not node.decorator_list and len(node.body)==3 and
            ast.unparse(node.body[0])=='root = Path(__file__).parent' and
            ast.unparse(node.body[2])=="return digest({key: hashlib.sha256((root / (key + '.py')).read_bytes()).hexdigest() for key in sources})",
            '未知实现摘要算法')
    assign = node.body[1]
    require(isinstance(assign,ast.Assign) and len(assign.targets)==1 and ast.unparse(assign.targets[0])=='sources'
            and isinstance(assign.value,ast.List),'实现名单须是直接字面量')
    keys = ast.literal_eval(assign.value)
    require(all(type(k) is str and re.fullmatch(r'(?:probes/)?[a-z_0-9]+',k) for k in keys)
            and len(keys)==len(set(keys)) and 'formal' in keys,'重复、越界或缺少登记模块')
    return keys


def module_files(root,source):
    """用独立路径枚举复算新版摘要。仅识别已审定的算法结构，绝不执行待检查的源码。"""
    folder=root/'tools/tad_sim'
    node,=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='implementation']
    if hashlib.sha256(ast.dump(node).encode()).hexdigest()!='fefa2695f4aebf4c76ed97786d83d6a29e68ae03ad8154908e90d3ed177129fe':
        return {k:folder/(k+'.py') for k in source_files(source)}
    files={}
    for subdir in ('tools/tad_sim','tools/tad_sim/probes','adapter','maps'):
        for path in (root/subdir).iterdir():
            if (path.suffix!='.py' or path.name.startswith('test_') or
                    subdir.endswith('/probes') and path.name.startswith('representative_')):
                continue
            files[path.relative_to(root).as_posix()]=path
    require({'tools/tad_sim/formal.py','tools/tad_sim/representative_evidence.py',
             'tools/tad_sim/probes/formal_server.py','adapter/tad_ros_runtime.py',
             'maps/pilot_yard.py'}<=files.keys(),'新版复核目录缺项')
    return files


def version(root):
    folder = root/'tools/tad_sim'
    files=module_files(root,(folder/'formal.py').read_text())
    require(all(p.resolve(strict=True)==p and p.is_file() for p in files.values()),'发车实现文件指向其他目录')
    stamps = {k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in files.items()}
    environment,inputs = world(root)
    from representative_transition import PILOT
    subset=[(k,v) for k,v in inputs.items() if k not in PILOT]
    return dict(implementation=digest(stamps),environment=environment,modules=stamps,inputs=inputs,
                other=hashlib.sha256(json.dumps(subset).encode()).hexdigest())


def reconcile(old,live,record,original,current,migration=None):
    allowed=formal.continued(old,live)
    if not allowed and migration is not None:
        from representative_transition import require_pinned
        scope=require_pinned(migration)['scenes'][old['frozen_cid']]
        allowed=(scope['records'].get(record['run_id'])==digest(old) and
                 live==dict(old,implementation=current['implementation'],checked=scope['after']))
    require(old['implementation']==original['implementation'] and live['implementation']==current['implementation']
            and allowed,'历史实现或允许的绑定关系不一致')
    snap = dict(record['snapshot'])
    key='environment' if snap.get('bundle_id',formal_scene.BUNDLE)==formal_scene.BUNDLE else 'other'
    require(snap['environment_sha256']==original[key],'实际发车环境不符')
    snap['scene_digest'] = snap.pop('native_scene_digest')
    require(old['checked']==[digest([record['binding'],snap])],'发车快照不符')
    snap['environment_sha256'] = current[key]
    require(live['checked']==[digest([record['binding'],snap])],'仅代入当前环境后与已封存绑定不符')


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅可读已关闭且原件保护一致的来源')
    state = closed/'S/runs/tad-sim'
    dbpath = state/'batches.sqlite'
    before = digest_file(dbpath)
    catalog = Catalog(state,ROOT)
    rows,candidates,_,_ = formal.approved(state)
    by_cid = {digest(r):r for r in rows}
    current = version(ROOT)
    require(current['implementation']==formal.implementation() and current==version(closed/'S'),
            '当前实现、环境与关闭副本不同，停止兼容性核对')
    with ReadLedger(state).transaction() as db:
        live = {}
        for cid,data,seal in db.execute('SELECT cid,data,seal FROM formal_scenes WHERE batch=?',(BATCH,)):
            entry = json.loads(data)
            require(cid==entry['frozen_cid'] and seal==digest(entry) and cid not in live,'绑定表封印或条件')
            formal.check_binding(by_cid[cid],entry,candidates)
            live[cid] = entry
        past = {}
        for token,data,seal in db.execute('SELECT token,data,seal FROM formal_prior_bindings'):
            entry = json.loads(data)
            require(digest(entry)==seal and token in catalog.entries and token not in past,'孤立或重复历史绑定')
            past[token] = entry
        executed = {r[0] for r in db.execute("SELECT id FROM attempts WHERE json_extract(result,'$.executed')=1")}
        require(executed==catalog.entries.keys() and not db.execute(
            'SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'已执行尝试缺失或存在未决尝试')
    roots = {p.parents[2].name:p.parents[1] for p in catalog.roots}
    from representative_transition import NAME,read_proof
    migration=next((read_proof(p) for p in catalog.roots if (p/NAME).is_file()),None)
    versions = {}
    records = []
    for token,meta in catalog.entries.items():
        source = meta['origin']
        if source not in versions:
            versions[source] = version(roots[source])
        original = versions[source]
        run = catalog.recorded_run(token)
        m = run.manifest
        cid = meta['campaign']['cid']
        old = past.get(token,live[cid])
        require(digest(old)==m['formal']['scene_binding'] and old['frozen_cid']==cid,'当次发车封印')
        reconcile(old,live[cid],m,original,current,migration)
        info = formal_scene.validate(m['snapshot'],m['binding'],by_cid[cid])
        require(all(m['formal'].get(k)==v for k,v in info.items()),'现有静障校验与旧执行信息不一致')
        records.append(dict(token=token,cid=cid,slot=meta['slot'],kind=meta['campaign']['kind'],origin=source,
                            manifest=meta['manifest'],archived=meta['archive'],prior=token in past,
                            old_seal=digest(old),current_seal=digest(live[cid])))
    require(before==digest_file(dbpath) and current==version(ROOT),'对照期间发生改变')
    return dict(plan=PLAN,source=closed.name,database=before,current=current,
                versions={k:{m:v[m] for m in ('implementation','environment')} for k,v in versions.items()},
                scenes=len(live),without_execution=sorted(live.keys()-{r['cid'] for r in records}),
                kinds=Counter(r['kind'] for r in records),records=records,formal_executed=0,
                scope='已关闭库的历史绑定与当前实现只读兼容性，不认可任何未来变动或签发迁移许可。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
