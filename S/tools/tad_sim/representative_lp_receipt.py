"""Q27.6 实录重算。分开记录异常输入、进程和通信重建、轨迹恢复及车体是否自行再起步。"""
from formal import digest,require
from representative_lp_restart import (CID,DELAY,LINE,LP,OUTPUT,generation,invocation,
                                      lp_parameters,original,read)
from representative_permit_proof import take


class Audit:
    def __init__(self,run):
        self.proc=original(run.path)
        self.work=run.path.parents[3]
        self.token=run.run_id
        self.slot=run.manifest['campaign'].get('slot')
        require(run.manifest.get('mode')!='formal' or type(self.slot) is int,'缺少 LP 正式位置')
        self.command=digest(invocation(self.work,self.proc))
        self.parent=read(run.path/'planning-registration.json')['pid']
        self.params=lp_parameters(run.path)
        require(run.manifest['campaign']['cid']==CID and run.manifest['formal']['condition_sha256']==CID,
                'LP 退出注入的条件错配')
        self.reports={}
        self.phase='armed'
        self.last=-50
        self.prev_ns=-1
        self.marks={}
        self.examples={}
        self.trajectory={}
        self.task=self.token+'/1'
        self.observations=[]
        self.stop=None
        self.slow=None
        self.previous=None

    def move(self,t,phase,v):
        require(v and v['phase']==phase and v['ms']==t and v['wall_ns']>self.prev_ns,'LP 事件时钟不符')
        prior=self.reports
        if self.phase=='armed':
            require(phase=='sent' and v['old_pid']==self.proc['pid'] and v['old_start']>0 and
                    v['parent']==self.parent and self.parent!=v['old_pid'] and v['scope']==self.token
                    and v['signal']=='SIGTERM' and v['command']==self.command and v['binary']
                    and v['parameters']==digest(self.params) and generation(v['before']),
                    'LP 首次终止身份或命令不符')
        elif self.phase=='sent':
            require(phase=='offline' and v['pidfd_exit'] is True and t-prior['sent']['ms']<=5000 and
                    all(v[k]==prior['sent'][k] for k in ('old_start','old_pid')),'未证实原 LP 退出')
        elif self.phase=='offline':
            require(phase=='starting' and t==prior['offline']['ms']+DELAY
                    and v['new_start']>prior['sent']['old_start'] and v['new_pid']>1
                    and v['new_pid'] not in (self.parent,self.proc['pid']) and
                    all(v[k]==prior['sent'][k] for k in ('command','binary','domain')),'LP 重启代次或间隔不符')
        else:
            require(self.phase=='starting' and phase=='online' and t-prior['starting']['ms']<=15000
                    and v['readback'] is True and digest(v['parameters'])==digest(self.params)
                    and all(v[k]==prior['starting'][k] for k in ('command','binary','new_pid'))
                    and generation(v['after'],prior['sent']['before']),'LP 节点、参数、进程或端点未重建')
        self.reports[phase]=v
        self.marks['lp.'+phase]=t
        self.prev_ns=v['wall_ns']
        self.phase=phase

    def step(self,f,view,lease):
        t=f['sim_ms']
        item=f['lp_restart']
        require(t==self.last+50 and 'receipt' in item,'LP 实录时间或字段不连续')
        self.last=t
        if self.phase=='starting':
            graph=item.get('graph')
            if graph:
                for topic in OUTPUT:
                    if graph.get('pending') or topic in graph.get('unconfirmed_outputs',()):
                        require(not f.get('wire',{}).get(topic),'待核实身份出现未验证规划输出')
            self.observations.append((t,graph))
        else:
            require('graph' not in item,'不在重启观察窗内的端点证据')
        if self.phase=='armed':
            require((f['x']>=LINE)==(item['phase']=='sent'),'LP 故障与后轴首次越线不符')
        if item['phase']!=self.phase:
            self.move(t,item['phase'],item['receipt'])
            self.examples[self.phase]=dict(view,lease=lease)
        else:
            require(item['receipt'] is None,'LP 同一代次重复登记')
        if self.phase=='offline':
            require(t<self.reports['offline']['ms']+DELAY,'LP 超过同参重启时刻')
        for rec,msg in take(f,OUTPUT[0],'S.rx'):
            stamp=msg.header.stamp
            raw=stamp.sec*10**9+stamp.nanosec
            require(raw==rec['ros_ns'] and raw/10**6-rec['clock_origin_ms']==rec['sdk_ms'],
                    'LP 轨迹来源或消息时钟不一致')
            value=dict(sequence=rec['sequence'],ms=t,issued=rec['sdk_ms'],observed=rec['observed_sdk_ms'],
                       estop=msg.estop_command.command,publishers=rec.get('publishers_at_callback',[]))
            if self.phase=='armed':
                self.trajectory['last_before']=value
                self.marks['lp.trajectory_before']=t
            elif 'starting' in self.reports and rec['sdk_ms']>=self.reports['starting']['ms']:
                self.trajectory.setdefault('observed_after_spawn',value)
                if self.phase=='online' and value['observed']>=self.reports['online']['ms']:
                    target=self.reports['online']['after'][OUTPUT[0]][0]
                    if value['publishers']==[['/',LP,target]]:
                        self.trajectory.setdefault('unique_publisher_after',value)
                        self.marks.setdefault('lp.trajectory_after',t)
                    else:
                        self.trajectory.setdefault('unverified_source',value)
            elif self.phase!='sent' and rec['sdk_ms']>self.reports['offline']['ms']:
                raise ValueError('原 LP 退出后到新进程启动前出现更新的轨迹')
        if self.phase=='armed':
            self.previous=view
            return
        require(view['task']==self.task,'LP 重启测试中任务身份变化')
        if self.previous is not None:
            self.examples.setdefault('before',self.previous)
        def mark(key):
            self.marks.setdefault('lp.'+key,t)
            self.examples.setdefault(key,dict(view,lease=lease))
        if not view['plan_valid']:
            mark('no_plan')
        if view['brake']>0 and view['accepted']:
            mark('brake')
        if 'starting' in self.reports and view['plan_valid'] and view['plan_ms'] is not None and (
                view['plan_ms']>=self.reports['starting']['ms']):
            mark('new_plan')
        if abs(view['speed'])<=.05:
            if self.slow is None:
                self.slow=t
            if t-self.slow>=1000 and self.stop is None:
                self.stop=t
                mark('stopped')
        else:
            self.slow=None
            if self.stop is not None:
                mark('motion_without_confirmation')

    def finish(self):
        require(self.phase in ('armed','online'),'LP 故障注入已开始但未完整重启并读回')
        issues=[]
        if self.phase=='online':
            from representative_lp_dual import verify_sample
            sent,offline,spawn,live=(self.reports[k] for k in ('sent','offline','starting','online'))
            require(offline.get('observer_domain')==sent['domain'] and offline.get('observer_init_ns',0)>0
                    and [t for t,g in self.observations]==list(range(spawn['ms']+50,live['ms']+1,50))
                    and self.observations,'LP 双观察时序缺失')
            from representative_lp_identity import HISTORY,Identity
            versioned=self.slot is not None and HISTORY.get(self.slot)!=self.token
            if versioned:
                require(isinstance(sent.get('baseline'),dict),'LP 新版实录缺少重启前共享输入基准')
            state=Identity(sent['before'],sent['baseline']) if versioned else None
            requested=None
            for t,g in self.observations:
                verify_sample(sent,offline,spawn,g,t,live if t==live['ms'] else None,state=state)
                if requested is not None:
                    require(g['requested'] and g['fresh']==requested,'LP 请求后观察中断或端点变化')
                elif g['requested']:
                    require(t<live['ms'],'LP 参数请求与响应无独立记录')
                    requested=g['fresh']
            require(requested==live['after'],'LP 端点与在线凭证不一致')
            before=self.reports['sent']['before'][OUTPUT[0]][0]
            if self.trajectory.get('last_before',{}).get('publishers')!=[['/',LP,before]]:
                issues.append('未核实退出前轨迹回调时的唯一 LP 发布者')
            if self.stop is None:
                issues.append('LP 异常后未证实连续停稳 1 秒')
            if 'lp.motion_without_confirmation' in self.marks:
                issues.append('LP 异常停稳后未经本次确认再次运动')
            if 'unique_publisher_after' not in self.trajectory or 'unverified_source' in self.trajectory:
                issues.append('重启后轨迹回调时缺新代次唯一发布端证据')
            issues.append('轨迹记录为 S 侧实收及回调时的 ROS 发布端列表，未取得逐消息的发送端标识')
            issues.append('LP 进程及参数恢复有记录，未取得三级处置、上下文重建和本次人工确认')
        receipt=dict(events=self.reports,trajectory=self.trajectory,examples=self.examples,
                     trigger_m=LINE,offline_ms=DELAY,confirmation=False)
        if self.observations:
            receipt['observer']=dict(count=len(self.observations),digest=digest(self.observations))
        return self.phase=='online',receipt,self.marks,issues
