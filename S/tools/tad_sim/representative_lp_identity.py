"""S09 LP 双观察的原始端点核实。只允许名称解析暂缓，标识不可换代。"""
import json
import os
from pathlib import Path
import re
from time import monotonic_ns

from formal import require
import representative_lp_restart as lp

VERSION = 'lp-dual-v2'
SHARED_VERSION = 'lp-dual-v3'
TYPES = {lp.INPUT:'ld_decider_msgs/msg/PlanningInput', lp.OUTPUT[0]:'ld_planning_msgs/msg/TrajectoryInfos',
         lp.OUTPUT[1]:'ld_decider_msgs/msg/PlanningResult'}
UNKNOWN = ('_NODE_NAMESPACE_UNKNOWN_', '_NODE_NAME_UNKNOWN_')
EXPECTED = ('/',lp.LP)
SIDES = ('primary','fresh')
HISTORY = {4268:'c1491332d3454185bc130bc2d1b0afbc',3944:'5365dfc8b73b4af1aa44e41241f88984'}


def capture(node, destination):
    """先保存原始值再判别。查询异常时仍保留此前已读取的通道。"""
    for topic in TYPES:
        read = node.get_subscriptions_info_by_topic if topic==lp.INPUT else node.get_publishers_info_by_topic
        destination[topic]=[]
        for e in read(topic):
            destination[topic].append([e.node_namespace,e.node_name,bytes(e.endpoint_gid).hex(),e.topic_type])
        destination[topic].sort()


def baseline(before,raw):
    """重启前以本次同域原观察绑定共享订阅端。话题的方向固定，只有 INPUT 查订阅。"""
    require(lp.generation(before) and isinstance(raw,dict) and raw.keys()==TYPES.keys(),
            'LP 重启前话题不完整')
    roles={}
    seen=set()
    names=set()
    for topic,kind in TYPES.items():
        prior=[]
        require(isinstance(raw[topic],list),'LP 重启前缺少端点列表')
        for row in raw[topic]:
            require(isinstance(row,list) and len(row)==4 and all(type(s) is str and s for s in row),
                    'LP 重启前记录不完整')
            ns,name,gid,typ=row
            require(ns.startswith('/') and name!=UNKNOWN[1] and typ==kind and len(gid)==len(before[topic][0])
                    and re.fullmatch('[0-9a-f]{32,}',gid) and int(gid,16) and gid not in seen,
                    'LP 重启前标识、类型或具名身份无效')
            seen.add(gid)
            if (ns,name)==EXPECTED:
                prior.append(gid)
            else:
                require(topic==lp.INPUT and name!=lp.LP and (ns,name) not in names,
                        '重启前异名发布者或共享订阅者不唯一')
                names.add((ns,name))
                roles[gid]=(ns,name)
        require(prior==before[topic],'LP 重启前端点变化')
    require(roles,'重启前缺少共享输入订阅基准')
    return roles


def blocked(graph,rows):
    """身份待核实时禁止两类输出。缺少双路确认的输出本身也不能放行。"""
    if not graph:
        return False
    return any(rows.get(topic) and (graph.get('pending') or topic in graph.get('unconfirmed_outputs',()))
               for topic in lp.OUTPUT)


