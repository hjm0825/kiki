"""在新 TAD Sim 副本浏览已退出的正式批次，不复制、修改或删除来源录制。"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from xml.etree.ElementTree import ParseError

from batch_api import request as batch_request
from control import Control, DesktopServer, Handler
from ego_config import encode
from formal import BATCH, digest, require
from formal_archive import Catalog
from probes.isolated import ROOT, protected, stage
from release_store import digest_file


def source(folder,root):
    require(folder.parent==root/'runs' and folder.resolve(strict=True)==folder,'隔离目录')
    state=folder/'S/runs/tad-sim'
    require(json.loads((folder/'before.json').read_bytes())==json.loads((folder/'after.json').read_bytes()),
            '须先暂停、退出并复核原库')
    from representative_budget import new_copies
    if (root/'runs/s-q11-dwv8dk5j/after.json').is_file() and folder in new_copies(root):
        proof = root.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal'/(
            'checkpoint-R1-'+folder.name+'.json')
        receipt = json.loads(proof.read_bytes())
        require(receipt['source']==folder.name and receipt['representative']['ticket']==digest(
                json.loads((folder/'prepare').read_bytes())) and receipt['pending_attempts']==0 and
                receipt['before_after_equal'] and not receipt['services'] and
                'S/runs/tad-sim/batches.sqlite' in receipt['sha256'] and len(receipt['sha256'])==6
                and all(digest_file(folder/k)==v for k,v in receipt['sha256'].items()),'代表批次未关闭或来源变化')
    return state


def account(folder, point):
    from representative_budget import Capacity,new_copies
    if not (ROOT/'runs/s-q11-dwv8dk5j/after.json').is_file() or folder not in new_copies(ROOT):
        return
    from probes.representative_run import latest,SELECTION
    current, _, used = latest()
    ticket = dict(source=current.name,used_ns=used,selection=SELECTION)
    capacity = Capacity(ROOT,ticket)
    status = capacity.check(point,used)
    if point=='回放副本前':
        require(not status['stop'], status['stop'] or '回放副本空间不足')
    return capacity.last


def review_snapshot(root,name,proof):
    """只允许同一关闭批次的未签认快照，固定六份报告和核验清单的文件摘要。"""
    require(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+',name),'点验快照名')
    base=root.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal'/name
    manifest=base/'verification.json'
    require(manifest.resolve(strict=True)==manifest,'点验快照位置')
    raw=manifest.read_bytes()
    v=json.loads(raw)
    require(v['source']==proof['folder'] and v['ledger']==proof['ledger'] and v['batch']==BATCH
            and v['signed_off'] is False and set(v['files'])=={k+'.json' for k in
            '基线总览 九类专项 失败用例 能力缺口 稳定性 基线版本'.split()},'点验快照与台账不符')
    for filename,expected in v['files'].items():
        path=base/'reports'/filename
        require(path.resolve(strict=True)==path and digest_file(path)==expected,'点验报告变化 '+filename)
    return dict(snapshot=name,sha256=hashlib.sha256(raw).hexdigest(),files=v['files'])


def check_review(out,proof):
    require(json.loads((out/'viewer.json').read_bytes())==proof,'点验副本凭证变化')
    for folder in (out,out.parent/proof['folder']):
        path=folder/'S/runs/tad-sim/batches.sqlite'
        require(path.resolve(strict=True)==path and digest_file(path)==proof['ledger'] and
                not any(Path(str(path)+s).exists() for s in ('-wal','-journal')),'点验台账变化')
    bound=proof['review']
    require(review_snapshot(out.parents[1],bound['snapshot'],proof)==bound,'点验快照已变更')
    return digest([out.name,proof])


def create(folder,snapshot=None):
    from formal_stage import check_copy_space
    guard = (ROOT/'runs/Q28-R1.lock').open('a')
    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.set_inheritable(guard.fileno(),True)
    before=protected()
    require(not before['services'],'已有仿真服务')
    src=source(folder,ROOT)
    file=src/'batches.sqlite'
    proof=dict(folder=folder.name,ledger=digest_file(file))
    if snapshot is not None:
        proof['review']=review_snapshot(ROOT,snapshot,proof)
    catalog=Catalog(src,ROOT)
    require(catalog.entries,'尚无正式实录')
    proof['catalog']=digest(catalog.entries)
    copies=[src/k for k in ('maps','sites','scene-snapshots','formal-evidence')]
    check_copy_space(ROOT/'runs',*copies,file,ROOT/'tools',ROOT/'adapter',ROOT/'maps',
                     ROOT/'runs/tad-sim/modules/P1_Planning',ROOT/'runs/tad-sim/modules/C1_Control')
    budget = account(folder,'回放副本前')
    out=Path(tempfile.mkdtemp(prefix='s-replay-',dir=ROOT/'runs'))
    print(out,flush=True)
    (out/'before.json').write_text(json.dumps(before,ensure_ascii=False))
    work=stage(out)
    state=work/'runs/tad-sim'
    if budget:
        proof['budget']=budget
    (out/'viewer.json').write_text(json.dumps(proof))
    shutil.copyfile(file,state/file.name)
    shutil.copyfile(src/'formal-source.gz',state/'formal-source.gz')
    for src_dir in copies:
        shutil.copytree(src_dir,state/src_dir.name,symlinks=True)
    launcher=(ROOT/'start.sh').read_text()
    marker='"$python" tools/tad_sim/control.py'
    require(launcher.count(marker)==1,'启动入口')
    server='PYTHONPATH="$root/tools/tad_sim:$PYTHONPATH" "$python" tools/tad_sim/probes/formal_replay.py'
    (work/'start.sh').write_text(launcher.replace(marker,server))
    (work/'start.sh').chmod(0o755)
    os.chdir(out)
    os.environ.pop('PYTHONPATH',None)
    os.environ.update(HOME=str(out/'home'),XDG_RUNTIME_DIR=str(out/'runtime'),TMPDIR=str(out/'tmp'),
                      ROS_LOG_DIR=str(out/'ros'),ROS_DOMAIN_ID='71',ROS_LOCALHOST_ONLY='1',
                      PYTHONDONTWRITEBYTECODE='1')
    with (out/'desktop.log').open('xb') as log:
        os.dup2(log.fileno(),1)
        os.dup2(log.fileno(),2)
    os.execv('./S/start.sh',['./S/start.sh','--debug-port','8791'])


class Viewer(Control):
    review=None
    verified_review=None

    def recorded_run(self,ident):
        return self.catalog.recorded_run(ident)

    def get(self,path,query):
        if path=='/api/runs':
            return dict(runs=self.listings,error=self.play_error,readonly=True)
        return super().get(path,query)

    def browse(self,path,body):
        op=body.get('action')
        if path=='/api/v2/batches' and (op=='list' or op in ('progress','report','export')
                                        and body.get('batch')==BATCH):
            if self.review and op=='report':
                key=check_review(*self.review)
                if self.verified_review==key==body.get('if_review'):
                    return dict(unchanged=key)
            data=batch_request(self,body)
            if op=='list':
                if self.review:
                    out,proof=self.review
                    data['review']=digest([out.name,proof])
                return dict(data,readonly=True)
            if self.review and op=='report':
                files={name+'.json':hashlib.sha256((encode(dict(batch=BATCH,report=name,data=value))+'\n')
                                                   .encode()).hexdigest() for name,value in data.items()}
                require(files==self.review[1]['review']['files'],'本机报告与点验快照不符')
                self.verified_review=key
            return data
        if path=='/api/scenes/initialize' and body=={}:
            return self.initialize_scenes(body)
        if path=='/api/v2/modules' and op=='list':
            return self.module_config(body)
        if path=='/api/v2/scenes' and op in (None,'read'):
            return self.scene_config(body)
        if path=='/api/v2/maps' and op in ('list','read'):
            return self.map_config(body)
        if path=='/api/scenes/geometry' and set(body)=={'id'}:
            return self.scene_geometry(body)
        raise ValueError('正式档案只读，只可查阅、回放或导出报告')


class ReadHandler(Handler):
    def do_POST(self):
        try:
            n=int(self.headers.get('Content-Length','-1'))
            require(self.headers.get_content_type()=='application/json' and 0<n<=65536,'只读查阅请求')
            body=json.loads(self.rfile.read(n))
            require(isinstance(body,dict),'请求对象')
            self.reply(200,self.server.control.browse(self.path,body))
        except (KeyError,ValueError,TypeError,OSError,RuntimeError,sqlite3.Error,ParseError) as exc:
            self.reply(400,dict(error=str(exc)))


def serve(state,data):
    out=ROOT.parent
    require(out.name.startswith('s-replay-') and state.resolve()==ROOT/'runs/tad-sim'
            and os.environ.get('HOME')==str(out/'home') and not (out/'after.json').exists(),'回放副本')
    proof=json.loads((out/'viewer.json').read_bytes())
    original=out.parents[1]
    src=source(original/'runs'/proof['folder'],original)
    require(digest_file(src/'batches.sqlite')==proof['ledger']==digest_file(state/'batches.sqlite'),
            '来源或回放台账变化')
    catalog=Catalog(src,original)
    require(digest(catalog.entries)==proof['catalog'],'回放索引不符')
    with DesktopServer(('127.0.0.1',8786),ReadHandler) as server:
        service=Viewer(ROOT,state,data,'http://127.0.0.1:8302')
        if 'review' in proof:
            check_review(out,proof)
            service.review=(out,proof)
        service.catalog=catalog
        service.listings=catalog.listings()
        server.control=service
        server.serve_forever()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source',type=Path,help='已退出并完成 --check 的正式目录')
    mode.add_argument('--check',type=Path)
    mode.add_argument('--state',type=Path)
    parser.add_argument('--data',type=Path)
    parser.add_argument('--snapshot',help='仅逐项点验时绑定本次已核验快照，例如 snapshot-R1-4159')
    args=parser.parse_args()
    if args.snapshot is not None and not args.source:
        parser.error('--snapshot 仅可配合 --source 使用')
    if args.check:
        from pilot_stage import check
        out=args.check.resolve(strict=True)
        require(out.parent==ROOT/'runs' and out.name.startswith('s-replay-'),'回放副本位置')
        with (ROOT/'runs/Q28-R1.lock').open('a') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX | fcntl.LOCK_NB)
            proof=json.loads((out/'viewer.json').read_bytes())
            original=ROOT/'runs'/proof['folder']
            verified=source(original,ROOT)
            require(digest_file(verified/'batches.sqlite')==proof['ledger'],'来源台账变化')
            if 'review' in proof:
                check_review(out,proof)
            check(out)
            account(original,'回放收尾')
    elif args.source:
        create(args.source.absolute(),args.snapshot)
    else:
        serve(args.state,args.data)
