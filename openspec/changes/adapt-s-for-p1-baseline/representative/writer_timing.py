"""只读对齐旧写盘事件与系统 I/O 计数。独立检查新调度等待凭证，不参与写入或准入。"""
import argparse
import json

from review_index import HERE, EVIDENCE, check, read, sha, source_directory


def reference(source):
    d=source_directory(source)
    raw=(d/'progress.jsonl').read_bytes()
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    check(ck['sha256']['progress.jsonl']==sha(raw) and not ck['pending_attempts'] and not ck['services'],
          '历史停派来源或日志变化')
    events=[json.loads(x) for x in raw.splitlines()]
    budget,=[e for e in events if e['event']=='派发预算']
    hold,=[e for e in events if e['event']=='写盘超限待复核']
    review,=[e for e in events if e['event']=='写盘原地复核']
    check(hold['job']['slot']==budget['slot']==4160 and hold['nonce']==review['nonce']
          and events[-1]['event']=='暂停' and not any(e['event']=='开始' for e in events),'非 4160 首车前停派')
    path=HERE/f'io-{source}-admission.json'
    data=read(path)
    check(data['source']==source and data['columns'][0]=='wall','I/O 样本来源错误')
    col=data['columns'].index('io_full_us')
    samples=[(v[0],v[col]) for v in data['rows']]
    def wall(ns):
        return budget['wall']+(ns-budget['ns'])/1e9
    check(max(abs(wall(e['ns'])-e['wall']) for e in events if e['ns']>=budget['ns'])<.001 and
          all(0<b[0]-a[0]<2 and a[1]<=b[1] for a,b in zip(samples,samples[1:])),
          '时钟、采样连续性或全阻塞计数异常')
    result=[]
    def observe(label,probe,begin,end=None,wait_ms=0):
        latency=probe['sync_ms']
        check(len(latency)==200 and (max(latency)<50)==probe['ok'],'原写入样本缺失或判定不符')
        earliest=wall(begin)+wait_ms/1000
        # 每次写入后固定等待 50 ms。校验近似最早与最晚开检时间，留出采样时钟精度裕量。
        latest=wall(end)-10-sum(latency)/1000 if end else earliest
        earliest-=.002
        latest+=.002
        check(0<=latest-earliest<2,'无法定位写入时间')
        inner=[v for t,v in samples if latest-15<=t<=earliest]
        outer_left=max(v for t,v in samples if t<=earliest-15)
        outer_right=min(v for t,v in samples if t>=latest)
        check(len(inner)>=10,'15 秒内样本不足')
        result.append(dict(check=label,start_wall_s=[round(earliest,3),round(latest,3)],peak_ms=max(latency),
                           ok=probe['ok'],full_15s_ms=[(max(inner)-min(inner))/1000,(outer_right-outer_left)/1000]))
    observe('发车前',hold['probe'],budget['ns'],hold['ns'],hold['scheduling']['waited_ms'])
    prev=review['checked_ns']
    for i,r in enumerate(review['rounds'],1):
        observe('同盘第'+str(i)+'轮',r['probe'],prev,r['ns'],review['before_rounds']['waited_ms'] if i==1 else 0)
        prev=r['ns']
    if review.get('final'):
        observe('重新准入后末检',review['final'],review['final_ns'])
    return dict(source=source,progress=sha(raw),io=sha(path.read_bytes()),cpu_s=data['cpu_seconds'],
                budget_used_ns=ck['representative']['used_ns'],windows=result)


