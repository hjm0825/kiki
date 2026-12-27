"""Q26.8 关段后的独立逐车核验。只读原件，不能派发、改判或代替用户签认。"""
import argparse
import json

from audit_capture import capture
import migration_review as migration
from review_index import check, digest, read, sha, EVIDENCE, HERE, source_directory, unique
import wait_cycle_review as cycle
import wait_pause_car as car_check
import wait_pause_review as pause
import wait_retry_4259 as stop


DEPLOYED = '509084d6aa1c3ec97b540c5f4424916b62914fe7998cd93f41fa272041c314b6'
OLD = {4266,4258}
NORMAL = OLD | {stop.NEXT,*stop.DIAGNOSTICS}
PREVIOUS = '89785caee63b6bebf12c71a78050edbc9af6649265c84cfb5c342e5ff0d346ac'


def checkpoint(source):
    return EVIDENCE/f'checkpoint-R1-{source}.json'


def deployed_chain_start(first):
    """用当时实际部署与固定摘要互证。后续工作树已按新票迁移。"""
    root,ticket,ck=first
    check(root.name==ticket['out']==ck['source'] and ticket['implementation']==ck['implementation']
          and digest(ticket)==ck['representative']['ticket'],'验证首副本与登记错位')
    actual=migration.files(root/'S',ticket)
    check(len(actual)==413 and digest(actual)==DEPLOYED,'验证首副本实装与核定版本不符')
    return actual


def review_versions(source):
    """依真实前序链逐副本核对。零车停派不占名额且不得重复迁移或重复登记。"""
    chain = []
    seen = set()
    while source != stop.SOURCE:
        check(source not in seen, '单车票前序成环')
        seen.add(source)
        root = source_directory(source)
        ck = read(checkpoint(source))
        t = read(root/'prepare')
        parent = checkpoint(t['source'])
        check(ck['source']==source==t['out'] and ck['previous']==t['source']
              and ck['representative']['ticket']==digest(t) and t==read(root/'dispatch')
              and ck['implementation']==t['implementation'] and ck['last_event']=='暂停'
              and ck['before_after_equal'] and not ck['services'] and not ck['pending_attempts']
              and t['checkpoint']==sha(parent.read_bytes()), '非同一关闭链、实装或票据')
        chain.append((root,t,ck))
        source = ck['previous']
    check(chain and DEPLOYED and stop.MIGRATION, '未固定实装或无 4259 后续票据')
    chain.reverse()
    origin = source_directory(stop.SOURCE)
    before = migration.files(origin/'S',read(origin/'prepare'))
    expected = deployed_chain_start(chain[0])
    delta = migration.changes(before,expected,source=stop.SOURCE)
    check(len(before)==len(expected)==413 and digest(before)==PREVIOUS and digest(expected)==DEPLOYED
          and delta['adapter/tad_ros_runtime.py']==stop.RUNTIME
          and delta['adapter/recording.py']==stop.RECORDING, '正式实现与隔离、对照或补封版本错配')
    prior = read(checkpoint(stop.SOURCE))
    rows = []
    jobs = []
    for i,(root,t,ck) in enumerate(chain):
        offset = stop.validation_offset(prior,t)
        check(offset==len(jobs) and offset is not None, '单车序号、计次或同版前缀不符')
        slot,kind,rep = stop.VALIDATION[offset]
        added = [r for r in ck['records'] if r['source']==root.name]
        check(len(added)<=1 and len(ck['records'])==stop.PRIOR_RECORDS+offset+len(added)
              and [(r['slot'],r['kind']) for r in added]==([(slot,kind)] if added else [])
              and [(r['slot'],r['rep'],r['cid'],r['token']) for r in ck['last_dispatch']]
                  ==[(slot,rep,stop.CID,r['token']) for r in added],
              '单车票归档、诊断或补测位置不符')
        proof = root/migration.STATE/'representative-migration.json'
        if i==0:
            stop.check_environment(root,t,prior,read(proof))
        else:
            check(not proof.exists() and not proof.is_symlink(), '后续票重复迁移')
        actual = migration.files(root/'S',t)
        check(actual==expected and t['revision']==chain[0][1]['revision']
              and t['implementation']==chain[0][1]['implementation'], '验证期实装或调度不一致')
        jobs.extend(r['slot'] for r in added)
        rows.append(dict(source=root.name,offset=offset,ticket=digest(t),files=digest(actual),
                         dispatched=[dict(slot=r['slot'],token=r['token']) for r in added]))
        prior = ck
    return dict(migration=stop.MIGRATION,expected=DEPLOYED,files=len(expected),copies=rows,
                archived=jobs,signed_off=False)


