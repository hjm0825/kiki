"""从关闭的实机点验凭证重建现场复核入口。无在线依赖，逐项校验来源和截图。"""
import argparse
from collections import defaultdict
from html import escape
from pathlib import Path
import re

from desktop_review import finalize,folder,tasks
from review_index import CATEGORIES,KINDS,REPORTS,EVIDENCE,HERE,build,check,read,render as main_page,unique

FAILURE={'失败','场景无效'}

SOURCES={
    'S01':'障碍增删由 S 设定。感知标记表示观测已反映变化，减速按仿真加速度判断。另查 P1 是否收到规划输入。',
    'S02':'障碍可见取自感知输出，规划停车标记取自跟踪状态。车辆是否停稳按实测速序列判断。',
    'S03':'按场地边界和主车实测位姿复算车头、车尾通过时刻。进入或驶出不代表全程无接触。',
    'S04':'目标运动由脚本设定，冲突、清空和驶离按实测外廓复算。跟随或放行须另查同一目标的决策回执。',
    'S05':'许可是模拟输入，回显只说明收到了匹配的报文。P1 放行须查决策日志，实际过点由后轴位置复算。',
    'S06':'月台轮廓和测距输入由 S 提供，规划目标按实收轨迹计算。实速与外廓净距分别核对。',
    'S07':'区域和行人由脚本设定，侧方占用由 S 复算。感知换号或避碰本身不能证明区域专项逻辑生效。',
    'S08':'障碍观测由 S 发布。等待消息须核对 P1 原始回调。仅凭停车或等待不能判定 NAV 已登记阻塞或开始重搜。',
    'S09':'中断和恢复由 S 注入。分开核对新规划的来源时刻、实际接受的控制序号和主车运动。不能由输入恢复推断重新授权。',
}


def event_labels(category,frame,point):
    """同一截图保留所有命中演示清单的事件。帧时刻不表示回调先后。"""
    from demo_plan import FALLBACK, PREFER
    titles=dict(FALLBACK+PREFER[category][1])
    labels=[label for event,label in titles.items() if 'review.'+event in frame[1]]
    check(point['label'] in labels and point['ms']==frame[0], '演示说明与实录关键帧不符')
    return ' · '.join([point['label']]+[label for label in labels if label!=point['label']])


def group_positions(data):
    """逐类核对“全部场景”的条件顺序。报告按首次出现的位置分组，补测与诊断不增加组数。"""
    originals=defaultdict(list)
    for row in data['rows']:
        if row['kind']=='原始':
            originals[row['cid']].append((row['slot'],row['rep'],row['first']))
    check(originals.keys()==data['conditions'].keys(),'实机条件与原始位置集合不符')
    sections=defaultdict(list)
    # review_index.build 按九类专项 groups 数组的顺序插入条件，桌面不再排序。
    for cid,condition in data['conditions'].items():
        sections[condition['category']].append(cid)
    result={}
    for cat,groups in sections.items():
        last=0
        for i,cid in enumerate(groups,1):
            rows=sorted(originals[cid])
            first=rows[0][0]
            check(first>last and rows==[(first+j,j+1,first) for j in range(3)],
                  f'{cat} 条件顺序、原始组首或重复号不符')
            last=first+2
            result[cid]=(i,len(groups))
    return result


STYLE="""
:root{--ink:#15343b;--sub:#46636c;--teal:#00695c;--line:#ccdcde;--bg:#f0f5f5;color:var(--ink);font:16px/1.65 system-ui,"Noto Sans CJK SC",sans-serif;background:var(--bg)}
*{box-sizing:border-box}body{max-width:1390px;margin:auto;padding:30px clamp(14px,3vw,44px) 50px}
header,section{margin-bottom:32px}h1,h2,p{margin:0 0 12px}h1{font-size:clamp(25px,3.2vw,40px);font-weight:650;line-height:1.3}
h2{font-size:23px;letter-spacing:.01em}h3{font-size:16px;margin:0 0 7px}
a{color:var(--teal);text-underline-offset:3px;text-decoration-thickness:1px}a:hover{color:#844513}
a:focus-visible,summary:focus-visible{outline:3px solid #b96a23;outline-offset:3px}
.meta,.links,nav{display:flex;align-items:center;gap:6px 18px;flex-wrap:wrap}
.meta{color:var(--sub);font-size:14px;justify-content:space-between;margin-bottom:14px}.meta b{color:#8a4b12}
.links{font-size:14px}.muted,small{color:var(--sub);font-size:14px}
code{overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
nav{border-block:1px solid #8fafb3;padding:14px 0;margin:21px 0}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(325px,100%),1fr));gap:15px;margin:15px 0}
article{border:1px solid var(--line);background:white;border-radius:8px;overflow:hidden}
article div{padding:12px 16px}article img{width:100%;height:auto;display:block;background:#d6e3e4}
article a{font-size:14px} section{scroll-margin-top:16px}section:target h2{color:var(--teal)}
details,.sheet{background:white;border:1px solid var(--line);padding:12px 17px;border-radius:6px}
summary{cursor:pointer;font-weight:620}.sheet{overflow:auto;border:0;padding:4px 0}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px}
td,th{text-align:left;padding:9px 12px;vertical-align:top;border-bottom:1px solid var(--line)}
th{white-space:nowrap;color:var(--sub);background:#f6f9f9}td:first-child,td:last-child{white-space:nowrap}
.measured{font-variant-numeric:tabular-nums;color:var(--sub);font-size:14px}section .links{margin:4px 0 8px}
@media print{section,article{break-inside:avoid}body{padding:0}summary{display:none}.cols{grid-template-columns:repeat(3,1fr)}}
"""


