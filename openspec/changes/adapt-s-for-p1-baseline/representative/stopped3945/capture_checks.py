"""单独核对本段原生重开、写盘检查、逐车双监测和 3944 的控制回放。"""
import json
from audit_incident import HERE, SOURCE, STATE, QUEUE, digest_file, events, read, require
import audit_capture
import audit_native
import audit_lease
from history import read_run


def inspect():
    audit = read(HERE/'audit.json')
    log = events(SOURCE)
    require(audit['work']['log_sha256']==digest_file(SOURCE/'progress.jsonl') and not audit['allow_continue'],
            '停派记录变化')
    opened = audit_native.inspect(SOURCE.name)
    reviews = audit_capture.writer_reviews(SOURCE,read(SOURCE/'dispatch'),log)
    finished = {x['proof']['slot']:x for x in audit['ledger']['new']}
    cars = []
    for i,start in enumerate(log):
        if start['event']!='开始':
            continue
        n,token = start['slot'],start['token']
        drive,end,seal = log[i-1],log[i+1],log[i+2]
        require(drive['event']=='发车写盘检查' and drive['ok'] and drive['max_ms']<50
                and drive['frames']==200 and drive['ns']<start['ns']<end['ns']<seal['ns']
                and n==end['slot'] and token==end['token'],'采集前后时序错配')
        if n in finished:
            proof = finished[n]['proof']
            # validate_car 只需要本车已验证的五项关联和种类，不生成或补写整段断点。
            item = dict(slot=n,token=token,kind='original',source=SOURCE.name,
                        manifest_sha256=proof['manifest'],replay=proof['replay'])
            car = audit_capture.validate_car(SOURCE,drive,start,end,seal,item)
            run = read_run(STATE/'runs',token)
            require(run.status=='complete' and run.locked and run.manifest['campaign']['slot']==n
                    and run.manifest['frame_count']==car['frames'] and run.manifest['campaign']['kind']=='original'
                    and digest_file(run.path/'manifest.json')==proof['manifest'],'回放身份错配')
            windows,stale = audit_lease.windows(run.frames({'control'}),car['frames'])
            car.update(denied_windows=len(windows),stale=stale,
                       moving=[v for v in windows if v['moving'] or v['braked']])
        else:
            require(n==3945 and end['audit']=='missing','中断范围变化')
            car = dict(slot=n,token=token,platform=end['platform'],algorithm=end['algorithm'],
                       write_ms=drive['max_ms'],audit=end['audit'],
                       pressure=audit_capture.monitor(SOURCE,'pressure',start,end),
                       native=audit_capture.monitor(SOURCE,'native-waits',start,end))
        car['monitor_sha256'] = {k:digest_file(SOURCE/k/f'{n}-{token}.json') for k in ('pressure','native-waits')}
        cars.append(car)
    require([c['slot'] for c in cars]==QUEUE[:2] and len(finished)==1 and len(reviews)==0,'发车数异常')
    return dict(diagnostic_only=True,allow_continue=False,source=SOURCE.name,
                audit_sha256=digest_file(HERE/'audit.json'),writer=reviews,
                native_reopen={k:opened[k] for k in ('folder','stage','old','narrow','selected','reopened',
                                                     'originals','pending_integration','categories','ticket')},
                complete_frames=sum(c['frames'] for c in cars[:-1]),cars=cars)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