def incident(root,entry,rec):
    src = source_directory(stop.SOURCE)
    result = entry['result']
    pos = read(EVIDENCE/'position-4259.json')
    trace = read(EVIDENCE/'wait-count-4259.json')
    replay = read(src/'verified/replay-4259.json')
    ready = read(src/'timing/4259.ready')
    check(entry['slot']==rec['slot']==stop.SLOT and entry['kind']==rec['kind']=='diagnostic'
          and entry['rep']==2 and entry['parent'] is None and rec['source']==stop.SOURCE
          and rec['token']==result['run_id']==stop.TOKEN and rec['manifest_sha256']==stop.MANIFEST
          and rec['result_digest']==digest(result)==stop.RESULT and result.get('triggered') is None
          and result['platform']==result['algorithm']=='证据不足' and result['halt'].rstrip().endswith(stop.WARNING)
          and digest(ready)==stop.READY and digest(pos)==stop.PINS['position']==replay['proof']
          and pos==read(src/'verified/position-4259.json') and pos['kind']==stop.KIND
          and digest(trace)==pos['trace']==stop.PINS['trace']
          and digest(replay)==rec['replay']==ready['replay'] and replay==read(root/'verified/replay-4259.json')
          and digest(read(EVIDENCE/'repair-4259.json'))==stop.PINS['repair'], '4259 身份、原判或补封错位')
    stop.check_trace(trace)
    stop.check_replay(pos,trace,replay)
    return dict(slot=stop.SLOT,source=stop.SOURCE,token=stop.TOKEN,trace=digest(trace),result=stop.RESULT,
                platform=result['platform'],algorithm=result['algorithm'],triggered=None,missing_cycle=1822)


def closed(root):
    jobs,doc = pause.closed(root)
    ck = read(checkpoint(root.name))
    prior = read(checkpoint(stop.SOURCE))
    records = unique(ck['records'],'slot')
    old = unique(prior['records'],'slot')
    stop.check_history(old)
    check(all(records.get(n)==r for n,r in old.items()), '历史档案或原判变化')
    bad, = [(e,r) for e,r in jobs if e['slot']==stop.SLOT]
    doc['stopped'].append(incident(root,*bad))
    normal = [(e,r) for e,r in jobs if e['slot']!=stop.SLOT]
    actual = {e['slot'] for e,r in normal}
    registered = root.name!=stop.SOURCE
    children = [link for link in ck['repair_links'] if link['original']==stop.SLOT or link['retry']==stop.NEXT]
    check(children==([stop.LINK] if registered else [])
          and actual==NORMAL.intersection(records) and OLD<=actual and len(normal)==len(actual)
          and set(doc['pending'])==(NORMAL-actual-({stop.NEXT} if not registered else set()))
          and all(r['source']!=stop.SOURCE and
                  (e['slot']!=stop.NEXT or (e['parent'],e['rep'],e['kind'])==(stop.SLOT,3,'retest'))
                  for e,r in normal), '4259 异常、待执行队列、补测与旧档不相容')
    doc['retry4259'] = dict(slot=stop.NEXT,parent=stop.SLOT,registered=registered,executed=stop.NEXT in actual)
    return normal,doc