def replay_quiet(source):
    """4167 两次已关闭末检的被动计数。只比较开检时刻，不替代真实写入。"""
    root=source_directory(source)
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    path=HERE/f'io-{source}-4167-probe.json'
    probe=read(path)
    raw=(root/'progress.jsonl').read_bytes()
    check(probe['source']==source and probe['slot']==4167 and ck['sha256']['progress.jsonl']==sha(raw)
          and ck['source']==source and not ck['pending_attempts'] and not ck['services']
          and probe['columns']==['mono_ns','full_us','write_sectors','weighted_ms','dirty','dirtied',
                                  'writeback','written','end_ns'],'末检历史来源或计数列变化')
    logs=[json.loads(v) for v in raw.splitlines()]
    held,=[e for e in logs if e['event']=='写盘超限待复核' and e['job']['slot']==4167]
    review,=[e for e in logs if e['event']=='写盘原地复核' and e['nonce']==held['nonce']]
    check(logs[-1]['event']=='暂停' and logs[-1]['reason']=='写盘延迟超限' and
          review['final']==logs[-2]['probe'] and not review['final']['ok']
          and len(review['final']['sync_ms'])==200 and len(review['rounds'])==2
          and all(r['probe']['ok'] for r in review['rounds'])
          and not any(e['event']=='开始' and e['slot']==4167 for e in logs),'4167 原始停派不符')
    start=review['admitted_ns']
    end=review['final_ns']
    sampling=probe['rows']
    check(all(0<=v[-1]-v[0]<10**9 for v in sampling) and
          all(10**9<=b[0]-a[0]<=2*10**9 and b[1]>=a[1] and b[5]>=a[5] for a,b in zip(sampling,sampling[1:])),
          '独立采样时间或计数异常')
    rows=[v for v in sampling if start<=v[0]<start+180*10**9]
    first=rows[0][0]
    check(start<=first<start+2*10**9<end,'初始计数不在末检等待窗口')
    samples=[[r[0]-first,r[1],r[5]] for r in rows]
    def candidate(i):
        t,full,dirty=samples[i]
        if t<15*10**9:return
        j=next(k for k in range(i-1,-1,-1) if t-samples[k][0]>=15*10**9)
        intervals=[(b[2]-a[2])*10**9/(b[0]-a[0]) for a,b in zip(samples[j:i],samples[j+1:i+1])]
        count=sum(rate>=16*2**20 for rate in intervals)
        blocked=full-samples[j][1]
        added=dirty-samples[j][2]
        if count>=2 and max(intervals[-2:])<16*2**20 and blocked<=50000 and added<720*2**20:
            at=first+t
            later=next(r for r in sampling if r[0]>=at+12*10**9)
            return dict(at_s=(at-start)/1e9,full_us=blocked,dirty_bytes=added,bursts=count,
                        following_span_s=(later[0]-at)/1e9,following_us=later[1]-full)
    options=[v for i in range(len(samples)) if (v:=candidate(i))]
    check(options,'无可复核的候选提前时间')
    return dict(source=source,progress=sha(raw),pressure=sha(path.read_bytes()),
                admission_ns=start,first_ns=first,first=options[0],worst_after=max(options,key=lambda v:v['following_us']),
                candidates=len(options),actual_s=(end-start)/1e9,peak_ms=max(review['final']['sync_ms']),
                over=sum(v>=50 for v in review['final']['sync_ms']))


def check_delay(timing):
    value=timing.get('pressure_wait')
    if value is None:
        return
    begin,end=value['begin_ns'],value['end_ns']
    plan=value['sleep_ns']
    rows=value['samples']
    check(type(plan) is int and 0<=plan<=120*10**9 and 180*10**9<=begin<=end
          and end/10**6<=timing['waited_ms']+1 and all(type(v) is int and v>=0 for pair in rows for v in pair)
          and all(a[0]<b[0] and a[1]<=b[1] for a,b in zip(rows,rows[1:])),
          '追加等待计时、上限或原始采样错误')
    inner=[v for t,v in rows if begin-15*10**9<=t<=begin]
    check(any(t==begin for t,_ in rows) and rows[-1][0]<=end and len(inner)>1
          and inner[-1]-inner[0]==value['full_us']>200000,'非高阻塞或等待凭证变化')
    reason=value['end']
    check(reason in ('阻塞回落','到时','计数不可用'),'未知追加等待结束原因')
    after=[t for t,_ in rows if t>begin]
    check(not after or all(t<300*10**9 for t in after[:-1]),'到时后继续等待')
    if reason=='到时':
        check(end>=300*10**9-1,'尚未到时')
    if reason=='阻塞回落':
        t,v=rows[-1]
        prior=[q for when,q in rows if when<=t-15*10**9]
        check(t>begin and t<300*10**9 and prior and v-prior[-1]<=50000,'无覆盖全窗的回落证据')


