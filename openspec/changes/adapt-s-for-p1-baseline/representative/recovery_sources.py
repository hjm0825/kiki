"""S09 关闭时独立核对重启身份、急停和导航响应。只读本车原档案。"""
import re

from review_index import check,digest,read


def identity_history(graphs,before,after,base=None):
    """独立从两个观察端的原字段追踪到最终获核实的唯一标识。"""
    types={'/local_planner/planning_input':'ld_decider_msgs/msg/PlanningInput',
           '/trajectory_infos':'ld_planning_msgs/msg/TrajectoryInfos',
           '/local_planner/planning_result':'ld_decider_msgs/msg/PlanningResult'}
    old={v[0] for v in before.values()}
    new={v[0] for v in after.values()}
    prior={}
    subscribers={}
    tracked={}
    if base is not None:
        check(isinstance(base,dict) and base.keys()==types.keys(),'输入基准话题缺失')
        used=set()
        for topic,kind in types.items():
            ids=[]
            for ns,name,gid,typ in base[topic]:
                check(ns.startswith('/') and name and name!='_NODE_NAME_UNKNOWN_' and typ==kind and
                      re.fullmatch('[a-f0-9]{32,}',gid) and len(gid)==len(before[topic][0]) and int(gid,16)
                      and gid not in used and gid not in new,'基准端点重用、类型或名称错误')
                used.add(gid)
                if (ns,name)==('/','local_path_planner'):
                    ids.append(gid)
                else:
                    check(topic=='/local_planner/planning_input' and name!='local_path_planner'
                          and (ns,name) not in subscribers.values(),'共享端角色或方向异常')
                    subscribers[gid]=(ns,name)
                    tracked['primary',gid]=True
            check(ids==before[topic],'端点与退出前观察不符')
        check(bool(subscribers),'共享输入基准为空')
    requested=False
    pending_ms=[]
    def read_pair(raw):
        check(isinstance(raw,dict) and set(raw)=={'primary','fresh'},'原始双路发现缺失')
        views={}
        pending=[]
        current={}
        pending_peers=[]
        found={}
        for side in ('primary','fresh'):
            check(raw[side].keys()==types.keys(),'话题数量发生变化')
            gids=set()
            views[side]={k:[] for k in types}
            for topic,kind in types.items():
                for ns,name,identity,typ in raw[side][topic]:
                    check(identity not in gids and re.fullmatch('[0-9a-f]{32,}',identity)
                          and len(identity)==len(before[topic][0]) and int(identity,16)>0 and typ and ns and name,
                          '端点标识缺失或重复')
                    gids.add(identity)
                    unknown=ns=='_NODE_NAMESPACE_UNKNOWN_' and name=='_NODE_NAME_UNKNOWN_'
                    if base is not None and identity in subscribers:
                        key=side,identity
                        check(topic=='/local_planner/planning_input' and typ==kind and
                              ((ns,name)==subscribers[identity] or (unknown and not requested and not tracked.get(key))),
                              '共享输入原标识名称、类型、通道或状态发生变化')
                        if unknown:
                            pending_peers.append([side,topic,identity])
                        found[key]=not unknown
                        continue
                    if (ns,name)!=('/','local_path_planner') and not unknown:
                        check(base is None,'出现基准以外的订阅者或其他发布者')
                        check(topic=='/local_planner/planning_input' and name not in ('local_path_planner','_NODE_NAME_UNKNOWN_')
                              and ns!='_NODE_NAMESPACE_UNKNOWN_' and identity not in old|new,'异名发布者或标识复用')
                        continue
                    check(typ==kind,'消息类型改变')
                    if identity in old:
                        check(side=='primary' and identity==before[topic][0] and not unknown,'旧标识冲突')
                    else:
                        key=(side,topic)
                        check(identity==after[topic][0] and key not in current,'未知标识与最终身份不一致')
                        current[key]=not unknown
                        if unknown:
                            check(not requested and not prior.get(key),'身份回退或请求后变化')
                            pending.append([side,topic,identity])
                            continue
                    views[side][topic].append(identity)
                views[side][topic].sort()
        check(prior.keys()<=current.keys(),'已发现身份消失')
        prior.update(current)
        data=dict(**views,pending=pending,joint=len(current)==6 and not pending)
        if base is not None:
            check(tracked.keys()<=found.keys(),'已观察的基准端点消失')
            tracked.update(found)
            missing=sorted(gid for gid in subscribers if ('fresh',gid) not in found)
            unbound=[topic for topic in ('/trajectory_infos','/local_planner/planning_result')
                     if not all(current.get((side,topic)) for side in ('primary','fresh'))]
            data.update(peer_pending=pending_peers,peer_missing=missing,unconfirmed_outputs=unbound,
                        joint=data['joint'] and not missing and not pending_peers)
        return data
    for t,g in graphs:
        v=read_pair(g.get('raw'))
        check(all(g.get(k)==w for k,w in v.items()),'双路标识、占位状态或解析结果不匹配')
        if v['pending']:
            pending_ms.append(t)
        confirm=t==graphs[-1][0]
        expected=v['joint'] and (not requested or confirm)
        check(('recheck' in g)==expected and (not expected or read_pair(g['recheck'])['joint']),
              '参数前后的双路观察不全')
        if confirm:
            check(requested and g.get('confirmed'),'无独立请求或终局复查')
            final=read_pair(g['confirmed'].get('raw'))
            check(final['joint'] and all(g['confirmed'].get(k)==w for k,w in final.items()),'终局复查不符')
        requested=g['requested']
    return pending_ms