def terminal_review(run, facts, *, new_monitor):
    """由本车两份控制日志重新切窗。给末帧核验的期望顺序完全来自该窗口。"""
    from recording_storage import open_binary, logs
    from wait_terminal_review import log_window
    from terminal4259.terminal_record import expected_from_cycles, review_terminal
    window=facts['window']
    file,=logs(run.path,'glog/*/move_base/move_base_2*')
    with open_binary(run.path,'native-planning.log') as stream:
        raw=stream.read()
    with open_binary(run.path,str(file.relative_to(run.path))) as stream:
        glog=stream.read()
    check(sha(raw)==window['native_sha256'] and sha(glog)==window['glog_sha256']
          and run.run_id==facts['token'] and run.manifest['campaign']['slot']==facts['slot'],
          '跨车复用了末帧日志、读界或运行号')
    cycles,observed=log_window(raw,glog,window['offset'],tuple(window['wall_bounds_ns']))
    expected=expected_from_cycles(cycles)
    check(digest(observed)==digest(window) and len(cycles)==facts['source_time']['cycles']
          and len(expected)==facts['source_time']['errors']+facts['source_time']['waits'],
          '窗口、预期条数与双日志周期不符')
    receipt=review_terminal(run,facts['dispatch_ms'],expected,new_monitor=new_monitor)
    check(receipt['frames']==facts['frames'] and receipt['last_ms']==facts['end_ms']
          and (not new_monitor or receipt['applicable'] and receipt['listener']['ok']),
          '未覆盖末帧监听交接或与已核帧序不符')
    return receipt


def vehicle(source, slot):
    from history import read_run
    from terminal4259 import geometry
    root = source_directory(source)
    ck = read(checkpoint(source))
    t = read(root/'dispatch')
    prior = read(checkpoint(ck['previous']))
    check(ck['source']==t['out']==source and ck['previous']==t['source']
          and ck['representative']['ticket']==digest(t) and ck['implementation']==t['implementation']
          and slot in NORMAL-OLD and ck['before_after_equal'] and not ck['services']
          and not ck['pending_attempts'] and ck['last_event']=='暂停', '需指定已正常关闭的新部署和本车位置')
    part = capture(root,ck,len(prior['records']),read(EVIDENCE/'checkpoint-103.json')['source'])
    jobs,doc = closed(root)
    (entry,record), = [(e,r) for e,r in jobs if e['slot']==slot]
    car, = [c for c in part['cars'] if c['slot']==slot]
    ready = part['independent_reviews']
    actual = digest(migration.files(root/'S',t))
    check(record['source']==source and car['token']==record['token'] and actual==DEPLOYED
          and car['platform']=='通过' and ready['verified']==len(part['cars']),
          '车次与封闭来源、部署或逐车回执错配')
    validation = part.get('validation')
    versions = None
    if slot in stop.REVIEW_PINS:
        stop.check_successor(prior,ck,t,part['cars'])
        versions = review_versions(source)
        check(validation and validation['basis']==stop.SOURCE and validation['archived']==[slot]
              and validation['origin']=='指定归档次数' and validation['unstarted'] is None
              and versions['archived']==[n for n,_,_ in stop.VALIDATION[:validation['offset']+1]]
              and versions['archived'][-1]==slot, '单车验证顺序或关段不符')
    else:
        check(validation is None and stop.validation_offset(prior,t) is None,
              '不得在连续三张正常票前进入批量')
    result = entry['result']
    sampling = car_check.verify_car(root,EVIDENCE,car,record)
    metrics = car_check.metrics(slot,result,car_check.ruleset())
    claim = car_check.pause_claim(slot,result)
    facts = pause.verify(root,entry,record)
    check(facts['triggered'] is True and facts['source_time']['ok'] is True
          and digest(claim)==facts['clock_pause']['sha256'] and facts['ready']==digest(read(root/f'timing/{slot}.ready')),
          '缺少触发、控制暂停、源时或就绪凭证')
    tail = car_check.after_frame(root,slot,record['token'],result['review']['details']['waiting'],facts)
    run = read_run(root/'S/runs/tad-sim/runs',record['token'])
    check(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==slot
          and run.manifest['frame_count']==result['frame_count']
          and sha((run.path/'manifest.json').read_bytes())==record['manifest_sha256'], '本车清单在复核期间变化')
    protection = car_check.movement(run.frames({'control'}),result,claim)
    concerns = list(protection['concerns'])
    if metrics['safety']['violations'] or metrics['sweep']['contacts'] or metrics['sweep']['unresolved']:
        concerns.append('原判存在安全事件、扫掠接触或未决区间')
    check(not concerns, f'{slot} 控制保护或安全未核清 {concerns}')
    cycle_record = cycle.inspected(facts)
    terminal = terminal_review(run,facts,new_monitor=True)
    report = dict(source=source,slot=slot,token=record['token'],implementation=t['implementation'],
                  previous=ck['previous'],ledger=doc['ledger'],ticket=digest(t),files=actual,versions=versions,
                  validation=validation,sampling=sampling,wait=facts,after_frame=tail,cycle=cycle_record,
                  terminal=terminal,metrics=metrics,protection=protection,concerns=concerns,
                  scope='仅核验本车采集证据与原判，保留算法失败和缺证项。',signed_off=False)
    report['geometry'] = geometry.inspect(report)
    return report


