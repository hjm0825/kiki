"""从同一关闭快照挑选九类演示候选，只使用已验证的原始触发帧。"""
import argparse
import json
import re

from desktop_review import tasks
from review_index import CATEGORIES, EVIDENCE, HERE, build, check, read, digest


# 每类优先演示能把条件、实际回执与运动分开的时间点。只在冻结选样内选片。
PREFER={
    'S01':([259,244], [('event_capture','感知首次反映障碍变化'),('event_braking','实测开始减速'),('stopped','确认停稳')]),
    'S02':([586,406], [('visible','首个障碍可见'),('planner_stop','跟踪回执标记规划停车'),('stopped','确认停稳')]),
    'S03':([652,973], [('entry','车头进入'),('front_out','车头驶出'),('rear_out','车尾驶出')]),
    'S04':([3004,2983,2812,2224], [('first_conflict','目标进入冲突区'),('first_free','目标清空'),
             ('first_rear_clear','整车通过'),('first_shift','目标开始横移'),('first_out','前车完全驶离'),
             ('first_overlap','开始占用主车空间'),('first_follow_ms','收到跟随决策'),('first_brake','记录到减速')]),
    'S05':([3181,3208,3238], [('entry.A.1','本次入区'),('permit.valid','发出本次许可'),
             ('permit.echo','收到许可回显'),('cross.A.1','后轴经过停车点'),('stopped','确认停稳'),
             ('permit.invalid','无效区域信号')]),
    'S06':([3406,3430], [('parallel','进入月台平行段'),('over_limit','轨迹复算目标速度超限'),
             ('closest','最近外廓净距'),('measured_stopped','零速档实测停稳'),('distance_missing','测距断流')]),
    'S07':([3661,3676], [('occupied','S 复算侧方占用'),('renamed','感知输出换号'),
             ('pedestrian_crossing','行人实际横穿'),('active','区域激活')]),
    'S08':([3682,3799,3703], [('observed_objects','S 发出含目标的观测'),('simultaneous_stop_and_wait','停稳期间的等待消息'),
             ('freeze_frozen','冻结世界'),('freeze_resumed','恢复推进'),('remove','清障输入'),('stopped','确认停稳')]),
    'S09':([3901,3919,4003,3943], [('fault','故障输入生效'),('input_restored','输入恢复'),
             ('fresh_plan','实收恢复时刻或之后的有效规划'),('emergency_pressed','模拟急停按下'),('emergency_stopped','急停后确认停稳'),
             ('ordinary_continue','普通继续请求'),('lp.offline','规划进程离线'),('lp.online','进程回读恢复'),
             ('plan.pause','发出导航暂停'),('plan.continue','停稳后请求继续'),('link.cut','控制请求被截断'),
             ('link.emergency','叠加急停'),('locate.request_seen','实收定位切换请求')])
}
FALLBACK=[('trigger','规定事件触发'),('observed_objects','S 发出含目标的观测'),('stopped','实际停稳'),
          ('first_valid_plan','首份有效规划'),('started','实际起步'),('last','观察结束')]


def candidates(data, lease):
    check(lease['source']==data['source'],'控制时效核对与报告来源不同')
    by_slot={r['slot']:r for r in lease['runs']}
    groups={k:[] for k in CATEGORIES}
    for row in data['rows']:
        if ('selection' not in row or row['kind']!='原始' or not row.get('triggered')
                or row.get('platform')!='通过' or 'lease_review' in row or not row.get('token')):
            continue
        n=row['slot']
        audit=by_slot[n]
        check(audit['token']==row['token'] and audit['kind']=='original','控制核对与实录错位')
        if audit['motion'] or any(v['moving'] for v in audit['stale']):
            continue
        cond=data['conditions'][row['cid']]
        cat=cond['category']
        preferred, keys=PREFER[cat]
        points={}
        stamps={tag[7:]:t for t,labels,*rest in row['frames'] for tag in labels if tag.startswith('review.')}
        for key,label in keys+FALLBACK:
            t=stamps.get(key)
            if type(t) not in (int,float) or t%50 or t<0:
                continue
            if len(points)==3:
                break
            if key not in dict(keys) and len(points)>=2:
                continue
            points.setdefault(int(t),dict(slot=n,ms=int(t),category=cat,label=label,event=key))
        if not points:
            continue
        score=(bool(audit['spans'] or audit['stale']), row['first'] not in preferred,
               preferred.index(row['first']) if row['first'] in preferred else len(preferred),
               -sum(v['event'] in dict(keys) for v in points.values()),n)
        groups[cat].append((score,sorted(points.values(),key=lambda v:v['ms'])))
    return dict(source=data['source'],snapshot=data['snapshot'],
                points=[point for cat,items in groups.items() if items for point in min(items)[1]],
                missing=[cat for cat,items in groups.items() if not items])


def validated(snapshot):
    data=build(snapshot)
    proof=read(HERE/("lease-"+data['source']+".json"))
    plan=candidates(data,proof)
    verification,work=tasks(snapshot,plan)
    check(len(plan['points'])==sum(t['action']=='formal-sample' for t in work)
          and all(t['triggered'] for t in work if t['action']=='formal-sample'),
          '实机候选数或实测触发不符')
    return dict(plan,ledger=verification['ledger'],actions=digest(work))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot')
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+',args.snapshot),'关闭快照名称不符')
    demo=validated(EVIDENCE/args.snapshot)
    for cat in CATEGORIES:
        print(cat,[(pt['slot'],pt['ms'],pt['label']) for pt in demo['points'] if pt['category']==cat])
    if args.save:
        check(not demo['missing'],'尚缺实测演示条件 '+str(demo['missing']))
        target=HERE/f"demo-{demo['source']}.json"
        if target.exists():
            check(demo==read(target),'已有同版演示清单不同')
        else:
            with target.open('x',encoding='utf-8') as out:
                json.dump(demo,out,ensure_ascii=False,indent=2)
                out.write('\n')
