"""对已提交位置复查封存与桌面回放帧。只在指定的独立目录追加核验凭证。"""
import argparse
from copy import copy
import json
from pathlib import Path
import time

from control import Control
from formal import digest, require
from formal_archive import Catalog
from formal_gate import DOCS
from probes.formal_receipt import receipt
from probes.isolated import ROOT


def timeline(result,proof):
    points={'start':0,'last':result['last_ms']}
    if result.get('ms') is not None:
        points['result']=result['ms']
    if result.get('algorithm')=='失败':
        require('result' in points and result['reason'],'失败位置缺原因或时刻')
    for name,metric in result['metrics'].items():
        if metric.get('ms') is not None:
            points['metric.'+name]=metric['ms']
    for name,stamp in result.get('review',{}).get('frames',{}).items():
        points['review.'+name]=stamp
    for i,item in enumerate(proof.get('control_rejections',[])):
        points['rejection.'+str(i)]=item['ms']
    if proof.get('kind')=='motion_review':
        import representative_motion_recovery as fault
        require(proof['slot']==652 and proof['original']==fault.TOKEN and digest(result)==fault.RESULT
                and proof['trace']==fault.TRACE and proof['motion_frames']==fault.POINTS,
                '652 运动复算或原始停派不符')
        points.update({'motion.'+k:t for k,t in fault.POINTS.items()})
        points.update({'review.'+k:t for k,t in proof['review_frames'].items()})
    from representative_wait_recovery import BY_SLOT as wait_cases
    if proof.get('kind') in {case.KIND for case in wait_cases.values()} or proof.get('slot') in wait_cases:
        wait=wait_cases.get(proof.get('slot'))
        require(wait is not None and proof.get('kind')==wait.KIND
                and proof['original']==wait.TOKEN and digest(result)==wait.RESULT
                and proof['trace']==wait.TRACE and proof['wait_frames']==wait.POINTS,
                '等待计数停派或分段旁证不符')
        points.update({'wait.'+k:t for k,t in wait.POINTS.items()})
        points.update({'review.'+k:t for k,t in proof['review_frames'].items()})
    if proof.get('kind')=='ld_clock_review' or proof.get('slot')==4238:
        import representative_ld_recovery as ld
        require(proof.get('kind')=='ld_clock_review' and proof['slot']==4238
                and proof['original']==ld.TOKEN and digest(result)==ld.RESULT
                and proof['trace']==ld.TRACE and proof['clock_frames']==ld.POINTS,
                '4238 LD 停派或时钟旁证不符')
        points.update({'ld_clock.'+k:t for k,t in ld.POINTS.items()})
        points.update({'review.'+k:t for k,t in proof['review_frames'].items()})
    require(all(type(t) in (float,int) and 0<=t<=result['last_ms'] and t%50==0 for t in points.values()),
            '关键帧超界或不在 50 ms 时间轴上')
    return {key:int(t) for key,t in points.items()}


def player(catalog):
    # 不启动编辑器、ROS 或仿真服务，只复用桌面原生帧投影。
    service=Control.__new__(Control)
    service.state=catalog.roots[0]
    service.root=service.state.parents[1]
    service.replay_maps={}
    service.recorded_run=catalog.recorded_run
    return service


def replay(catalog,service,token,proof):
    entry=catalog.entries[token]
    result=catalog.results[token]
    require(proof.get('run_id',proof.get('original'))==token and proof['archive_sha256']==entry['archive']
            and proof['result_sha256']==entry['result'],'运行凭证与原始结果不一致')
    run=catalog.recorded_run(token)
    mapping=timeline(result,proof)
    bundle=run.manifest['snapshot']['bundle_id']
    points={}
    for ms in sorted(set(mapping.values())):
        data=service.get('/api/runs/'+token+'/frame',dict(native=['1'],sim_ms=[str(ms)]))
        frame=data.get('frame')
        require(data['status']=='ok' and not data['gaps'] and data['sample_ms']==ms
                and frame and frame['sim_ms']==ms and frame['world']['token']==token
                and data['native']['map']=='site_'+bundle+'.xodr' and len(data['native']['ego'])==3,
                f'{token} 在 {ms} ms 的原生回放身份、地图或帧错误')
        sample={k:frame[k] for k in ('x','y','speed','target_speed','collision')}
        expected=proof.get('replayed',{}).get(str(ms))
        require(expected is None or expected==sample,'与锁定回放凭证不符')
        points[str(ms)]=dict(**sample,native=list(data['native']['ego']))
    return dict(entry=entry,token=token,bundle=bundle,mapping=mapping,samples=points,
                proof=digest(proof),platform=result['platform'],algorithm=result['algorithm'])


def save(path,value):
    with path.open('x') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)


def _history_replay(job):
    token,(catalog,proof)=job
    return token,replay(catalog,player(catalog),token,proof)


