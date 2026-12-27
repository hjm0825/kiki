"""只读核对未关段的五份完整原始记录。仅逐车使用现有 S09 复核，不签发整段结果。"""
import json
from audit_incident import HERE, SOURCE, STATE, QUEUE, digest, digest_file, read, require
from history import read_run
from recovery_review import one


def inspect():
    record, checks = read(HERE/'audit.json'), read(HERE/'capture.json')
    require(checks['audit_sha256']==digest_file(HERE/'audit.json') and checks['allow_continue'] is False,
            '原始逐车核对或来源丢失')
    output=[]
    for item,checked in zip(record['ledger']['new'],checks['cars'][:-1],strict=True):
        p=item['proof']
        n,token=p['slot'],p['token']
        v=read(SOURCE/'verified'/f'position-{n}.json')['result']
        replay=read(SOURCE/'verified'/f'replay-{n}.json')
        run=read_run(STATE/'runs',token)
        first=3901 if n in (3902,3903) else 3919
        require(n==checked['slot']==run.manifest['campaign']['slot'] and run.locked and run.status=='complete'
                and checked['token']==run.run_id==token==replay['token']==v['run_id']
                and digest_file(run.path/'manifest.json')==p['manifest']
                and digest(replay)==p['replay'] and digest(v)==item['original_result']
                and v['audit']=='verified' and v['platform']=='通过' and v['algorithm']=='失败'
                and run.manifest['step_ms']==50 and v['triggered']==v['review']['triggered'] is True,
                '不符合独立回看前提')
        detail=one(first,run,v['review'],replay)
        sweep=v['review']['sweep']
        require(detail['frames']==checked['frames']==sweep['frames']==sweep['intervals']+1
                and not sweep['contacts'] and not sweep['unresolved'] and not checked['moving'],
                '运动、接触或拒控有未决时段')
        stale=[]
        for interval in checked['stale']:
            frames=[]
            for t in range(interval['first'],interval['last']+50,50):
                raw=run.at(t,observed=True)
                f=raw['frame']
                require(raw['status']=='ok' and not raw['gaps'] and f['sim_ms']==raw['sample_ms']==t
                        and f['tracker_reason']=='stale_state','状态过期窗口回读不一致')
                c=f['control']
                frames.append(dict(ms=t,speed=f['speed'],accepted=c['accepted'],brake=c['brake'],
                                   throttle=c['throttle'],reason=c['reason'],task=f['outputs']['applied_task']))
            moving=[f for f in frames if abs(f['speed'])>.05]
            stale.append(dict(interval=interval,frames=len(frames),digest=digest(frames),
                              first=frames[0],last=frames[-1],moving=moving,
                              first_low=next((f for f in frames if abs(f['speed'])<=.05),None)))
        output.append(dict(slot=n,group=first,token=token,original_result=item['original_result'],
                           stale=stale,sweep=sweep,wrong_restart=v['verdicts'].get('wrong_restart'),
                           **detail))
    require([v['slot'] for v in output]==QUEUE[:5],'增量复核位置错配')
    return dict(diagnostic_only=True,allow_continue=False,source=SOURCE.name,
                capture_sha256=digest_file(HERE/'capture.json'),observations=output)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
