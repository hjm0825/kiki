"""Q27.6 同域双路发现。退出凭证仅解释原观察节点里对应的旧端点，不能替代新代次证明。"""
import re
from time import monotonic_ns
from types import SimpleNamespace

from formal import require
import representative_lp_restart as lp

TOPICS = (lp.INPUT,*lp.OUTPUT)
VERSION = 'lp-dual-v1'


def unambiguous(old, primary, fresh):
    """等待未发现的端点，出现互相矛盾或第三方的证据时立即拒绝。"""
    require(lp.generation(old) and set(primary)==set(fresh)==set(TOPICS),'双观察话题或原代次缺失')
    prior = {old[k][0] for k in TOPICS}
    current = set()
    for k in TOPICS:
        a,b = primary[k],fresh[k]
        require(all(isinstance(v,list) and all(isinstance(gid,str) and re.fullmatch('[0-9a-f]{32,}',gid)
                    and int(gid,16) for gid in v) and len(set(v))==len(v) for v in (a,b)),
                '端点标识损坏或重复')
        candidate = set(a)-set(old[k]) | set(b)
        require(len(b)<=1 and len(candidate)<=1 and not candidate.intersection(prior|current),
                '存在未确认退出的端点、代次冲突或身份复用')
        current.update(candidate)
    return lp.generation(fresh,old) and all(fresh[k][0] in primary[k] for k in TOPICS)


def verify_sample(sent, offline, spawn, sample, t, live=None, *, state=None):
    """原始观察与复算共用的逐步证据约束。只有完整的二次确认才能发布上线回执。"""
    require(sample and sample['version']==(state.version if state is not None else VERSION) and sample['ms']==t and
            sample['domain']==sent['domain']==spawn['domain'] and
            sample['old_pid']==sent['old_pid']==offline['old_pid']!=sample['new_pid']==spawn['new_pid']
            and sample['new_start']==spawn['new_start']>sent['old_start']==offline['old_start']
            and offline['pidfd_exit'] is True and sent['ms']<offline['ms']==spawn['ms']-lp.DELAY
            and 0<t-spawn['ms']<=15000 and (t-spawn['ms'])%50==0
            and type(sample['requested']) is bool and type(sample['joint']) is bool,
            'LP 观察身份、离线或重启时限异常')
    if state is not None:
        require(state.before==sent['before'] and state.base==sent.get('baseline'),'LP 双路初始身份不一致')
        state.replay(sample,live)
    ready = unambiguous(sent['before'],sample['primary'],sample['fresh'])
    if state is not None and state.peers is not None:
        ready=ready and not sample['peer_pending'] and not sample['peer_missing']
    require(sample['joint'] is ready and (not sample['requested'] or ready),'参数请求早于双路代次核实')
    if live is None:
        require('confirmed' not in sample,'未上线时出现确认')
        return
    again = sample['confirmed']
    require(ready and sample['requested'] and live['after']==sample['fresh']==again['fresh']
            and unambiguous(sent['before'],again['primary'],again['fresh'])
            and live['new_pid']==spawn['new_pid'] and live['readback'] is True,
            'LP 回读期间代次、进程或双路端点变化')


class Observer:
    def __init__(self,domain,offline):
        require(offline.get('pidfd_exit') is True and type(offline['old_pid']) is int
                and offline['old_pid']>1 and type(domain) is int and domain>=0,
                'LP 独立观察必须在确认旧进程退出后建立')
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from rclpy.signals import SignalHandlerOptions
        import rclpy
        self.ctx = Context()
        self.executor = self.node = None
        self.domain = domain
        self.old = offline['old_pid']
        self.attempt=self.last=self.identity=self.review=None
        self.stage='新建独立观察'
        start = monotonic_ns()
        try:
            rclpy.init(args=[],context=self.ctx,domain_id=domain,signal_handler_options=SignalHandlerOptions.NO)
            self.node = Node('q28_lp_generation_review',context=self.ctx,
                             start_parameter_services=False,enable_rosout=False)
            self.executor = SingleThreadedExecutor(context=self.ctx)
            self.executor.add_node(self.node)
            require(self.ctx.get_domain_id()==domain,'独立观察不在本车 ROS 域')
            self.init_ns = monotonic_ns()-start
        except BaseException:
            self.close()
            raise

    def sample(self, runtime, restart, t):
        from representative_lp_identity import VERSION, SHARED_VERSION, Identity, capture, blocked
        base=restart.sent.get('baseline')
        self.stage='检查新进程'
        sample=self.attempt=dict(version=SHARED_VERSION if base is not None else VERSION,ms=t,domain=self.domain,old_pid=self.old,
                                 new_pid=restart.child.pid,new_start=restart.birth)
        require(self.domain==runtime.domain==runtime.node.context.get_domain_id()
                and self.old!=restart.child.pid and restart.birth==lp.born(restart.child.pid)
                and restart.spawned['new_pid']==restart.child.pid and restart.before==restart.sent['before'],
                '双路域不符或新 LP 身份改变')
        restart.check_child()
        for _ in range(4):
            self.executor.spin_once(timeout_sec=0.)
        if self.identity is None:
            self.identity=Identity(restart.before,base)
            self.review=Identity(restart.before,base)
        def inspect(place,key):
            self.stage=key
            raw=place[key]={'primary':{},'fresh':{}}
            capture(runtime.node,raw['primary'])
            capture(self.node,raw['fresh'])
            return self.identity.observe(raw)
        sample.update(inspect(sample,'raw'))
        if sample['pending'] or sample.get('unconfirmed_outputs'):
            # 解析期间的输出不能作为新规划数据使用。已有原始消息不删除。
            rows=getattr(getattr(runtime,'wire',None),'rows',{})
            require(not blocked(sample,rows),'LP 身份未核实期间收到规划输出')
        def recheck():
            again=inspect(sample,'recheck')
            require(again['joint'] and again['fresh']==sample['fresh'],'参数鉴权期间 LP 身份变化')
            self.stage='参数核验'
            return again['fresh']
        proof=None
        if sample['joint']:
            self.stage='参数核验'
            proof=restart.readback(SimpleNamespace(node=self.node,root=runtime.root,check_endpoints=recheck))
        sample['requested']=restart.future is not None
        if sample['requested']:
            require(sample['joint'] and sample['fresh']==restart.ids,'LP 请求后端点发生变化')
            self.identity.requested=True
        if proof:
            restart.check_child()
            require(restart.birth==lp.born(restart.child.pid),'重启读取后进程出生时钟变化')
            confirmed=sample['confirmed']={}
            confirmed.update(inspect(confirmed,'raw'))
        self.stage='双路复核'
        verify_sample(restart.sent,restart.offline,restart.spawned,sample,t,proof,state=self.review)
        self.last=sample
        self.attempt=None
        self.stage='等待下一步'
        return proof,sample

    def close(self):
        if self.executor is not None:
            self.executor.shutdown()
            self.executor = None
        if self.node is not None:
            self.node.destroy_node()
            self.node = None
        if self.ctx.ok():
            self.ctx.shutdown()