def _previous(catalog,inputs):
    from representative_history import checked_map
    jobs=[]
    for token,proof in inputs:
        # 每个读取进程自行重开原始文件和对应地图，仅保留这次运行的已核验条目。
        sub=copy(catalog)
        sub.entries={token:catalog.entries[token]}
        sub.results={token:catalog.results[token]}
        jobs.append((token,(sub,proof)))
    checked=checked_map(_history_replay,jobs)
    require(len(checked)==len(inputs) and all(token==key==data['token']
            and data['entry']==catalog.entries[token] and data['proof']==digest(proof)
            for (key,proof),(token,data) in zip(inputs,checked)), '旧档回放复核错配')
    return checked


def _publish(directory,slot,token,checked):
    # 监测器按文件个数判断旧档是否齐备。写完关闭后才出现目标名，已有凭证绝不覆盖。
    dest=directory/f'replay-{slot}.json'
    temp=dest.with_suffix('.pending')
    save(temp,checked)
    dest.hardlink_to(temp)
    temp.unlink()
    print(slot,token,checked['platform'],checked['algorithm'],len(checked['samples']),'帧',flush=True)


def verify(out,directory,*,preflight=False):
    state=out/'S/runs/tad-sim'
    catalog=Catalog(state,ROOT)
    service=player(catalog)
    directory.mkdir(exist_ok=True)
    inputs=[]
    if preflight:
        ticket=json.loads((out/'prepare').read_bytes())
        require(ticket['out']==out.name and ticket['source']==catalog.roots[1].parents[2].name
                and not (out/'dispatch').exists() and not (out/'after.json').exists()
                and all(v['origin']!=out.name for v in catalog.entries.values()),
                '派发前只允许复核已关闭来源的旧档')
    for token,entry in catalog.entries.items():
        slot=entry['slot']
        dest=directory/f'replay-{slot}.json'
        name=f'position-{slot}.json'
        file=ROOT.parent/DOCS/'formal'/name
        if not file.exists():
            file=directory/name
        if not file.exists():
            source=catalog.recorded_run(token).path.parents[1]
            # 旧档按该车当时所属的隔离目录读取，绝不从下轮的场景绑定拼凭证。
            prior=source.parents[2]/'verified'/name
            if prior!=file and prior.is_file():
                proof=json.loads(prior.read_bytes())
                require(proof.get('original',proof.get('run_id'))==token
                        and proof['result_sha256']==entry['result']
                        and proof['archive_sha256']==entry['archive'],'既有凭证与来源不符')
                save(file,proof)
        if dest.exists():
            old=json.loads(dest.read_bytes())
            require(old['entry']==entry and old['token']==token and old['proof']==digest(json.loads(file.read_bytes())),
                    '已核对记录发生变化')
            continue
        if not file.exists():
            if catalog.results[token].get('halt'):
                from formal_incident import evidence
                source=catalog.recorded_run(token).path.parents[1]
                proof=evidence(source,slot)
            else:
                proof=receipt(state,slot)
            save(file,proof)
        proof=json.loads(file.read_bytes())
        if preflight:
            inputs.append((token,proof))
        else:
            _publish(directory,slot,token,replay(catalog,service,token,proof))
    if inputs:
        # 先收齐并退出所有进程，最后才由本进程发布。调度器在文件数齐备前不能派车。
        checked=_previous(catalog,inputs)
        require(not (out/'dispatch').exists(),'旧档核对结束前已派车')
        for token,data in checked:
            _publish(directory,catalog.entries[token]['slot'],token,data)
    return len(catalog.entries)


def pending_seal(rows):
    """拒控结果先入账，异常原件封存成功后才会有拒控留档事件。"""
    for row in reversed(rows):
        if row['event']=='拒控留档':
            return False
        if row['event']=='归档对账':
            return '运动中拒控或任务错配' in (row['result'].get('warning') or '')
    return False


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--follow',action='store_true',help='随本轮派车核对，暂停或停派后退出')
    args=parser.parse_args()
    out=args.directory.resolve(strict=True)
    dest=args.output.resolve()
    require(dest.parent==out and dest.name=='verified','仅写入本轮独立核验目录')
    prior=None
    while True:
        rows=[json.loads(line) for line in (out/'progress.jsonl').read_text().splitlines()
              if line.endswith('}')]
        latest=next(v for v in reversed(rows) if v['event'] not in ('磁盘','磁盘预警'))
        end=latest['event'] in ('异常','停派','暂停','本段结束') or (out/'after.json').exists()
        marker=sum(v['event']=='归档对账' for v in rows)
        if end or not args.follow or (prior!=marker and not pending_seal(rows)):
            preflight=(args.follow and prior is None and not end and not marker and
                       latest['event']=='预检通过' and (out/'prepare').is_file() and
                       not (out/'dispatch').exists() and
                       json.loads((out/'prepare').read_bytes()).get('budget_format')==2)
            count=verify(out,dest,preflight=preflight)
            prior=marker
        if end or not args.follow:
            print('已核验',count,'次实录',flush=True)
            return
        time.sleep(10)


if __name__=='__main__':
    main()
