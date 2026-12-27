"""Q28-R1 10.12。只复查小凭证与已关闭调度，不接触仿真、数据库或录制。"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
# 旧调度截至 4120。104 没有同副本后车，也没有后续格式的 support 票据。
LEGACY = ('s-q11-6p5g77kd','s-q11-22lbktq5','s-q11-i3yzrk6h','s-q11-25oooyww',
          's-q11-odu3az9p','s-q11-2pt0dlfo','s-q11-gdiqheyv','s-q11-svbugocf')
POST = {'1f608fa0b5a2caf99ad28b91ad42f775c0536a208e7d8f3d18a9127674cc7f83': 150,
        '7487ca9f32c339a71efdef8d36d89047b791c30ff87d271fcc88b894eb3ea467': 179}
STAMPS = '827cf702a4717007437a16acaa023f89296c0e915fcaf04e0b8f4eef848711ba'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def small(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 1024*1024,
            f'缺少独立小凭证或路径不符 {path}')
    return path.read_bytes()


def read(path):
    return json.loads(small(path))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(',',':')).encode())


def indexed(items, field='slot'):
    by_key = {i[field]:i for i in items}
    require(len(by_key)==len(items), f'{field} 重复')
    return by_key


def clock_evidence(start, end, stamps):
    """只统计文件时刻是否落在边界内。两个时钟端点残差不能限制区间内的瞬时跳时。"""
    lo, hi = (round(e['wall']*1e9) for e in (start,end))
    duration = end['ns']-start['ns']
    require(hi>lo and duration>0 and len(stamps)==3 and all(type(t) is int for t in stamps),
            '墙钟、单调时钟或文件时刻不完整')
    offset = [t-lo for t in stamps]
    marks = {name:dict(offset_ns=d,within=0<d<hi-lo,margin_ns=min(d,hi-lo-d))
             for name,d in zip(('replay','log','timing'),offset)}
    return dict(start_ns=start['ns'],read_ns=end['ns'],start_wall_ns=lo,read_wall_ns=hi,
                residual_ns=abs(hi-lo-duration),files=marks)


def check_samples(c, key):
    v=c[key]
    count=v['samples']
    times=[v[k] for k in ('first_ms','tail_ms','max_interval_ms')]
    require(type(count) is int and count>=2 and all(type(t) in (float,int)
            and math.isfinite(t) and t>=0 for t in times),f"{c['slot']} {key} 样本或时距缺失")
    first,tail,gap=[round(t*1e6) for t in times]
    span=c['read_ns']-c['start_ns']-first-tail
    require(0<gap<=span<=(count-1)*gap, f"{c['slot']} {key} 首尾、采样数和最大间隔矛盾")


# 已闭合批次中唯一负尾距。原件任一字节变化，均不得将其纳入下列边界复核。
NATIVE_BOUNDARY = ('s-q11-zx67z170',3825)
BOUNDARY_HASHES = {
    'native': 'fcaf507fcd3f4c2a6096205def0aa0a027e62c0f755660452b5e05a4c6110732',
    'progress': '15e7f212c9c5f720179d09f5f207ef802eb3a40f5c88d78b7176376b7bd80357',
    'observer': '03d761b6d4e94092b4328fb5b10179bed25406d0cc6b11f75560eff302069cc8',
}


def native_window(c, source, doc, events):
    """独立验证窗内覆盖。全部样本及有符号尾距仍与采集汇总逐项相等。"""
    n,token=c['slot'],c['token']
    require((doc['stage'],doc['slot'],doc['token'])==(source,n,token)
            and doc['columns']==['monotonic_ns','wall_ns','size','mtime_ns','sample_ns'],
            '原生观测来源、身份或列名错位')
    marks=[(i,e) for i,e in enumerate(events)
           if e['event'] in ('开始','回读') and (e['slot']==n or e['token']==token)]
    require(len(marks)==2 and [a['event'] for _,a in marks]==['开始','回读']
            and all((a['slot'],a['token'])==(n,token) for _,a in marks)
            and [a['ns'] for _,a in marks]==[c['start_ns'],c['read_ns']],
            '观测窗与派车或回读原件不符')
    archived=events[marks[-1][0]+1:marks[-1][0]+2]
    require(archived and archived[0]['event']=='归档对账' and archived[0]['ns']==c['sealed_ns']
            and c['start_ns']<c['read_ns']<c['sealed_ns'],'监测尾部无归档边界')
    rows=doc['samples']
    require(len(rows)>=3 and all(len(row)==5 and type(row[0]) is int and type(row[-1]) is int
            and row[-1]>=0 for row in rows),'原生监测缺样或时标不符')
    times=[row[0] for row in rows]
    require(all(a<b for a,b in zip(times,times[1:])) and c['start_ns']<=times[0]
            and times[-2]<=c['read_ns']<times[-1] and times[-1]+rows[-1][-1]<c['sealed_ns'],
            '窗外点不唯一、缺少窗内采样或样本越过归档')
    def stats(t):
        return dict(samples=len(t),first_ms=(t[0]-c['start_ns'])/1e6,tail_ms=(c['read_ns']-t[-1])/1e6,
                    max_interval_ms=max(b-a for a,b in zip(t,t[1:]))/1e6)
    full=stats(times)
    require(digest(full)==digest(c['native']),'原生监测全列与采集汇总不符')
    inside=stats(times[:-1])
    check_samples(dict(c,native=inside),'native')
    return dict(source=source,slot=n,token=token,observed=full,in_window=inside,
                read_ns=c['read_ns'],sealed_ns=c['sealed_ns'],last_in_ns=times[-2],
                outside_ns=times[-1],after_read_ns=times[-1]-c['read_ns'])


def native_boundary(folder,c):
    require((folder.name,c['slot'])==NATIVE_BOUNDARY,'未知观测边界')
    files={'native':folder/'native-waits'/f"{c['slot']}-{c['token']}.json",
           'progress':folder/'progress.jsonl',
           'observer':folder/'S/tools/tad_sim/probes/representative_native.py'}
    raw={k:small(p) for k,p in files.items()}
    hashes={k:sha(b) for k,b in raw.items()}
    require(hashes==BOUNDARY_HASHES,'尾距原始观测、调度或部署程序摘要不符')
    proof=native_window(c,folder.name,json.loads(raw['native']),
                        [json.loads(line) for line in raw['progress'].splitlines()])
    return dict(proof,sha256=hashes)


def validate_paused_budget(p,events,summary,ck,plan):
    """预算检查后、写盘检查前已暂停。与写盘拒绝、开始后中断分开核对。"""
    require(p['cars'] and not p.get('interruptions') and not p['blocked_before_start']
            and len(events)>=4,'外部暂停不能替代写盘拒绝或中断')
    previous=p['cars'][-1]
    wait,ready,budget,stop=events[-4:]
    require([e['event'] for e in (wait,ready,budget,stop)]==['等待前车复核','前车复核完成','派发预算','暂停']
            and previous['sealed_ns']<wait['ns']<ready['ns']<budget['ns']<stop['ns']
            and ck['last_dispatch'][-1]['slot']==previous['slot']==wait['slot']==ready['slot']==3901
            and ck['last_dispatch'][-1]['token']==previous['token']==wait['token']==ready['token'],
            '预算暂停与前车复核或派发顺序不符')
    n=budget['slot']
    require(ck['source']==p['source']==summary['source'] and ck['last_event']=='暂停'
            and ck['before_after_equal'] and not ck['pending_attempts'] and not ck['services']
            and n==plan['next']==summary['next']==summary['budget']['slot']==3902
            and budget['completed']==summary['budget']['completed']==373
            and ck['representative']['used_ns']==p['used_ns']==summary['budget']['used_ns']
            and summary['reason']==stop['reason']==summary['budget']['stop']=='收到暂停'
            and summary['pause_request']==dict(origin='外部暂停文件，来源未记录')
            and all(e.get('slot')!=n for e in events[:-2]+ck['records']+ck['last_dispatch']),
            '暂停申请、下一位置、已执行次数或封存状态不符')
    interval=p['independent_reviews']['intervals'][-1]
    require((interval['slot'],interval['next_slot'])==(previous['slot'],n)
            and round(interval['margin_ms']*1e6)==budget['ns']-ready['ns']
            and round(interval['seconds']*1e9)==ready['ns']-wait['ns'],
            '暂停预算与复核间隔不符')
    return dict(source=p['source'],previous=previous['slot'],slot=n,budget=budget['head'],
                closed=ck['representative']['budget'],reason=summary['reason'],dispatched=False)


def paused_budget(folder,formal,p):
    require(folder.name==p['source']==NATIVE_BOUNDARY[0] and small(folder/'pause')==b''
            and not (folder/'pause-request.json').exists() and not (folder/'pause-request.json').is_symlink(),
            '外部暂停标记或来源不符')
    files=[folder/'progress.jsonl',folder/'summary.json',formal/f'checkpoint-R1-{folder.name}.json',
           folder/'next-stage.json']
    raw=[small(f) for f in files]
    require([sha(d) for d in raw]==[BOUNDARY_HASHES['progress'],
            '1f6cc13914da98d92c257efff806d9192f22298689d8af77149c68ea6b68662d',
            'f36aed31691e4fb38844f35c43580b3ee4ca45650267e18b7fb7e630555453ed',
            'edd956fd57a736de24285bf36c07dfef466fce14e09fd6a63727e4b89243b204'],
            '预算暂停原件摘要不符')
    return validate_paused_budget(p,[json.loads(l) for l in raw[0].splitlines()],
                                  *(json.loads(d) for d in raw[1:]))


def check_serial(segment,part):
    """独立复查每个实发后车的前车回执。末车预算可能被拦截，不能计入实发。"""
    cars=segment['cars']
    proof=segment['independent_reviews']
    if not cars:
        require(not part['serial'] and not part['next_checks'],'无完整车时不得产生后车复核')
        if segment.get('interruptions'):
            from representative_interruption import CASES
            case=CASES[segment['source']]
            only,=segment['interruptions']
            require(not segment['empty_window'] and not segment['blocked_before_start']
                    and case.ORDER==(only['slot'],) and only['kind']==case.KIND and only['proof']==case.PROOF
                    and only['token']==case.TOKEN and proof==dict(verified=0,completed_before_stop=0,intervals=[]),
                    '独立单车中断被伪装成发车前停派或完整归档')
        return [],[]
    require(proof and proof['verified']==part['serial']==len(cars),
            '旧八个副本之后缺少独立就绪回执')
    intervals=proof['intervals']
    nexts=[q for q in intervals if q['next_slot'] is not None]
    require(len(intervals)==proof['completed_before_stop']==part['completed']
            and [q['slot'] for q in intervals]==[c['slot'] for c in cars[:len(intervals)]]
            and len(nexts)==part['next_checks']
            and min((q['margin_ms'] for q in nexts),default=None)==part['min_margin_ms']
            and all(q['seconds']>0 and q['margin_ms']>0 for q in intervals),
            '前车复核次序或间隔错误')
    require(len(cars)-1<=len(nexts)<=len(cars),'实发后车没有前车复核')
    launched=cars+segment.get('interruptions',[])
    if len(launched)!=len(cars):
        from representative_interruption import CASES
        inc=CASES[segment['source']]
        require(segment['source']==inc.SOURCE and launched[-1]['slot']==inc.SLOT
                and launched[-1]['token']==inc.TOKEN and launched[-1]['proof']==inc.PROOF
                and len(nexts)==len(cars) and len(launched)==len(cars)+1,'中断发车缺少前车核验')
    for a,b,q in zip(cars,launched[1:],nexts):
        consumed=round(q['seconds']*1e9)+round(q['margin_ms']*1e6)
        require((q['slot'],q['next_slot'])==(a['slot'],b['slot'])
                and b['start_ns']-a['sealed_ns']>consumed, '前车复核与后车实际采样重叠或顺序错误')
    blocked=nexts[len(launched)-1:]
    if blocked:
        require(segment.get('blocked_before_start') and blocked[0]['slot']==cars[-1]['slot']
                and blocked[0]['next_slot']==segment['blocked_before_start']['slot'],
                '下一次预算没有对应发车或停派依据')
    return nexts[:len(launched)-1],blocked


def bind_legacy(d,formal,p):
    """限定两份旧脚本、五个存在实际车间转换的旧副本。"""
    folder=d.name
    ck=read(formal/f'checkpoint-R1-{folder}.json')
    ticket=read(d/'prepare')
    post=small(d/'S/tools/tad_sim/probes/representative_post.py')
    key=sha(post)
    watch=read(d/'watch.json')
    raw=small(d/'progress.jsonl')
    events=[json.loads(line) for line in raw.splitlines()]
    require(folder==p['source']==ck['source']==ticket['out'] and ck['implementation']==p['implementation']
            and ck['sha256']['progress.jsonl']==sha(raw) and ck['before_after_equal'] and not ck['services']
            and dg_ticket(ticket,watch,ck,d)
            and key==ticket['support']['post'] and key in POST
            and b"65<time.time()-last['wall']<158" in post.splitlines()[POST[key]-1],
            f'{folder} 旧脚本、调度或派车日志身份不符')
    cars=p['cars']
    done=small(d/'post.log').decode().splitlines()
    require(done==[f"逐帧核对 {c['slot']} {c['token']}" for c in cars]+[f'复核结束 {len(cars)}'],
            f'{folder} 旁路日志缺车')
    starts=[j for j,e in enumerate(events) if e['event']=='开始']
    require(len(starts)==len(cars),'旧调度开始次数不同')
    for i,c in zip(starts,cars):
        start,end,archive=events[i:i+3]
        seal=events[i+3] if events[i+3]['event']=='拒控留档' else archive
        require(end['event']=='回读' and archive['event']=='归档对账' and end['ns']<archive['ns']<=seal['ns']
                and start['slot']==end['slot']==c['slot'] and start['token']==end['token']==c['token']
                and start['wall']==c['start_wall'] and start['ns']==c['start_ns']
                and end['ns']==c['read_ns'] and seal['ns']==c['sealed_ns']
                and seal['wall']==c['sealed_wall'],
                f"{c['slot']} 采样窗开始、回读或封存错位")
    return dict(source=folder,implementation=p['implementation'],post_sha256=key,gate_line=POST[key],
                schedule_sha256=sha(raw),ticket=digest(ticket),pairs=len(cars)-1),[
                (events[t],events[t+1]) for t in starts]


def dg_ticket(ticket,watch,ck,d):
    return (ticket==read(d/'dispatch') and digest(ticket)==watch['ticket']==ck['representative']['ticket']
            and sorted(watch['alive'])==['audit','native','post','pressure'])


def verify_car(d,formal,c,rec):
    n=c['slot']
    replay=read(d/f'verified/replay-{n}.json')
    log=read(formal/f'log-receipt-{n}.json')
    t=read(d/f'timing/{n}.json')
    proof=read(formal/f'position-{n}.json')
    entry=replay['entry']
    require(c['token']==replay['token']==log['token']==t['token']==rec['token']
            and n==t['slot']==entry['slot']==log['slot']==rec['slot']
            and d.name==entry['origin']==rec['source']==t['origin']
            and entry['manifest']==log['manifest']==t['manifest']==rec['manifest_sha256']
            and proof['result_sha256']==rec['result_digest']==entry['result']
            and rec['replay']==digest(replay) and digest(proof)==replay['proof']
            and entry['campaign']['versions']=={'planning':'P1.0.0','control':'C1.0.0'}
            and t['samples']==log['frames']==c['frames'] and t['peaks']['total']==c['coordinator']
            and t['native_observations']==c['native']['samples']
            and replay['platform']==t['platform']==c['platform'] and replay['algorithm']==c['algorithm'],
            f'{n} 日志、回放、原生等待样本数、时序或原判不符')
    slow=[q for q in t['trace'] if q['total_ms']>500]
    require(len(slow)==c['coordinator']['above_500_ms']
            and (not slow or max(q['total_ms'] for q in slow)==c['coordinator']['max_ms']),
            f'{n} 逐步时序与峰值不符')
    r=proof.get('result')
    cpu=None
    if r:
        require(digest(r)==entry['result'] and r['run_id']==c['token']
                and r['algorithm']==c['algorithm'] and r['platform']==c['platform'],
                f'{n} 结果摘要不符')
        metric=r['metrics'].get('cpu_pct')
        if metric:
            require(metric['unit']=='%' and type(metric['value']) in (float,int)
                    and math.isfinite(metric['value']) and 0<=metric['ms']<=c['terminal_ms'],
                    f'{n} CPU 指标不可使用')
            cpu=dict(metric,verdict=r['verdicts']['cpu_pct'])
    else:
        require(proof.get('original')==c['token'] and proof['algorithm']==c['algorithm']=='证据不足',
                f'{n} 缺少原始指标时原判不符')
    return dict(slot=n,token=c['token'],kind=c['kind'],condition=entry['campaign']['cid'],platform=c['platform'],algorithm=c['algorithm'],
                cpu=cpu,coordinator=c['coordinator'],pressure=c['pressure'],native=c['native'],
                native_d=t['native_d'],long_steps=[dict(at_ms=q['at_ms'],total_ms=q['total_ms'],
                waits=q['waits']) for q in slow])

def evidence_clock(d,formal,previous,following,bounds,stamp,changed):
    n=previous['slot']
    require(stamp['source']==d.name and stamp['token']==previous['token']
            and stamp['next']==following['slot'] and len(stamp['files'])==3,
            f'{n} 历史文件时刻配对错误')
    paths=(d/f'verified/replay-{n}.json',formal/f'log-receipt-{n}.json',d/f'timing/{n}.json')
    for path,(at,code) in zip(paths,stamp['files']):
        require(sha(small(path))==code, f'{n} 现场旁证内容变化')
        if path.stat().st_mtime_ns!=at:
            changed.append(str(path))
    return clock_evidence(*bounds,[row[0] for row in stamp['files']])


def collect(root,source,stamps_path,changed):
    require(re.fullmatch(r's-q11-[a-z0-9_]{8}',source),'关闭副本名无效')
    formal=root.parent/'evidence/formal'
    runs=root.parents[3]/'S/runs'
    ac=read(root/'acquisition-audit.json')
    st=read(root/'stage-review.json')
    ck=read(formal/f'checkpoint-R1-{source}.json')
    records=indexed(ck['records'])
    parts=ac['segments']
    src=[v['source'] for v in parts]
    require(st['source']==src[-1]==ck['source']==source and len(set(src))==len(src)
            and src==[q['source'] for q in st['parts']] and tuple(src[:len(LEGACY)])==LEGACY
            and st['frames']==ac['frames'] and st['monitoring']==ac['monitoring']
            and st['recorded']==len(records) and ck['before_after_equal']
            and not ck['services'] and not ck['pending_attempts']
            and st['budget']['used_ns']==ck['representative']['used_ns']==parts[-1]['used_ns'],
            '关闭点、版本、采样或前序不一致')
    raw=small(stamps_path)
    require(sha(raw)==STAMPS,'历史文件时刻附录变化')
    stamps=json.loads(raw)['pairs']
    allcars=[c for p in parts for c in p['cars']]
    slots=indexed(allcars)
    stops=[v for s in parts for v in s.get('interruptions',[])]
    if stops or ac.get('interruptions') or ck.get('interruptions'):
        import representative_interruption as inc
        cases=inc.check_list(ck,expected=True)
        require(len(stops)==len(cases) and ac['interruptions']==stops and st['interruptions']==ck['interruptions']
                and ac['complete']==len(allcars),'中断采样数量或来源不符')
        for case,stop in zip(cases,stops):
            case.verified()
            require(case.SLOT not in slots and stop['kind']==case.KIND and stop['slot']==case.SLOT and stop['token']==case.TOKEN
                    and stop['frames']==case.FRAMES and stop['elapsed_ns']==case.ACTIVE_NS
                    and stop['start_ns']<stop['read_ns']<stop['account_ns'],
                    '中断采样身份、实耗或独立口径不符')
            for key in ('pressure','native'):
                check_samples(stop,key)
    require(len(slots)==len(indexed(allcars,'token'))==ac['executed']-len(stops)
            and set(slots)=={n for n,r in records.items() if r['source'] in src}
            and ac['frames']==sum(c['frames'] for c in allcars)
            and ac['kinds']==dict(Counter(c['kind'] for c in allcars+stops)),
            '逐车汇总、归档原件或批次范围不符')
    answer=dict(source=source,ledger=ck['sha256']['S/runs/tad-sim/batches.sqlite'],
                stage_digest=digest(st),capture_digest=digest(ac),checkpoint_digest=digest(ck),
                stamps=STAMPS,executed=len(allcars),**(dict(interruptions=stops) if stops else {}),legacy=[],pairs=[],serial=[],
                monitoring=ac['monitoring'],gaps=[],early_first=[],unknown_external_load=True)
    for p,q in zip(parts,st['parts']):
        name=p['source']
        cars=p['cars']
        require(q['implementation']==p['implementation'] and len(cars)==q['runs']
                and q['counts']==dict(Counter(c['kind'] for c in cars))
                and q['long_steps']==sum(c['coordinator']['above_500_ms'] for c in cars)
                and q['long_cars']==sum(c['coordinator']['above_500_ms']>0 for c in cars)
                and all(a['sealed_ns']<b['start_ns'] for a,b in zip(cars,cars[1:])),
                f'{name} 分段来源、运行群体或采样先后不符')
        for c in cars:
            n=c['slot']
            rec=records[n]
            require(c['token']==rec['token'] and rec['source']==name and c['kind']==rec['kind']
                    and c['start_ns']<c['read_ns']<c['sealed_ns'],f'{n} 运行身份或采样顺序不符')
            for key in ('pressure','native'):
                if key=='native' and (name,n)==NATIVE_BOUNDARY:
                    answer.setdefault('native_boundaries',[]).append(native_boundary(runs/name,c))
                else:
                    check_samples(c,key)
            if any(c[k]['max_interval_ms']>500 for k in ('pressure','native')):
                answer['gaps'].append(dict(slot=n,source=name,pressure=c['pressure']['max_interval_ms'],
                      native=c['native']['max_interval_ms'],coordinator=c['coordinator']))
        if name not in LEGACY:
            if name==NATIVE_BOUNDARY[0]:
                pause=paused_budget(runs/name,formal,p)
                answer['budget_pause']=pause
                # 只给纯顺序检查传入核实后的暂停。原采集汇总的写盘停派字段保持原值。
                p=dict(p,blocked_before_start=pause)
            actual,held=check_serial(p,q)
            answer['serial'].append(dict(source=name,runs=len(cars),late=q['serial']-q['completed'],
                blocked=[e['next_slot'] for e in held],after_review=len(actual),
                minimum_margin_ms=min((e['margin_ms'] for e in actual),default=None)))
            continue
        require(cars and not p['independent_reviews'] and q['serial']==q['next_checks']==0,
                '历史复核边界变化')
        d=runs/name
        measured=[verify_car(d,formal,c,records[c['slot']]) for c in cars]
        answer['early_first'].append(dict(source=name,first=cars[0]['slot'],last=cars[-1]['slot'],
                                          runs=len(cars),car=measured[0],implementation=p['implementation']))
        if len(cars)==1:
            continue
        version,bounds=bind_legacy(d,formal,p)
        answer['legacy'].append(version)
        for j,(a,b) in enumerate(zip(cars,cars[1:])):
            saved=stamps[str(a['slot'])]
            clock=evidence_clock(d,formal,a,b,bounds[j+1],saved,changed)
            answer['pairs'].append(dict(source=name,previous=a['slot'],previous_token=a['token'],
                after_seal_ns=b['start_ns']-a['sealed_ns'],clock=clock,car=measured[j+1]))
    require({str(r['previous']) for r in answer['pairs']}==set(stamps)
            and len(answer['pairs'])==len(stamps)==48,'旧流程全集遗漏')
    for key in ('pressure','native'):
        rows=[c[key] for c in allcars+stops]
        require(ac['monitoring'][key]==dict(samples=sum(q['samples'] for q in rows),
                max_initial_ms=max(q['first_ms'] for q in rows),max_tail_ms=max(q['tail_ms'] for q in rows),
                max_interval_ms=max(q['max_interval_ms'] for q in rows)), '监测首尾或间隔极值不符')
    answer['paired_statistics']=split(answer['pairs'])
    answer['first_statistics']=split(answer['early_first'])
    pair=next(p for p in answer['pairs'] if p['car']['slot']==654)
    answer['example']=example_654(pair,records[654],read(root/'control-654-68900-69500.json'),
                                  read(runs/pair['source']/'timing/654.json'))
    return answer


def split(rows):
    cpu=[p['car']['cpu'] for p in rows if p['car']['cpu'] is not None]
    outcomes=Counter((p['car']['algorithm'],p['car']['cpu']['verdict'] if p['car']['cpu'] else None)
                     for p in rows)
    return dict(metrics=len(cpu),over=sum(c['verdict']=='失败' for c in cpu),
                low=min(c['value'] for c in cpu),high=max(c['value'] for c in cpu),
                missing=[p['car']['slot'] for p in rows if not p['car']['cpu']],
                results=[dict(algorithm=k[0],cpu=k[1],cars=v) for k,v in sorted(outcomes.items(),key=str)],
                long_steps=sum(len(p['car']['long_steps']) for p in rows),
                long_cars=sum(bool(p['car']['long_steps']) for p in rows),
                native_samples=sum(p['car']['native']['samples'] for p in rows),
                native_gap_ms=max(p['car']['native']['max_interval_ms'] for p in rows),
                pressure_gap_ms=max(p['car']['pressure']['max_interval_ms'] for p in rows))

def example_654(pair,record,doc,timing):
    car=pair['car']
    require(pair['previous']==653 and 654==car['slot']==doc['slot']==timing['slot']
            and doc['token']==car['token']==record['token']==timing['token']
            and doc['source']==pair['source']==record['source']==timing['origin']
            and doc['manifest']==record['manifest_sha256']==timing['manifest']
            and doc['condition']==car['condition'],'654 控制窗口来源或前车不符')
    frames=indexed(doc['frames'],'ms')
    q=indexed(timing['trace'],'at_ms')[69050]
    recv=[]
    for t,key in ((69050,'current'),(69100,'following')):
        row=frames[t]
        v=row['control']
        r=row['receipt']
        require(r['ms']==t and q[key]==dict(speed=row['speed'],accepted=v['accepted'],age=v['lease_age']),
                '654 接收时刻、帧速、控制或时效与时序不符')
        recv.append(r['ns']-pair['clock']['start_ns'])
    require(0<recv[0]<recv[1]<pair['clock']['read_ns']-pair['clock']['start_ns']
            and q['total_ms']==car['coordinator']['max_ms'] and q['total_ms']>500,
            '654 施加回执越界或与长步不符')
    return dict(applied_offsets_ns=recv,previous_timing_offset_ns=pair['clock']['files']['timing']['offset_ns'],
                traffic_ms=q['modules']['Traffic'],total_ms=q['total_ms'],waits=q['waits'],
                control=digest(doc),timing=digest(timing))


def render(a):
    rows=a['pairs']
    late=a['serial']
    counts=Counter(i['car']['kind'] for i in rows)
    s=a['paired_statistics']
    first=a['first_statistics']
    t=a['example']
    clocks=[q['clock'] for q in rows]
    receipts=[r['files']['timing'] for r in clocks]
    intervals=[m['offset_ns']/1e9 for m in receipts]
    both=sum(c['files']['timing']['within'] and c['files']['log']['within'] for c in clocks)
    results='、'.join(f"{r['cars']} 次{r['algorithm']}" for r in s['results'])
    baseline='、'.join(str(q['first']) for q in a['early_first'])
    ready=sum(q['runs'] for q in late)
    linked=sum(q['after_review'] for q in late)
    not_sent=sum(len(q['blocked']) for q in late)
    margin=min(q['minimum_margin_ms'] for q in late if q['after_review'])
    between=[q for q in a['gaps'] if q['coordinator']['above_500_ms']]
    m=a['monitoring']
    lines=['# 10.12 并行工作与性能采样复核','',
       f"关闭点 `{a['source']}`。核对从 103 关闭点后新增的 {a['executed']} 份完整实录，"
       +('另核对 '+ '、'.join(str(v['slot']) for v in a['interruptions'])+' 中断发车、前车复核和两路监测，已计入资源与时序，未计入完整实录，' if a.get('interruptions') else '')+
       '不增加车次、不调整判定或性能值。'
       '依据见[分段复核](stage-review.md)、[采集汇总](acquisition-audit.json)和[逐对复算](sampling-review.json)。','',
       '**早期内置复核与后车采样存在交叠迹象。** 旧调度的 8 个副本共 56 车。逐副本去掉首车后，'
       f"有 {len(rows)} 对连续实发，含原始 {counts['original']}、诊断 {counts['diagnostic']}、补测 {counts['retest']} 辆后车。"
       '排除跨副本接续、未派车的预算检查与首车。旧版旁路以降低后的进程优先级运行。'
       '遇到待复核的前车，在停派或下一车开始后 65 至 158 秒间启动逐帧核对。'
       '下表旧版本均由部署票据、脚本摘要、监测登记及逐车输出顺序验证。'
       '这一流程由本机平台启动。记录没有列出并行 Agent 编译、批量测试或重回放的起止。'
       '因此不能用它确认或排除其他作业的资源影响。','',
       '## 区分原件时点和资源归因','',
       f"在后车开始到回读的墙钟区间内，前车日志凭证和时序文件的原件修改时刻同时落入 {both} 对，"
       f"回放凭证落入 {sum(c['files']['replay']['within'] for c in clocks)} 对。"
       f"前车时序文件距后车开始 {min(intervals):.6f}–{max(intervals):.6f} 秒，"
       f"距窗边缘最少 {min(i['margin_ns'] for i in receipts)/1e9:.6f} 秒。"
       f"后车开始至回读的墙钟时长与单调钟时长相差最多 {max(q['residual_ns'] for q in clocks)/1e3:.3f} 微秒。"
       '这是两端读数的一致程度，无法据此限定窗内校时、文件系统时钟误差、写入耗时或任务持续时间。'
       '[修改时刻旁证](sampling-stamps.json)按前车保存回放、日志和时序的原件时刻及文件摘要。'
       '复核时原文件内容须相符，复制后文件时刻变化另报。','',
       f"后车原判为{results}。规划 SDK 进程 CPU 峰值有 {s['metrics']} 个可判，"
       f"{s['over']} 个超限，范围 {s['low']:.3f}%–{s['high']:.3f}%。"
       f"无 CPU 判定的位置为 {'、'.join(map(str,s['missing']))}。"
       'CPU 按一个逻辑核计，未触发样本保留单项判定。'
       f"8 个首车位置为 {baseline}，其中有 CPU 单项的 {first['metrics']} 辆中 {first['over']} 辆超限。"
       '首车条件和顺序不同，不能充当因果对照。','',
       f"后车协调器常规步超过 500 毫秒的有 {s['long_cars']} 车、{s['long_steps']} 步。"
       f"逐车比对时序明细和原生等待监测，共 {s['native_samples']:,} 个原生样本，"
       f"最大间隔 {s['native_gap_ms']:.3f} 毫秒。"
       '监测间隔和协调器耗时只有同车关系，缺少相同时刻证据时不能认定重叠。','',
       f"例如[654 的实际施加回执](control-654-68900-69500.json)在仿真 69.050 和 69.100 秒，"
       f"相对该车开始的单调时间分别为 {t['applied_offsets_ns'][0]/1e9:.6f} 和 {t['applied_offsets_ns'][1]/1e9:.6f} 秒。"
       f"653 时序文件修改时刻相对后车开始的墙钟间隔为 {t['previous_timing_offset_ns']/1e9:.6f} 秒。"
       f"该步协调器耗时 {t['total_ms']} 毫秒，其中 Traffic 为 {t['traffic_ms']} 毫秒。"
       '原生模块等待记录能定位等待通道，无法据此识别其他写入者或归因为前车复核。','',
       '## 后续调度与监测边界','',
       f"改为前车就绪后再检查下一车预算以来，{ready} 辆具有独立就绪凭证。"
       f"核实同副本复核后续发 {linked} 次，完成回执距下次预算检查最短 {margin:.3f} 毫秒。"
       f"另有 {not_sent} 次预算检查后未在该副本发车。"
       '末车停派后的补封不计作下一车准入。','',
       f"本批两路监测最大间隔分别为整机压力 {m['pressure']['max_interval_ms']:.3f} 毫秒"
       f"和原生等待 {m['native']['max_interval_ms']:.3f} 毫秒。"
       f"任一路出现相邻采样超过 500 毫秒的有 {len(a['gaps'])} 车，"
       f"其中协调器也有超过 500 毫秒常规步的有 {len(between)} 车。"
       '500 毫秒仅用于列出检查位置，不改变原门槛。'
       f"采样间隔检查位置为 {'、'.join(str(q['slot']) for q in a['gaps'])}。",'',
       '## 旧版旁路适用范围','',
       '仅限下列存在相邻发车的旧副本。算法版本为 P1.0.0 和 C1.0.0。完整实现摘要及每辆车的条件在复算文件中。','',
       '| 副本与派车记录 | 实现摘要前 12 位 | 复核脚本与启动判断行 | 实发相邻对数 |',
       '|---|---|---|---:|']
    for r in a['legacy']:
        folder=r['source']
        link=f'../../../../S/runs/{folder}'
        lines.append(f"| [{folder}]({link}/progress.jsonl) | `{r['implementation'][:12]}` | "
                     f"[{r['post_sha256'][:12]} 第 {r['gate_line']} 行]({link}/S/tools/tad_sim/probes/representative_post.py#L{r['gate_line']}) | {r['pairs']} |")
    lines+=['','## 同副本相邻实发明细','',
            '前两列指向前车时序和后车位置。文件时差从后车开始算起，负数表示在开始之前。'
            'CPU 峰值和长步的时刻使用仿真毫秒，不能与文件墙钟直接相减。两路间隔均为相邻样本最大间隔。','',
            '| 前车 | 后车 | 后车原判 | 前车回放 / 日志 / 时序时差（秒） | CPU 峰值 % @ 毫秒 | 协调器长步耗时 @ 毫秒 | 压力 / 原生（毫秒） |',
            '|---:|---:|---|---|---|---|---|']
    for p in rows:
        c=p['car']
        cpu=c['cpu']
        value=f"{cpu['value']:.3f} @ {cpu['ms']}" if cpu else '缺证'
        long='、'.join(f"{x['total_ms']} @ {x['at_ms']}" for x in c['long_steps']) or '—'
        n=p['previous']
        times=' / '.join(f"{p['clock']['files'][k]['offset_ns']/1e9:.3f}" for k in ('replay','log','timing'))
        lines.append(f"| [{n}](../../../../S/runs/{p['source']}/timing/{n}.json) | "
                     f"[{c['slot']}](../evidence/formal/position-{c['slot']}.json) | {c['algorithm']} | "
                     f"{times} | {value} | {long} | {c['pressure']['max_interval_ms']:.3f} / "
                     f"{c['native']['max_interval_ms']:.3f} |")
    if 'budget_pause' in a:
        b=a['budget_pause']
        lines.extend(['',f"在 [暂停处日志](../../../../S/runs/{b['source']}/progress.jsonl)中，"
            f"前车 {b['previous']} 已复核，位置 {b['slot']} 的预算检查后收到外部暂停。"
            "该副本未发出此车，不计入实发，也未发生写盘拒绝。"])
    for b in a.get('native_boundaries',[]):
        link=f"../../../../S/runs/{b['source']}/native-waits/{b['slot']}-{b['token']}.json"
        i=b['in_window']
        lines.extend(['',f"位置 [{b['slot']}]({link}) 的原生旁路共 {b['observed']['samples']} 条。"
            f"有一条在回读事件后 {b['after_read_ns']/1e6:.6f} 毫秒、归档之前。"
            f"窗内 {i['samples']} 条，最后一条距回读 {i['tail_ms']:.6f} 毫秒，"
            f"窗内最大间隔 {i['max_interval_ms']:.6f} 毫秒。原始负尾距保留，窗外点不参与覆盖证明。"
            "见[核验依据](delivery4283/README.md)。"])
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--representative',type=Path,default=HERE)
    parser.add_argument('--out',type=Path,default=HERE)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--save',action='store_true')
    mode.add_argument('--check',action='store_true')
    args=parser.parse_args()
    changed=[]
    result=collect(args.representative.resolve(),args.source,HERE/'sampling-stamps.json',changed)
    text=render(result)
    files={'sampling-review.json':json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',
           'sampling-review.md':text}
    for name,content in files.items():
        output=args.out/name
        if args.save:
            output.write_text(content,encoding='utf-8')
        if args.save or args.check:
            require(small(output).decode()==content, f'{name} 与复算结果不同')
    print(args.source,len(result['pairs']),result['paired_statistics'])
    if changed:
        print('以下原件文件时刻变化，复算使用已保留的现场时刻旁证',changed)
