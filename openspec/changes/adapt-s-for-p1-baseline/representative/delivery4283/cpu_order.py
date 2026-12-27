"""仅复核旧调度相邻车的 CPU 测量顺序，不推定机器负载、因果或新的判定。"""
import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path

from history import read_run
from review_index import EVIDENCE, HERE, check, digest, read, sha, source_directory
import sampling_review as sr


MODULES = {
    '1f608fa0b5a2': ('dcb61992c275c7a77883aa47cc9904072f64daecde87b7b7d5dacde25ceaa8f8',
                     'e184ff1a12aee8724b1870c69fcfea32519bf8a2b27a5e653597e6c559c8c70b'),
    '7487ca9f32c3': ('08fefbc6bd90962bc80759d1ff89c56357d7007994b325c719e691476b81149a',
                     '909de4bea4b730c3cd276c1157fcf86d1d5ffd1fd67cfb69b80ad39f9442f813'),
}
EARLIEST_NS = 65_000_000_000


def timing(frames, cpu, clock, pressure, limit):
    """用下一 SDK 步的单调钟给上一步已采 CPU 设上界，再找之后第一条压力时钟对。"""
    rows=[]
    for i,frame in enumerate(frames):
        t,ns=frame['sim_ms'],frame['monotonic_ns']
        r=frame['resources'].get('cpu_pct')
        check(t==frame['sdk_ms']==i*50 and type(ns) is int and clock['start_ns']<ns<clock['read_ns']
              and (not rows or ns>rows[-1][1]),'帧索引、时钟或时间窗异常')
        check((i==0 and r is None) or (i>0 and type(r) in (int,float) and math.isfinite(r) and r>=0),
              'CPU 区间缺失或非法')
        rows.append((t,ns,r))
    check(len(rows)==cpu['samples']+1 and len(rows)>1,'CPU 样本数不符')
    peak=max(rows[1:],key=lambda v:v[2])
    check((peak[0],peak[2])==(cpu['ms'],cpu['value']) and cpu['verdict']=='失败'
          and peak[2]>limit and cpu['unit']=='%','峰值、时刻、方向或原判不符')
    check(len(pressure)>1 and all(type(m) is type(w) is int for m,w in pressure)
          and all(a<c and b<d for (a,b),(c,d) in zip(pressure,pressure[1:])),
          '监测时钟倒退或缺失')
    mono=[p[0] for p in pressure]
    def mark(row):
        ms,ns,value=row
        # 模块在本帧工作进程返回后才采 CPU，下一步进入工作进程时该值已经形成。
        j=ms//50+1
        out=dict(ms=ms,value=value,frame_ns=ns,before_observed_gate=None)
        if j==len(rows):
            return out
        after=rows[j][1]
        k=bisect_right(mono,after)
        if k==len(pressure):
            return out
        m,w=pressure[k]
        nominal=m-clock['start_ns']
        wall=w-clock['start_wall_ns']
        check(0<nominal<clock['read_ns']-clock['start_ns'] and 0<wall<clock['read_wall_ns']-clock['start_wall_ns'],
              '后继时钟不在采样窗口')
        return dict(out,following_ns=after,observer_ns=m,observer_wall_ns=w,wall_delta_ns=wall,
                    mono_delta_ns=nominal,before_observed_gate=max(wall,nominal)<EARLIEST_NS)
    first=next(q for q in rows[1:] if q[2]>limit)
    return dict(first=mark(first),peak=mark(peak),frames=len(rows),
                max_clock_difference_ns=max(abs((m-clock['start_ns'])-(w-clock['start_wall_ns'])) for m,w in pressure))


