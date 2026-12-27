"""仅对冻结 Q27.6 的私有 P1 实例实施一次 LP 异常退出及同参数重启。"""
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import time

from formal import digest,require
from release_store import digest_file

CID='919b62807d20ac6ef57ed254bd1a6087b61d41392b199a2e5577973aac8665f2'
LP='local_path_planner'
INPUT='/local_planner/planning_input'
OUTPUT=('/trajectory_infos','/local_planner/planning_result')
# 场景规定退出、重启，未指定间隔。以 SDK 时钟留出 1 秒离线观察窗，控制保护照常运行。
DELAY=1000
LINE=190.
ARGS=['--ros-args','-r','__node:=local_path_planner']
REMAP=['-r','/diagnostics/module_health:=/sim/module_health']


def read(path):
    return json.loads(path.read_bytes())


def invocation(work,proc):
    """只执行本副本内已回读的二进制与固定六份参数。拒绝额外命令和重映射。"""
    prefix=work/'runs/tad-sim/modules/P1_Planning/install'
    lp=prefix/'lib'/LP/LP
    config=prefix/'share'/LP/'config'
    expected=[config/(n+'.yaml') for n in ('vehicle','gridmap_generator','lidar','control')]
    expected.append(prefix/'share/p1_planning/config/planning.yaml')
    files=proc['parameters']
    require(len(files)==6 and proc['entry']==proc['executable']==str(lp)
            and type(proc['pid']) is int and proc['pid']>1,'LP 数量、路径或进程身份')
    temp=Path(files[-1]['path'])
    require(temp.parent==work.parent/'tmp' and re.fullmatch('launch_params_[a-zA-Z0-9_]+',temp.name),
            'LP 临时几何参数来源')
    argv=[str(lp),*ARGS]
    for path,f in zip([*expected,temp],files):
        require(f['path']==str(path) and hashlib.sha256(f['contents'].encode()).hexdigest()==f['sha256'],
                'LP 参数位置或摘要错误')
        argv.extend(['--params-file',str(path)])
    argv.extend(REMAP)
    require(argv==proc['argv'],'LP 实际命令变化')
    return argv


def original(run):
    members=read(run/'planning-processes.json')
    matches=[p for p in members if Path(p['entry']).name==LP]
    require(len(members)==5 and len(matches)==1 and len({p['pid'] for p in members})==5,
            '原 P1 成员或 LP 不唯一')
    return matches[0]


def selection(runtime):
    run=runtime.run_dir
    work=runtime.root
    out=work.parent
    require(re.fullmatch(r's-q11-[a-z0-9_]{8}',out.name) and work==out/'S'
            and run.parent==work/'runs/tad-sim/runs' and re.fullmatch('[0-9a-f]{32}',run.name)
            and run.resolve(strict=True)==run and runtime.processes_verified and runtime.formal_logs
            and runtime.task==run.name+'/1' and runtime.task_start_ms is not None
            and runtime.binding['planning']['identity']['registration']=='P1_Planning',
            '仅允许已核验的本次独立正式仿真')
    ticket=read(out/'dispatch')
    manifest=read(run/'manifest.json')
    require(ticket==read(out/'prepare')==read(out/'deployment.json')['ticket'] and
            ticket['preview_only'] is False and ticket['stage_index']==2 and ticket['out']==out.name and
            CID in ticket['scope'] and manifest['run_id']==manifest['request_id']==run.name
            and manifest['formal']['condition_sha256']==manifest['campaign']['cid']==CID and
            manifest['mode']=='formal' and manifest['recording']=='locked'
            and manifest['status']=='recording' and manifest['step_ms']==50,'LP 专项派车凭证或运行状态不符')
    parent=runtime.children[0]
    launch=read(run/'planning-registration.json')
    require(parent.pid==launch['pid'] and parent.poll() is None and len(runtime.children)==1
            and launch['registration']=='P1_Planning' and parent.args==launch['command']
            and os.getsid(parent.pid)==parent.pid,'隔离规划启动器身份不匹配')
    return parent.pid,original(run)