def dual_observations(rows,events,proof,*,formal_run=False):
    """从原始 SDK 帧独立复算两路话题、旧代次残留、服务请求与上线确认。"""
    old,off,start,online=(events[k] for k in ('sent','offline','starting','online'))
    before,after=old['before'],online['after']
    topics={'/local_planner/planning_input','/trajectory_infos','/local_planner/planning_result'}
    check(old['domain']==start['domain']==off['observer_domain'] and off['observer_init_ns']>0
          and off['pidfd_exit'] is True and start['ms']==off['ms']+1000
          and 0<online['ms']-start['ms']<=15000 and set(before)==topics==set(after),'LP 独立观察起点或时限')
    graphs=[(v['ms'],v['process']['graph']) for v in rows if 'graph' in v['process']]
    check(proof==dict(count=len(graphs),digest=digest(graphs)) and graphs
          and [t for t,g in graphs]==list(range(start['ms']+50,online['ms']+1,50)),'LP 两路端点证据间断或被改动')
    seen=set()
    for e in (before,after):
        for ids in e.values():
            check(len(ids)==1 and re.fullmatch('[a-f0-9]{32,}',ids[0]) and int(ids[0],16)
                  and ids[0] not in seen,'LP 代次重复或端点缺失')
            seen.add(ids[0])
    def observe(v):
        main,fresh=v['primary'],v['fresh']
        check(set(main)==set(fresh)==topics,'观察话题缺失')
        ready=True
        for k in topics:
            a,b=main[k],fresh[k]
            check(len(set(a))==len(a) and set(a)<=set(before[k]+after[k]) and b in ([],after[k]),
                  '双观察出现未登记或重复的端点')
            ready=ready and b==after[k] and b[0] in a
        return ready
    historic=old['scope'] in ('c1491332d3454185bc130bc2d1b0afbc','5365dfc8b73b4af1aa44e41241f88984')
    base=old.get('baseline')
    if formal_run:
        check(historic or isinstance(base,dict),'新实录遗漏独立共享基准')
    version='lp-dual-v2' if re.fullmatch('[0-9a-f]{32}',old['scope']) and not historic else 'lp-dual-v1'
    if base is not None:
        check(not historic and isinstance(base,dict),'历史观察版本混用')
        version='lp-dual-v3'
    pending=identity_history(graphs,before,after,base) if version!='lp-dual-v1' else []
    if base is not None:
        for v in rows:
            sample=v['process'].get('graph')
            if sample:
                for k in v['lp_outputs']:
                    check(not sample['pending'] and k not in sample['unconfirmed_outputs'],'同帧存在未核实规划输出')
    request=None
    stale=[]
    for t,g in graphs:
        check(g['version']==version and g['ms']==t and g['domain']==old['domain']
              and g['old_pid']==old['old_pid']==off['old_pid']!=g['new_pid']==start['new_pid']==online['new_pid']
              and g['new_start']==start['new_start']>old['old_start']==off['old_start']
              and type(g['requested']) is bool and g['joint'] is (observe(g) and not g.get('peer_pending') and not g.get('peer_missing')),'LP 双路身份或发现状态不符')
        if any(before[k][0] in g['primary'][k] for k in topics):
            stale.append(t)
        if g['requested']:
            check(g['joint'],'双观察未通过即取参数')
            request=request or t
        else:
            check(request is None,'LP 参数请求后观察回退')
        if t==online['ms']:
            check(request and request<t and observe(g['confirmed']),'未收齐两次独立确认')
        else:
            check('confirmed' not in g,'上线前重复确认')
    return dict(count=len(graphs),digest=proof['digest'],request_ms=request,first_joint_ms=next(
                t for t,g in graphs if g['joint']),online_ms=online['ms'],elapsed_ms=online['ms']-start['ms'],
                old_present_ms=stale,domain=old['domain'],**(dict(pending_ms=pending,version=version) if version!='lp-dual-v1' else {}),
                **(dict(peer_wait_ms=[t for t,g in graphs if g['peer_pending'] or g['peer_missing']],
                        baseline=digest(base)) if base is not None else {}))


