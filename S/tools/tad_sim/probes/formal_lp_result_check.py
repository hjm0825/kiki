"""用关闭试跑交叉核对 LP 计算快照与实际轨迹。不给自然返回值标注人工故障。"""
from collections import Counter,defaultdict
import json
from pathlib import Path
import re

from formal import PLAN,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from recording_storage import logs,open_log
from release_store import digest_file

RESULT = '/local_planner/planning_result'
CONTROL = re.compile(r'发布CONTROL_STAGE: success=([01]), error_code=(-?\d+), sequence=(\d+)')


def parse(lines):
    seq = []
    pending = None
    for line in lines:
        if '[onDeciderOutput]' in line and 'computeVelocityCommands失败, 已发布零速轨迹:' in line:
            require(pending is None,'重复失败记录')
            pending = int(re.search(r'error_code=(-?\d+)',line)[1])
        if '[publishControlResult]' in line:
            match = CONTROL.search(line)
            require(match is not None,'控制层返回格式变化')
            success,code,i = map(int,match.groups())
            require(i==len(seq)+1 and (pending is None or not success and code==pending),
                    '计算序号或错误码不一致')
            seq.append((bool(success),code,pending))
            pending = None
    require(seq and pending is None,'缺失控制层返回')
    return seq


def read(run):
    def lines():
        for f in logs(run.path,'glog/*/local_path_planner/local_path_planner_2*'):
            with open_log(run.path,f) as log:
                yield from log
    return parse(lines())


def evidence(run,seq):
    from first_wire import TRAJ,stamp
    from pilot_readback import decode
    from formal_dock_control import stamp as tracked
    controls,plans,seen = {},{},defaultdict(list)
    status = {}
    for f in run.frames({'decision','world','motion','plan','control','wire:'+RESULT,'wire:'+TRAJ}):
        t = f['sim_ms']
        require(f['world']['token']==run.run_id and t==f['sdk_ms'],'时钟或场次错配')
        for topic in (RESULT,TRAJ):
            for rec in f.get('wire',{}).get(topic,[]):
                require(rec['source']=='S.rx' and rec['observed_sdk_ms']<=t,'原始接收路径')
                msg = decode(rec)
                if topic==RESULT and msg.result_stage!=msg.CONTROL_STAGE:
                    continue
                at = stamp(msg.compute_stamp if topic==RESULT else msg.header.stamp)-rec['clock_origin_ms']
                require(at%50==0 and 0<=at<=t,'规划时间戳')
                if topic==RESULT:
                    i = msg.compute_sequence
                    require(i not in controls and msg.compute_result_valid and 1<=i<=len(seq)
                            and seq[i-1][:2]==(msg.compute_success,msg.error_code),'控制计算和日志不符')
                    controls[i] = (int(at),t)
                else:
                    points = msg.trajectory.points
                    require(at not in plans,'重复轨迹戳')
                    plans[int(at)] = dict(received=t,count=len(points),
                        zero=bool(points) and all(p.longitudinal_velocity_mps==0 for p in points),
                        command=msg.task_type.command,estop=msg.estop_command.command)
        if f.get('plan_ms') is not None:
            status.setdefault(f['plan_ms'],f['plan_status'])
        out,ctl = f['outputs'],f['control']
        tr = out.get('tracker')
        if tr and ctl['accepted'] and tr['sequence']==ctl['sequence'] and tr.get('trajectory_stamp'):
            require(tr['task_id']==out['applied_task']==run.run_id+'/1' and
                    tr['scene_epoch']==f['world']['epoch'],'控制身份')
            at = tracked(tr['trajectory_stamp'],out['clock_origin_ms'])
            if at>=0:
                seen[at].append(dict(ms=t,reason=tr['reason'],target=tr['target_speed'],
                                     sequence=tr['sequence'],brake=ctl['brake'],speed=f['speed']))
    require(set(controls)==set(range(1,len(seq)+1)) and len({x[0] for x in controls.values()})==len(seq),
            '控制层序号或时刻缺失')
    matched(controls,plans)
    failures = []
    for i,(success,code,raw) in enumerate(seq,1):
        if success:
            continue
        at,t = controls[i]
        require(raw==code and at in plans,'无对应零速轨迹发布记录')
        failures.append(dict(sequence=i,at_ms=at,received=t,error=code,trajectory=plans[at],
                             platform=status.get(at),accepted=seen[at]))
    validated(failures)
    return dict(results=len(controls),trajectories=len(plans),failure=failures)


def matched(controls,plans):
    require(len(controls)==len(plans) and set(plans)=={a for a,_ in controls.values()},'规划与轨迹时间戳未全覆盖')


def validated(failures):
    seen = set()
    for f in failures:
        tr = f['trajectory']
        require(tr['count']>0 and tr['zero'] and f['platform']=='protective' and f['accepted'],
                '失败样本无完整零速及采纳证据')
        for c in f['accepted']:
            require(c['sequence'] not in seen and c['target']==0 and c['brake']==1 and
                    c['ms']>=tr['received']>=f['at_ms'],'采纳时序或制动不符')
            seen.add(c['sequence'])


def check():
    root = ROOT.parent/PILOT/'runs'
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'试跑复核摘要')
    records = []
    for token,item in sorted(reviews.items(),key=lambda x:x[1]['slot']):
        slot = item['slot']
        if slot in (19,27):
            continue
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'未关闭试跑')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and run.manifest['mode']=='pilot' and
                run.manifest['campaign']['slot']==slot and item['audit']=='verified','试跑锁定或位置')
        seq = read(run)
        detail = evidence(run,seq) if slot in (25,26,29) else None
        records.append(dict(slot=slot,token=token,manifest=digest_file(run.path/'manifest.json'),
                            condition=item['config']['condition_sha256'],total=len(seq),sequence_digest=digest(seq),
                            returned=Counter(f'{int(ok)}/{code}' for ok,code,raw in seq),
                            outcome=run.outcome['status'],detail=detail))
    require(len(records)==27 and sum(v['detail'] is not None for v in records)==3,'历史试跑范围')
    return dict(plan=PLAN,records=records,formal_executed=0,
                scope='27 份可回读试跑日志和 3 份 S09 接收报文。未注入 Q27.4 故障。')


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2,allow_nan=False))
