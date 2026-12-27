"""从原日志独立复核路径无效的具体位置，逐序号对账 S09 报文清单。"""
import json
import re
import sys

from probes.formal_lp_result_check import CONTROL,PLAN,PILOT,ROOT,digest,digest_file,logs,open_log,parse,read_run,require

END = re.compile(r'ERRORCODE034 \[障碍检测路径无效\].*effective_size=(\d+), near_idx=(\d+)')


def audit(lines):
    pending,rows,tail = [],[],[]
    def watch():
        for line in lines:
            if 'ERRORCODE034' in line:
                m = END.search(line)
                require(m and not pending and int(m[1])==int(m[2])+1,'路径末点无法确认')
                pending.append(int(m[1]))
            if pending and '[onPlanningInput] 发布PlanningResult:' in line:
                plan = re.search(r'error=(0|100), plan_status=1\b',line)
                require(len(pending)==1 and plan,'规划返回不匹配')
                tail.append((pending.pop(),int(plan[1])))
            if '[规划保持]' in line:
                require(tail,'缺失规划发布')
                pending.append(tail.pop())
                require(len(pending)==1 and re.search(r'reason=3\b',line),'保持原因不符')
                pending.append(3)
            if '[publishControlResult]' in line:
                m = CONTROL.search(line)
                require(not tail and m and (len(pending)==2 if m[2]=='100' else not pending),'末点和返回值无法配对')
                if pending:
                    rows.append((int(m[3]),pending[0]))
                    pending.clear()
            yield line
    seq = parse(watch())
    require(not pending and all((ok and code==0 and raw is None) or
            (not ok and code==raw and raw in (4,100)) for ok,code,raw in seq),'存在未解释的返回')
    return seq,rows,tail


def check(path):
    obj = json.loads(path.read_bytes())
    require(obj['plan']==PLAN and {v['slot'] for v in obj['records']}==set(range(1,30))-{19,27}
            and len(obj['records'])==27,'范围变化')
    records = []
    for v in obj['records']:
        run = read_run(ROOT.parent/PILOT/'runs',v['token'])
        require(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==v['slot']
                and digest_file(run.path/'manifest.json')==v['manifest'],'录制不匹配')
        def lines():
            for f in logs(run.path,'glog/*/local_path_planner/local_path_planner_2*'):
                with open_log(run.path,f) as stream:
                    yield from stream
        seq,rows,tail = audit(lines())
        require(digest(seq)==v['sequence_digest'] and len(seq)==v['total'],'日志变化')
        if v['slot'] in (25,26,29):
            failures = v['detail']['failure']
            require([(f['sequence'],f['error']) for f in failures]==
                    [(i,code) for i,(ok,code,_) in enumerate(seq,1) if not ok],'遗漏失败报文')
        records.append(dict(slot=v['slot'],planning_only=[dict(effective_size=n,error=e) for n,e in tail],terminal_index_by_sequence=[
            dict(sequence=i,near_idx=n-1,effective_size=n,planning_error=e) for i,(n,e) in rows]))
    return dict(plan=PLAN,records=records,source=digest_file(path),formal_executed=0)


if __name__=='__main__':
    from pathlib import Path
    print(json.dumps(check(Path(sys.argv[1])),indent=2))