def lp_generation(setup,token,events):
    if not events:
        return
    old,off,new,live=(events[k] for k in ('sent','offline','starting','online'))
    params={k.partition('/')[2]:v for k,v in setup['parameters'].items() if k.startswith('local_path_planner/')}
    check(setup['token']==token==old['scope'] and not setup['differences']
          and len(params)==137 and digest(params)==old['parameters']==digest(live['parameters']),
          'LP 初次回读、退出前与重启后参数不是同一份')
    check(old['domain']==new['domain'] and 0<off['ms']-old['ms']<=5000
          and new['ms']==off['ms']+1000 and 0<live['ms']-new['ms']<=15000,
          'LP 域、退出或重启观察时限错配')
    channels={'/local_planner/planning_input','/trajectory_infos','/local_planner/planning_result'}
    seen=set()
    for table in (old['before'],live['after']):
        check(set(table)==channels and all(len(entries)==1 for entries in table.values()),
              'LP 输入与输出端点不齐或不唯一')
        for entries in table.values():
            gid=entries[0]
            check(re.fullmatch('[0-9a-fA-F]{32,}',gid) and int(gid,16)>0 and gid.lower() not in seen,
                  'LP 重启前后端点无效或复用')
            seen.add(gid.lower())


def navigation(lines):
    found={}
    for n,line in enumerate(lines,1):
        for msg in re.finditer(r'\[ui(pause|continue)_cb\] control is \s*(\S+)',line):
            found.setdefault(msg[1],dict(line=n,state=msg[2],text=line.strip()))
        if len(found)==2:
            break
    return found


def emergency(lines):
    found={}
    for file,n,line in lines:
        if 'ERRORCODE001 [AEB]' in line and 'e_stop=true, raw_data=0x1' in line:
            key='callback'
        elif 'ERRORCODE003 [AEB]' in line and 'e_stop=1' in line:
            key='protection'
        elif '[AEB] 急停按钮已释放' in line:
            key='release'
        else:
            continue
        found.setdefault(key,dict(file=file,line=n,text=line.strip()))
    return found


def lp_lines(path):
    from recording_storage import logs,open_log
    for file in logs(path,'glog/*/local_path_planner/local_path_planner_2*'):
        name=str(file.relative_to(path))
        with open_log(path,file) as stream:
            for n,line in enumerate(stream,1):
                yield name,n,line


def corroborate(first,run,marks,details):
    """未越线、无继续或无按钮事件时，允许保留空回执。没有独立授权证明时不推定已恢复。"""
    if first==3943:
        events=details['lp_restart']['events']
        if events:
            lp_generation(read(run.path/'module-readback.json'),run.run_id,events)
    elif first in (3973,4021):
        kind,key=('emergency','emergency_pressed') if first==3973 else ('control_loss','link.emergency')
        lp=details[kind]['lp']
        if key in marks or lp:
            check(emergency(lp_lines(run.path))==lp,'LP 急停回调、保护或释放原文错位')
    elif first==4003:
        stated=details['old_plan']['responses']
        if 'plan.pause' in marks or 'plan.continue' in marks or stated:
            from recording_storage import open_log
            with open_log(run.path,run.path/'native-planning.log') as lines:
                check(navigation(lines)==stated,'P1 导航回调原文、行号或响应状态错位')