def partition(doc):
    actual = [r['slot'] for r in doc['runs']]
    check(len(actual)==len(set(actual)) and set(actual)<=NORMAL
          and sorted(r['slot'] for r in doc['stopped'])==[4259,4265]
          and sorted(r['slot'] for r in doc['prior'])==[3799,3800,3801],
          '异常或历史位置混入正常组，或有漏项、重复位置')
    return bool(not doc['pending'] and not doc['unresolved'] and doc['retry']['executed']
                and doc['retry4259']['registered'] and doc['retry4259']['executed'] and set(actual)==NORMAL)


def group(source):
    root = source_directory(source)
    jobs,doc = closed(root)
    for entry,record in jobs:
        n = entry['slot']
        origin = record['source']
        facts = pause.verify(root,entry,record)
        if n in OLD:
            prior = read(HERE/f'wait-car-{origin}.json')
            check(prior['slot']==n and digest(prior['wait'])==digest(facts) and not prior['concerns'],
                  '旧版正常车次、实收或控制保护变化')
            item = dict(slot=n,source=origin,token=record['token'],report=digest(prior),legacy=True)
        else:
            data = vehicle(origin,n)
            saved = read(report_path(origin,n))
            check(digest(data)==digest(saved) and digest(facts)==digest(data['wait'])
                  and (n not in stop.REVIEW_PINS or digest(saved)==stop.REVIEW_PINS[n]),
                  '新实录逐车凭证、后继票或关闭点与原件错配')
            item = dict(slot=n,source=origin,token=record['token'],report=digest(data),legacy=False)
        doc['runs'].append(item)
    doc['complete'] = partition(doc)
    return doc


def report_path(source,slot):
    return HERE/f'wait-listener-{slot}-{source}.json'


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--slot',type=int,choices=sorted(NORMAL-OLD))
    mode.add_argument('--group',action='store_true')
    mode.add_argument('--versions',action='store_true')
    parser.add_argument('--save',action='store_true',help='只新建本次报告。已存在时只核对。')
    args = parser.parse_args()
    source_directory(args.source)
    if args.slot:
        data = vehicle(args.source,args.slot)
        path = report_path(args.source,args.slot)
    elif args.versions:
        data = review_versions(args.source)
        path = HERE/f'listener-versions-{args.source}.json'
    else:
        data = group(args.source)
        path = HERE/f'listener-group-{args.source}.json'
    if args.save and not path.exists():
        with path.open('x') as stream:
            json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.write('\n')
    if path.exists():
        check(path.resolve(strict=True)==path and digest(read(path))==digest(data), '复算与已保存资料冲突')
    else:
        print(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2))
    print(path.name,digest(data),data.get('complete',data.get('archived',data.get('slot'))))
    if args.group and not data['complete']:
        raise SystemExit(1)