class Identity:
    """仅属一次重启。本路见到新端点后不可消失，解析后不可回退。"""
    def __init__(self,before,base=None):
        require(lp.generation(before),'LP 初始代次不唯一')
        self.before=before
        self.base=base
        self.peers=baseline(before,base) if base is not None else None
        self.subscribed={('primary',g):True for g in self.peers or {}}
        self.version=SHARED_VERSION if self.peers is not None else VERSION
        self.known={}
        self.published={}
        self.requested=False

    def observe(self,raw):
        from representative_lp_dual import unambiguous
        require(isinstance(raw,dict) and set(raw)==set(SIDES),'LP 两路原始观察缺失')
        prior={v[0] for v in self.before.values()}
        resolved={}
        candidates=dict(self.published)
        known={}
        pending=[]
        observed={}
        waiting=[]
        for side in SIDES:
            entries=raw[side]
            require(isinstance(entries,dict) and entries.keys()==TYPES.keys(),'LP 原始话题缺失')
            result=resolved[side]={k:[] for k in TYPES}
            seen=set()
            for topic,expected_type in TYPES.items():
                require(isinstance(entries[topic],list),'LP 原始端点字段异常')
                for row in entries[topic]:
                    require(isinstance(row,list) and len(row)==4 and all(type(x) is str and x for x in row),
                            'LP 原始端点结构异常')
                    ns,name,gid,kind=row
                    require(len(gid)==len(self.before[topic][0]) and re.fullmatch('[0-9a-f]{32,}',gid)
                            and int(gid,16) and gid not in seen,'LP 端点为空、格式异常或重复')
                    seen.add(gid)
                    unresolved=(ns,name)==UNKNOWN
                    require(unresolved or (ns!=UNKNOWN[0] and name!=UNKNOWN[1]),'LP 名称和命名空间只缺一项')
                    if self.peers is not None:
                        if gid in self.peers:
                            key=side,gid
                            require(topic==lp.INPUT and kind==expected_type and
                                    (unresolved or (ns,name)==self.peers[gid]) and
                                    not (unresolved and (self.subscribed.get(key) or self.requested)),
                                    '共享订阅者身份改变、回退或跨通道复用')
                            observed[key]=not unresolved
                            if unresolved:
                                waiting.append([side,topic,gid])
                            continue
                        require(unresolved or (ns,name)==EXPECTED,
                                '规划输出出现其他发布者或共享输入新增未绑定订阅者')
                    if not unresolved and (ns,name)!=EXPECTED:
                        # 已知的其他输入订阅者从来不是 LP 身份或输出凭证。
                        require(topic==lp.INPUT and name!=lp.LP and gid not in prior
                                and gid not in candidates.values(), '规划输出出现其他发布者或端点身份冲突')
                        continue
                    require(kind==expected_type,'LP 话题类型不符')
                    if gid in prior:
                        require(not unresolved and side=='primary' and self.before[topic]==[gid],
                                '旧端点在独立观察、其他话题或未知身份中出现')
                    else:
                        require(candidates.setdefault(topic,gid)==gid and
                                len(set(candidates.values()))==len(candidates),'LP 新标识替换、复用或混代')
                        key=side,topic
                        require(key not in known and not (unresolved and (self.known.get(key) or self.requested)),
                                'LP 端点重复、名称回退或请求后未核实')
                        known[key]=not unresolved
                        if unresolved:
                            pending.append([side,topic,gid])
                            continue
                    result[topic].append(gid)
                result[topic].sort()
        require(self.known.keys()<=known.keys(),'新端点在两路核实前消失')
        for side in SIDES:
            for ns,name,gid,_ in raw[side][lp.INPUT]:
                if (ns,name) not in (EXPECTED,UNKNOWN):
                    require(gid not in candidates.values(),'同一标识被其他节点使用')
        ready=unambiguous(self.before,resolved['primary'],resolved['fresh']) and not pending
        details={}
        if self.peers is not None:
            require(self.subscribed.keys()<=observed.keys(),'已见共享订阅端消失')
            missing=sorted(set(self.peers)-{k for side,k in observed if side=='fresh'})
            uncertain=[k for k in lp.OUTPUT if not resolved['fresh'][k]
                       or resolved['fresh'][k][0] not in resolved['primary'][k]]
            details=dict(peer_pending=waiting,peer_missing=missing,unconfirmed_outputs=uncertain)
            ready=ready and not waiting and not missing
            self.subscribed=observed
        require(not self.requested or ready,'LP 请求后身份不再完整')
        self.known,self.published=known,candidates
        return dict(**resolved,pending=pending,joint=ready,**details)

    def replay(self,sample,live):
        """从原始观察重演本步和服务前后观察，拒绝自行标注的 ready 或删除的待核实项。"""
        data=self.observe(sample.get('raw'))
        require(all(sample.get(k)==v for k,v in data.items()),'LP 原始观察与核实结果不一致')
        expect=data['joint'] and (not self.requested or live is not None)
        require(('recheck' in sample)==expect,'LP 请求或回读复查次数错误')
        if expect:
            again=self.observe(sample['recheck'])
            require(again['joint'] and again['fresh']==data['fresh'],'LP 参数鉴权前后端点变化')
        require(not self.requested or sample['requested'],'LP 请求状态回退')
        if sample['requested']:
            require(data['joint'],'LP 代次未确认即请求参数')
        if live is not None:
            require(self.requested and sample['requested'] and sample.get('confirmed'),
                    'LP 参数请求与确认未分步')
            last=sample['confirmed']
            again=self.observe(last.get('raw'))
            require(again['joint'] and again['fresh']==data['fresh']
                    and all(last.get(k)==v for k,v in again.items()),'LP 最终双路复查不符')
        self.requested=sample['requested']


def reject(runtime,restart,exc,ms,*,frame=None):
    """单独落盘，绝不进入 SDK、完成索引或可接受的上线凭证。首次失败只写一次。"""
    if getattr(restart,'refused',False):
        return
    restart.refused=True
    folder=getattr(runtime,'run_dir',None)
    if folder is None:
        return
    path=Path(folder)
    require(path.is_absolute() and path.resolve(strict=True)==path and
            re.fullmatch('[0-9a-f]{32}',path.name) and path.parent==runtime.root/'runs/tad-sim/runs',
            'LP 拒绝材料目录无效')
    observer=restart.observer
    version=SHARED_VERSION if 'baseline' in (getattr(restart,'sent',None) or {}) else VERSION
    data=dict(version=version,scope=path.name,ms=ms,wall_ns=monotonic_ns(),phase=restart.phase,
              domain=runtime.domain,reason=str(exc),exception=type(exc).__name__,accepted=False,
              stamps=restart.stamps,process={k:getattr(restart,k,None) for k in ('sent','offline','spawned')},
              stage=getattr(observer,'stage',None),observations=getattr(observer,'attempt',None),
              prior=getattr(observer,'last',None),requested=restart.future is not None)
    if frame is None:
        rows=getattr(getattr(runtime,'wire',None),'rows',{})
    else:
        graph,rows,previous,final=frame
        data.update(stage='pending-output-at-frame-end' if final else 'pending-output-after-spin',
                    observations=graph,prior=previous)
    evidence={topic:rows[topic] for topic in lp.OUTPUT if rows.get(topic)}
    if evidence:
        # 保留拒绝时真实收到的全部 CDR、入口序号和时钟，不合成 SDK 帧。
        data['rejected_outputs']=evidence
    with (path/'lp-rejection.json').open('x',encoding='utf-8') as stream:
        json.dump(data,stream,ensure_ascii=False,allow_nan=False,sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    fd=os.open(path,os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