def collect(name):
    sampling=sr.collect(HERE,name,HERE/'sampling-stamps.json',[])
    check(sampling==read(HERE/'sampling-review.json'),'同版采样凭证不符')
    ck=read(EVIDENCE/f'checkpoint-R1-{name}.json')
    records=sr.indexed(ck['records'])
    raw=(EVIDENCE/'rules.json').read_bytes()
    rules=json.loads(raw)
    cpu_rule=rules['metrics']['cpu_pct']
    check(sha(raw)=='5ddbf56aa2a3cbe07ca91b1ab13558efb1e3b98a6bcd685293a1029b2c8523cd'
          and cpu_rule['limit']==100 and cpu_rule['direction']=='lower' and cpu_rule['unit']=='%',
          '冻结规则或单核上限变化')
    for old in sampling['legacy']:
        d=source_directory(old['source'])/'S'
        check(old['post_sha256'] in sr.POST and tuple(sha(sr.small(d/k)) for k in
              ('tools/tad_sim/module.py','adapter/tad_ros_runtime.py'))==MODULES[old['post_sha256'][:12]],
              '历史部署版本、计量顺序或复核门不同')
    pairs=[]
    for pair in sampling['pairs']:
        c=pair['car']
        n,token=c['slot'],c['token']
        origin=source_directory(pair['source'])
        rec=records[n]
        check(rec['token']==token and rec['source']==origin.name,'运行身份错误')
        item=dict(slot=n,previous=pair['previous'],source=origin.name,token=token,verdict=c['algorithm'],
                  manifest=rec['manifest_sha256'],cpu=None)
        if c['cpu'] is not None:
            run=read_run(origin/'S/runs/tad-sim/runs',token)
            check(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==n
                  and sha((run.path/'manifest.json').read_bytes())==rec['manifest_sha256'],'锁定身份不符')
            obs=sr.small(origin/'pressure'/f'{n}-{token}.json')
            data=json.loads(obs)
            check(data['stage']==origin.name and data['token']==token and data['slot']==n
                  and data['columns'][:2]==['mono_ns','wall_ns']
                  and len(data['samples'])==c['pressure']['samples'],'同车监测列、身份或数量变化')
            item['pressure']=sha(obs)
            item['cpu']=timing(run.frames({'resources'}),c['cpu'],pair['clock'],
                               [v[:2] for v in data['samples']],cpu_rule['limit'])
        else:
            check(c['algorithm']=='证据不足','原指标缺失原因不符')
        pairs.append(item)
    check(len(pairs)==len({p['token'] for p in pairs})==48,'相邻发车复核不完整')
    return dict(source=name,ledger=sampling['ledger'],sampling=digest(sampling),rules=sha(raw),pairs=pairs,
                cpu_rule=cpu_rule,unknown_external_load=True,signed_off=False)


def render(data):
    rows=data['pairs']
    measured=[r for r in rows if r['cpu'] is not None]
    check(measured,'未找到可核实的 CPU 记录')
    def count(key):
        return sum(r['cpu'][key]['before_observed_gate'] is True for r in measured)
    lines=['# 早期相邻发车的 CPU 超限时序','',
           f"与[采样窗口](../sampling-review.md)同源，关闭点 `{data['source']}`。旧流程共 {len(rows)} 对相邻实发，"
           f"{len(measured)} 辆后车有可判的 CPU 记录。以单核 100% 为上限，{count('first')} 辆已在旧版前车逐帧核查的"
           f"最早启动界限前观测到超限，其中 {count('peak')} 辆的全程峰值也能按此方法定位在界限前。"
           f"其余 {len(rows)-len(measured)} 辆无该项原判，留空。",'',
           '旧程序在后车开始满 65 秒后才允许启动前车逐帧核对。工作进程在返回前记下本步单调钟，'
           'SDK 在收到返回后取 CPU 时间，下一步时标提供前一步计量的上界。'
           '取上界之后第一条整机监测时钟对，分别按开始时的单调钟和墙钟计算经过时间。'
           '仅在两者均严格小于 65 秒时记为“早于”。仅知上界在界限之后或缺少后继点时写“未证实”，不能反推超限发生在复核期间。'
           '逐车原件摘要、时刻、后继时标及观测时钟残差见[复算数据](cpu-order.json)。','',
           '**结论范围**　这些记录能核对已出现的超限和真实峰值，无法排除未采样的瞬时校时、日志与独立回放进程、其他工作负载或共享资源影响。'
           '不据此推定重叠导致或未导致性能变化，不改任何原判或通过率。','',
           '| 前车 → 后车 | 原判 | 首超时刻（仿真毫秒） | 首超值 % | 首超与界限 | 峰值时刻（仿真毫秒） | 峰值 % | 峰值与界限 |',
           '|---|---|---:|---:|---|---:|---:|---|']
    def fields(m):
        verdict='早于' if m['before_observed_gate'] is True else '未证实'
        return f"{m['ms']} | {m['value']:.4f} | {verdict}"
    for r in rows:
        lead=f"| {r['previous']} → [{r['slot']}](../review.html#slot={r['slot']}) | {r['verdict']} | "
        lines.append(lead+((fields(r['cpu']['first'])+' | '+fields(r['cpu']['peak'])) if r['cpu']
                           else '— | — | — | — | — | —')+' |')
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    data=collect(args.source)
    note=render(data)
    for suffix,body in [('json',json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'),('md',note)]:
        p=Path(__file__).resolve().with_name('cpu-order.'+suffix)
        if args.save and not p.exists():
            with p.open('x',encoding='utf-8') as f:
                f.write(body)
        check(p.resolve(strict=True)==p and p.read_text()==body,'交付表与重算不一致')
    print(note.splitlines()[2])