def assert_inputs(work,proc):
    argv=invocation(work,proc)
    for p in proc['parameters']:
        path=Path(p['path'])
        require(path.resolve(strict=True)==path and digest_file(path)==p['sha256'],'LP 参数文件漂移')
    binary=Path(argv[0])
    require(binary.resolve(strict=True)==binary,'LP 执行路径不唯一')
    return digest_file(binary)


def born(pid):
    # stat 的 comm 可含括号与空格，右括号后的第 20 个字段为启动时钟。
    return int(Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[19])


def publishers(node):
    return sorted([[p.node_namespace,p.node_name,bytes(p.endpoint_gid).hex()]
                   for p in node.get_publishers_info_by_topic(OUTPUT[0])])


def endpoints(node):
    result={}
    for topic in (INPUT,*OUTPUT):
        get=node.get_subscriptions_info_by_topic if topic==INPUT else node.get_publishers_info_by_topic
        entries=get(topic)
        require(all(e.node_namespace=='/' for e in entries if e.node_name==LP),'LP 端点命名空间不符')
        if topic in OUTPUT:
            require(all(e.node_name==LP and e.node_namespace=='/' for e in entries),
                    '规划输出出现其他发布者')
        result[topic]=sorted(bytes(e.endpoint_gid).hex() for e in entries if e.node_name==LP)
    return result


def generation(ids,prior=None):
    return (set(ids)=={INPUT,*OUTPUT} and all(len(v)==1 and len(v[0])>=32 and int(v[0],16)
            for v in ids.values()) and len({v[0] for v in ids.values()})==3
            and (prior is None or generation(prior) and
                 {v[0] for v in ids.values()}.isdisjoint(v[0] for v in prior.values())))


def lp_parameters(run):
    setup=read(run/'module-readback.json')
    require(not setup['differences'] and setup['token']==run.name,'初始参数未核验')
    params={k.split('/',1)[1]:v for k,v in setup['parameters'].items() if k.startswith(LP+'/')}
    require(len(params)==137,'LP 初始参数集合变化')
    return params