def link(address,title):
    check(not re.match(r'(?i)^\s*(?:[a-z][a-z0-9+.-]*:|/)',address),'只允许相对路径')
    return f'<a href="{escape(address)}">{escape(str(title))}</a>'


def refs(record):
    files=record['files']
    report,=[x for x in files if x.endswith('.png') and '回放' not in Path(x).name]
    proof,=[x for x in files if x.endswith('.json')]
    image=[x for x in files if x.endswith('.png') and '回放' in Path(x).name]
    check(len(image)==int(record['action'] not in ('formal-gap','formal-interruption')),'报告或回放截图不完整')
    return '　'.join([link(report,'报告截图'),*(link(x,'回放截图') for x in image),link(proof,'凭证')]),image


def table(head,rows):
    headers=''.join(f'<th scope="col">{escape(h)}</th>' for h in head)
    body=''.join('<tr>'+''.join(f'<td>{field}</td>' for field in row)+'</tr>' for row in rows)
    return f'<div class="sheet"><table><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table></div>'


def render(data,proof):
    check(proof['signed_off'] is False and proof['source']==data['source'] and
          proof['batch']==data['batch'],'实机复核身份错误或存在代签')
    by_slot=unique(data['rows'],'slot')
    positions=group_positions(data)
    samples=defaultdict(list)
    failures=defaultdict(list)
    interruptions=defaultdict(list)
    failed={n for n,item in by_slot.items() if item['status'] in FAILURE}
    stopped={n for n,item in by_slot.items() if item['status']=='执行中断'}
    evidence=defaultdict(list)
    missing={r['slot'] for r in data['rows'] if r['status']=='证据不足'}
    gaps=[]
    errors=[]
    for r in proof['checked']:
        n=r['slot']
        item=by_slot[n]
        cat=r['category']
        check(cat==data['conditions'][item['cid']]['category'],'专项与索引不符')
        where=link(f'review.html#slot={n}',f'{cat} · {n}')
        links,_=refs(r)
        if r['action']=='formal-interruption':
            from representative_interruption import SLOTS
            check(n in stopped and n in SLOTS,'中断说明重复或与索引不符')
            stopped.remove(n)
            inc=SLOTS[n]
            check(item['kind']==KINDS[inc.KIND] and item['rep']==inc.repetition
                  and item.get('parent')==inc.PARENT and not item.get('token') and not item.get('frames')
                  and n==inc.SLOT and cat=='S09' and item['status']=='执行中断'
                  and item['interruption']==inc.marker() and r['interruption']==inc.PROOF
                  and r['arg']==inc.TOKEN and r['ms']==inc.marker()['last_ms']
                  and not {'ego','error_m'}.intersection(r),'中断与完整回放混淆')
            interruptions[cat].append([where,escape(item['kind'])+f' #{inc.repetition}',
                                       f'实录止于 {inc.LAST:,} ms，缺 {inc.LAST+50:,} ms 末帧',
                                       '无判定帧，无完整回放',links])
            continue
        if r['action']=='formal-gap':
            check('token' not in item and item['status']=='不支持','不支持项不应带实录')
            gaps.append([where,escape(item['reason']),links])
            continue
        check(r['ego']==1 and 0<=r['error_m']<.02 and r['arg']==item['token'],'回放实车或位置不符')
        errors.append(r['error_m'])
        if r['action']=='formal-sample':
            check(r['triggered'] and item['triggered'] and item['kind']=='原始' and item['platform']=='通过'
                  and re.fullmatch('[0-9a-f]{32}',item['token']),
                  '仅选平台有效的已触发原始场景')
            samples[cat].append(r)
        elif r['action']=='formal-evidence':
            decisions=[f[0] for f in item['frames'] if 'result' in f[1]]
            entry='回放判定帧' if decisions else '查看原始录制'
            detail=r['evidence']
            check(n in missing and item['gap']['target']=='证据复查' and detail['report']=='能力缺口'
                  and detail['follow']=='证据复查 · '+item['gap']['requirement']
                  and detail['entry']==r['label']==entry and (decisions or [0])==[r['ms']]
                  and any(f[0]==r['ms'] and ('result' if decisions else 'start') in f[1] for f in item['frames']),
                  '实录缺证的条目、说明或定位不符')
            missing.remove(n)
            frame=f"判定帧 {r['ms']:,} ms" if decisions else '录制首帧，未给出判定时刻'
            evidence[cat].append([where,escape(item['kind']),frame,escape(detail['reason']),
                                  escape(item['gap']['requirement']),links])
        else:
            check(r['action']=='formal-report' and n in failed,'失败位置重复或不符')
            failed.remove(n)
            failures[cat].append([where,escape(item['kind']),f"{r['ms']:,}",
                                  escape(item['status']+' · '+item['reason']),
                                  f"{1000*r['error_m']:.2f}",links])
    check(set(samples)==set(CATEGORIES) and len(gaps)==7,'九类实测或七项已核实能力缺口不全')
    check(not missing,'实录缺证入口未核完')
    total=sum(map(len,failures.values()))
    check(not stopped and not failed and total==sum(row['status'] in FAILURE for row in data['rows']),
          '失败或中断入口未核完')
    incidents=[r for r in data['rows'] if r['status']=='执行中断']
    original=sum(r['kind']=='原始' for r in incidents)
    retest=sum(r['kind']=='补测' for r in incidents)
    note=(f'{len(incidents)} 份中断说明（原始 {original}、补测 {retest}，仅查依据）、' if incidents else '')
    parts=['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; base-uri 'none'; form-action 'none'">""",
           f'<title>P1 基线 · 实机点验</title><style>{STYLE}</style></head><body>',
           '<header id="top"><div class="meta"><span>TAD Sim 1.0　/　T100　/　P1.0.0 + C1.0.0</span>',
           '<b>待用户实机确认</b></div><h1>九类专项实机点验</h1>',
           f'<p class="muted">快照 {escape(data["snapshot"])}　·　关闭副本 {escape(data["source"])}</p>',
           f'<p>核对 {sum(map(len,samples.values()))} 个专项时刻、{total} 个失败回放入口、{note}'
           f'{sum(map(len,evidence.values()))} 个实录缺证入口和 {len(gaps)} 类不支持依据。'
           f'有实录的回放均显示一辆主车，画面位置与记录位置的最大偏差为 {1000*max(errors):.2f} mm。</p>',
           '<div class="links">'+link('review.html','逐位置检索')+link('category-review.md','逐类计数')+
           link('failure-review.md','失败与性能')+link('review-guide.md','验收清单')+
           link('desktop-review.json','完整点验记录')+link('waiting-review.md','待接入依据')+'</div>',
           '<nav>'+''.join(link('#'+cat,cat+' '+title) for cat,title in CATEGORIES.items())+
           link('#gaps','不支持项')+'</nav>',
           '<p>在只读桌面打开“项目录制” → “正式基线报告与回放” → “九类专项”，筛选选“全部场景”。'
           '展开专项和对应条件，在指定位置展开“实录关键帧”，点击与下方截图相同的秒数。</p>',
           '<p>回放标题显示运行号前 8 位，点击可复制完整编号。回看进度每步 50 毫秒。'
           '点“退出回放”后可重新打开报告，继续核对下一帧或下一类。</p>',
           '<p class="muted">下方为实际桌面截图。触发条件沿用冻结方案，同一帧的多项事件不表示回调先后。'
           '车速为仿真实测。S 按实收 P1 轨迹及相应时刻的车辆位姿复算目标速度，所用规划可能早于画面，'
           '该值不能代替控制指令或专项回执。位置偏差只核对回放定位。点击位置号可查条件、参数、判定和关键帧。</p></header>']
    for cat,title in CATEGORIES.items():
        group=samples[cat]
        n,={x['slot'] for x in group}
        row=by_slot[n]
        cond=data['conditions'][row['cid']]
        index,count=positions[row['cid']]
        number=link(f'review.html#slot={n}',f"位置 {n} · 原始 #{row['rep']}")
        parts.extend([f'<section id="{cat}"><h2>{cat}　{escape(title)}</h2>',
                      f'<p>本类第 {index} 组（共 {count} 组）　<b>{escape(cond["name"])}</b></p>',
                      f'<p>{number}　·　平台通过　·　算法{escape(row["status"])}</p>',
                      f'<p class="muted">运行号 <code>{escape(row["token"])}</code></p>',
                      f'<p>触发条件　{escape(str(cond["trigger"]))}</p>',
                      f'<p class="muted">{escape(SOURCES[cat])}</p><div class="cols">'])
        for point in sorted(group,key=lambda x:x['ms']):
            ms=point['ms']
            frame,=[f for f in row['frames'] if f[0]==ms]
            links,images=refs(point)
            image,=images
            label=escape(event_labels(cat,frame,point) if proof.get('review') else point['label'])
            speed,target=(f'{x:.3f} m/s' if isinstance(x,(int,float)) else '未记录' for x in frame[4:6])
            parts.append(f'<article><a href="{escape(image)}"><img loading="lazy" src="{escape(image)}" '
                         f'alt="{cat} 位置 {n}，{ms} ms，{label}"></a><div><h3>{ms/1000:.2f} s　{label}</h3>'
                         f'<p class="measured">实测 {speed}　·　复算目标 {target}<br>'
                         f'回放定位偏差 {point["error_m"]*1000:.2f} mm</p>{links}</div></article>')
        parts.append('</div>')
        if failures[cat]:
            parts.extend([f'<details><summary>查看本类 {len(failures[cat])} 个失败回放入口</summary>',
                          table(['位置','类型','时刻 / ms','原判原因','偏差 / mm','实机记录'],failures[cat]),
                          '</details>'])
        if interruptions[cat]:
            parts.extend([f'<details><summary>查看本类 {len(interruptions[cat])} 份执行中断说明</summary>',
                          table(['位置','类型','锁定前缀','回放状态','实机记录'],interruptions[cat]),
                          '</details>'])
        if evidence[cat]:
            parts.extend([f'<details><summary>查看本类 {len(evidence[cat])} 个证据不足的实录</summary>',
                          table(['位置','类型','定位','原判摘要','待复核内容','实机记录'],evidence[cat]),
                          '</details>'])
        parts.append('<div class="links">'+link('#top','回到目录')+'</div></section>')
    parts.extend(['<section id="gaps"><h2>已证实不支持的范围</h2>',
                  '<p>每项依据列出一个实际打开的位置。未执行项没有实录，原生报告不提供回放按钮。待接入条件另列。</p>',
                  table(['示例位置','适用依据','实机记录'],gaps),'</section><h2>同一关闭库的六份报告</h2>',
                  '<div class="links">'+''.join(link(data['reports'][k],k) for k in REPORTS)+'</div>',
                  '<p class="muted">'+escape(data['batch'])+'　·　'+escape(data['source'])+'　·　'
                  +escape(proof['viewer'])+'</p></body></html>'])
    return '\n'.join(parts)+'\n'


def validated(path):
    from demo_plan import candidates
    data=build(path)
    check((HERE/'review.html').read_bytes()==main_page(data).encode(),'逐位置页面与快照不一致')
    demo=read(HERE/f"demo-{data['source']}.json")
    check(not demo['missing'] and demo['actions'] and demo['ledger'],'未固定演示清单')
    v,plan=tasks(path,demo)
    receipt=read(HERE/'desktop-review.json')
    view=folder(receipt['viewer'],v,path.name,require_review=True)
    chosen=candidates(data,read(HERE/f"lease-{data['source']}.json"))
    check(all(demo.get(k)==value for k,value in chosen.items()),
          '演示清单与同一快照和控制复核选出的原始样本不符')
    check(finalize(view,plan,v)==receipt,'关闭状态、实机凭证或截图发生变化')
    return render(data,receipt)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--check',action='store_true')
    opt=parser.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+',opt.snapshot),'快照名不符')
    html=validated(EVIDENCE/opt.snapshot)
    target=HERE/'desktop.html'
    if opt.check:
        check(target.read_bytes()==html.encode(),'现场点验页已变化')
    else:
        target.write_text(html,encoding='utf-8')
    print(target,opt.snapshot,len(html))