def check_quiet(timing):
    """独立重算每个候选时刻，不能遗漏更早符合条件的完整窗口。"""
    q=timing['quiet_window']
    rows=q['samples']
    check('pressure_wait' not in timing and not timing.get('dirty_unavailable') and
          9<=len(rows)<=181 and all(len(row)==3 and all(type(n) is int and n>=0 for n in row) for row in rows)
          and rows[0][0]==0 and 15*10**9<=rows[-1][0]<180*10**9
          and rows[-1][0]/1e6<=timing['waited_ms']+1,'提前检查时间、计数或分支不符')
    flags=[]
    for i,(a,b) in enumerate(zip(rows,rows[1:]),1):
        dt=b[0]-a[0]
        check(10**9<=dt<=2*10**9 and b[1]>=a[1] and b[2]>=a[2],'提前检查计数倒退或间隔异常')
        flags.append((b[2]-a[2])*10**9>=16*2**20*dt)
        if b[0]<15*10**9:
            continue
        j=next(k for k in range(i-1,-1,-1) if b[0]-rows[k][0]>=15*10**9)
        blocked=b[1]-rows[j][1]
        added=b[2]-rows[j][2]
        count=flags[j:].count(True)
        if blocked<=50000 and added<720*2**20 and count>=2 and not any(flags[-2:]):
            check(i==len(rows)-1 and q==dict(samples=rows,start=j,full_us=blocked,dirty_bytes=added,bursts=count),
                  '提前检查非首个符合条件的窗口或汇总变化')
            return
    raise ValueError('提前检查缺少完整低阻塞窗口')


def delays(logs):
    found=[]
    for i,event in enumerate(logs):
        for key in ('scheduling','before_rounds'):
            timing=event.get(key) or {}
            check_delay(timing)
            if 'quiet_window' in timing:
                check_quiet(timing)
                q=timing['quiet_window']
                found.append(dict(index=i,event=event['event'],key=key,full_ms=q['full_us']/1000,
                                  dirty_bytes=q['dirty_bytes'],bursts=q['bursts'],
                                  waited_s=q['samples'][-1][0]/1e9,end='提前检查'))
            if 'pressure_wait' in timing:
                v=timing['pressure_wait']
                found.append(dict(index=i,event=event['event'],key=key,
                                  full_ms=v['full_us']/1000,sleep_s=v['sleep_ns']/1e9,
                                  elapsed_s=(v['end_ns']-v['begin_ns'])/1e9,end=v['end']))
    return found


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',help='只检查已写入的调度等待记录')
    p.add_argument('--save',action='store_true')
    p.add_argument('--early',action='store_true',help='复算两次 4167 末检的提前候选与反例')
    args=p.parse_args()
    check(not (args.early and args.source),'只能指定一种复核')
    if args.source:
        raw=(source_directory(args.source)/'progress.jsonl').read_bytes()
        print(delays([json.loads(v) for v in raw.splitlines(keepends=True) if v.endswith(b'\n')]))
    elif args.early:
        result=dict(scope='仅比较历史计数下的开检候选，后续约 12 秒为未启动写入检查时的实际背景。不能据此判定写盘合格。',
                    cases=[replay_quiet(n) for n in ('s-q11-u885bc7t','s-q11-oepipp_2')])
        path=HERE/'writer-windows-4167.json'
        if path.exists():
            check(read(path)==result,'4167 原始窗口或候选已变化')
        elif args.save:
            with path.open('x') as f:
                json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
                f.write('\n')
        print([(v['source'],v['first']['at_s'],v['peak_ms']) for v in result['cases']])
    else:
        result=dict(scope='仅核对整机 PSI full 累计阻塞与两次停派的时间关联。不能推出单一原因或延迟后的检查结果。',
                    cases=[reference(n) for n in ('s-q11-81bs8nwi','s-q11-f5avs3yy')])
        path=HERE/'writer-windows-4160.json'
        if path.exists():
            check(read(path)==result,'历史复算差异')
        elif args.save:
            with path.open('x') as f:
                json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
                f.write('\n')
        print([(r['check'],r['peak_ms'],r['full_15s_ms']) for c in result['cases'] for r in c['windows']])