class Restart:
    """无特权操作，pidfd 只指向本次已验证的启动器子进程。无按名称发信号的后备路径。"""
    def __init__(self):
        self.fd=None
        self.phase='armed'
        self.stamps={}
        self.last=-50
        self.child=None
        self.child_fd=None
        self.future=None
        self.client=None
        self.observer=None
        self.refused=False
        self.observing=None
        self.held=None
        self.preceding=None
        self.waiting_topics=()

    def close(self):
        self.observing=None
        if self.fd is not None:
            os.close(self.fd)
            self.fd=None
        # 新 LP 是单独的直接子进程，只通过出生时取得的句柄收尾。
        if self.child_fd is not None:
            for sig,timeout in ((signal.SIGINT,6.),(signal.SIGTERM,2.),(signal.SIGKILL,1.)):
                if self.child.poll() is not None:
                    break
                try:
                    signal.pidfd_send_signal(self.child_fd,sig)
                except ProcessLookupError:
                    pass
                try:
                    self.child.wait(timeout=timeout)
                    break
                except subprocess.TimeoutExpired:
                    continue
            require(self.child.poll() is not None,'新 LP 未退出，保留进程句柄并停派')
            os.close(self.child_fd)
            self.child_fd=None
        if self.observer is not None:
            self.observer.close()
            self.observer=None

    def check_child(self):
        if self.child is not None:
            if self.child_fd is None or self.child.poll() is not None:
                error=ValueError('正式采集核验失败 · 重启后的 LP 意外退出')
                if self.observing is not None:
                    # 运行时在新一步的 SDK 时刻赋值之前也检查子进程，不能猜测缺失帧时刻。
                    from representative_lp_identity import reject
                    reject(self.observing,self,error,None)
                raise error

    def interrupt(self,runtime):
        from adapter.process_evidence import evidence
        owner,proc=selection(runtime)
        pid=proc['pid']
        self.fd=os.pidfd_open(pid)
        try:
            work=runtime.root
            actual=evidence(owner,work/'runs/tad-sim/modules/P1_Planning/install')
            current=[p for p in actual if p['pid']==pid]
            require(len(current)==1 and all(current[0][k]==proc[k] for k in
                    ('pid','argv','entry','executable','parameters')) and os.getsid(pid)==owner
                    and os.getpgid(pid)==owner and os.getuid()==Path('/proc',str(pid)).stat().st_uid,
                    '目标不属于本次已回读规划进程组')
            self.binary=assert_inputs(work,proc)
            from representative_lp_identity import baseline,capture
            self.before=endpoints(runtime.node)
            raw={}
            capture(runtime.node,raw)
            baseline(self.before,raw)
            self.params=lp_parameters(runtime.run_dir)
            require(generation(self.before),'LP 异常前收发端不唯一')
            self.proc=proc
            self.launcher=owner
            self.started=born(pid)
            self.exit_poll=select.poll()
            self.exit_poll.register(self.fd,select.POLLIN)
            require(not self.exit_poll.poll(0),'LP 在注入前已经退出')
            # 仅向本车受管 LP 发出外部终止信号，不向启动器、同组其他成员或系统进程发送。
            signal.pidfd_send_signal(self.fd,signal.SIGTERM)
        except BaseException:
            self.close()
            raise
        return dict(old_pid=pid,old_start=self.started,parent=owner,scope=runtime.run_dir.name,
                    command=digest(proc['argv']),binary=self.binary,parameters=digest(self.params),
                    before=self.before,baseline=raw,signal='SIGTERM',domain=runtime.domain)

    def spawn(self,runtime):
        require(self.fd is None and self.child is None and
                runtime.children[0].pid==self.launcher and runtime.children[0].poll() is None
                and assert_inputs(runtime.root,self.proc)==self.binary,'重启前版本漂移或重复重启')
        env=dict(os.environ,PLANNING_SIM_ROOT=str(runtime.root),PLANNING_SIM_VEHICLE='t100',
                 ROS_DOMAIN_ID=str(runtime.domain),ROS_LOG_DIR=str(runtime.run_dir/'glog'))
        self.child=subprocess.Popen(self.proc['argv'],env=env,stdin=subprocess.DEVNULL,
                                    stdout=runtime.log,stderr=subprocess.STDOUT,start_new_session=True)
        pid=self.child.pid
        try:
            self.child_fd=os.pidfd_open(pid)
        except BaseException:
            # Popen 仍持有未回收的直接子进程。拒绝改用进程组或按名称查找。
            self.child.kill()
            self.child.wait(timeout=2)
            raise
        self.check_child()
        require(pid!=self.proc['pid'] and os.getsid(pid)==pid,'重启 LP 的私有会话异常')
        return dict(new_pid=pid,new_start=born(pid),binary=self.binary,command=digest(self.proc['argv']),
                    domain=runtime.domain)

    def readback(self,runtime):
        from adapter.process_evidence import evidence
        from rcl_interfaces.srv import GetParameters
        from rclpy.parameter import parameter_value_to_python
        def current():
            return runtime.check_endpoints() if hasattr(runtime,'check_endpoints') else endpoints(runtime.node)
        if self.future is None:
            ids=current()
            if not generation(ids,self.before):
                return
            if self.client is None:
                self.client=runtime.node.create_client(GetParameters,'/'+LP+'/get_parameters')
            if not self.client.service_is_ready():
                return
            self.ids=ids
            self.future=self.client.call_async(GetParameters.Request(names=sorted(self.params)))
            return
        if not self.future.done():
            return
        values=[parameter_value_to_python(v) for v in self.future.result().values]
        actual=dict(zip(sorted(self.params),values))
        prefix=runtime.root/'runs/tad-sim/modules/P1_Planning/install'
        seen=evidence(self.child.pid,prefix)
        require(len(values)==len(self.params) and digest(actual)==digest(self.params)
                and current()==self.ids and len(seen)==1 and seen[0]['pid']==self.child.pid
                and all(seen[0][k]==self.proc[k] for k in ('argv','parameters','entry','executable'))
                and assert_inputs(runtime.root,seen[0])==self.binary,'LP 重启后的参数、节点或成员不一致')
        runtime.node.destroy_client(self.client)
        self.client=None
        return dict(after=self.ids,new_pid=self.child.pid,parameters=actual,command=digest(seen[0]['argv']),
                    binary=self.binary,readback=True)

    def begin_frame(self):
        """只隔离重启观察窗在本步核验前收到的两种输出，原始消息已由 Wire 保留。"""
        require(not self.refused and self.held is None,'LP 上步未完成或已拒绝')
        if self.phase=='starting':
            self.held=[]
            self.waiting_topics=OUTPUT
            self.preceding=self.observer.last

    def defer_output(self,topic,callback,value):
        if self.held is None or topic not in self.waiting_topics:
            return False
        self.held.append((callback,value))
        return True

    def end_frame(self,runtime,item,rows,*,final=True):
        """与独立审计相同，在实际交出的整帧上判定，包括第二轮 spin 和 drain。"""
        graph=item.get('graph')
        if graph and (graph.get('pending') or graph.get('unconfirmed_outputs')):
            from representative_lp_identity import blocked,reject
            if blocked(graph,rows) or (self.held and not any(rows.get(k) for k in OUTPUT)):
                error=ValueError('正式采集核验失败 · LP 身份未核实期间收到规划输出')
                reject(runtime,self,error,int(runtime.sim_ms),frame=(graph,rows,self.preceding,final))
                raise error
            if not final:
                return
            self.flush_outputs()
        require(self.held is None,'LP 输出观察未完成')

    def flush_outputs(self):
        held,self.held=self.held,None
        for callback,value in held or ():
            callback(value)

    def step(self,runtime):
        require(not self.refused,'LP 已拒绝，禁止再次执行')
        self.observing=None
        try:
            result=self._step(runtime)
            graph=result.get('graph',{})
            if self.held is not None and not graph.get('pending'):
                # 已在本步原始观察处拦截未核验消息。仅延后仍未确认的输出话题。
                self.flush_outputs()
                self.waiting_topics=tuple(graph.get('unconfirmed_outputs',()))
                if self.waiting_topics:
                    self.held=[]
            if self.phase in ('starting','online'):
                self.observing=runtime
            return result
        except Exception as exc:
            from representative_lp_identity import reject
            reject(runtime,self,exc,int(runtime.sim_ms))
            raise

    def _step(self,runtime):
        t=int(runtime.sim_ms)
        require(t==self.last+50,'LP 故障时钟倒退或缺失')
        self.last=t
        receipt=None
        graph=None
        if self.phase=='armed':
            if runtime.state.x>=LINE:
                self.sent=receipt=self.interrupt(runtime)
                self.phase='sent'
        elif self.phase=='sent':
            if self.exit_poll.poll(0):
                self.close()
                from representative_lp_dual import Observer
                self.offline=receipt=dict(old_pid=self.proc['pid'],old_start=self.started,pidfd_exit=True)
                self.observer=Observer(runtime.domain,receipt)
                receipt.update(observer_init_ns=self.observer.init_ns,observer_domain=runtime.domain)
                self.phase='offline'
            else:
                require(t-self.stamps['sent']<=5000,'LP 终止未得到退出证据')
        elif self.phase=='offline':
            if t-self.stamps['offline']==DELAY:
                self.spawned=receipt=self.spawn(runtime)
                self.birth=receipt['new_start']
                self.phase='starting'
        elif self.phase=='starting':
            require(t-self.stamps['starting']<=15000,'LP 重启参数或代次未证实')
            receipt,graph=self.observer.sample(runtime,self,t)
            if receipt:
                self.phase='online'
        if receipt:
            self.stamps[self.phase]=t
            receipt.update(ms=t,phase=self.phase,wall_ns=time.monotonic_ns())
        return dict(phase=self.phase,receipt=receipt,**({'graph':graph} if graph is not None else {}))
