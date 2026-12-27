"""Q27.10 起步时 C1 到执行端的通信中断。保留原命令、完整控制保护与独立急停。"""
from formal import require

CID='b8407d5e4a35ceb3d42350001cd6dd5257828a50038af52ec91acb18dfac3a00'


class Link:
    """只切断本场景同一执行任务的接收通道，不修改已接收命令、任务、租约或超时。"""
    def __init__(self,cid,timeout):
        require(cid==CID and timeout==.5,'控制失联条件或执行器时限不符')
        self.last=None
        self.count=0
        self.active=False
        self.timeout=None
        self.current=[]
        self.lost=0
        self.task=None
        self.drive=False

    def withhold(self,msg,runtime):
        same=msg.task_id==runtime.task and msg.scene_epoch==runtime.epoch
        if self.active:
            require(same and (runtime.task,runtime.epoch)==self.task,'失联期间控制命令跨任务')
            self.current.append([msg.sequence,None])
            self.lost+=1
            return True
        return False

    def received(self,msg,runtime,stamp,accepted):
        self.current.append([msg.sequence,bool(accepted)])
        if not accepted:
            self.count=0
            return
        self.drive |= (abs(runtime.state.speed)>.05 or msg.throttle>0 or runtime.moved)
        if self.drive or msg.brake!=1. or runtime.task!=runtime.run_dir.name+'/1':
            self.count=0
            return
        identity=(runtime.task,runtime.epoch)
        if self.task!=identity:
            self.count=0
        self.task=identity
        self.count+=1
        if self.count==5:
            self.active=True
            self.last=stamp

    def button(self,t,cmd):
        if (self.lost and self.timeout is None and cmd.reason=='timeout'
                and t-50-self.last>500):
            self.timeout=t
        return int(self.timeout is not None and t>self.timeout)

    def drain(self):
        records=self.current
        self.current=[]
        return dict(callbacks=records,gate_timeout_ms=self.timeout)


class Audit:
    """重放命令序列，审计接收断点、实际拒控、保护制动、按键和真实运动。"""
    def __init__(self):
        self.anchor=None
        self.drive=False
        self.serial={}
        self.before=0
        self.delivered=None
        self.dropped=set()
        self.marks={}
        self.data=dict(channel='/sim/control_cmd',window='起步前同任务连续五次全制动请求入闸后',
                       loss='仅切断 C1 到 S 执行端的请求，保留原始订阅、执行回执、定位与租约',
                       gate_ms=500,cut_samples=0,timeout_samples=0)

    def commands(self,f):
        from representative_permit_proof import take
        t=f['sim_ms']
        rows=list(take(f,'/sim/control_cmd','S.rx'))
        checks=f['control_link']['callbacks']
        require(len(rows)==len(checks),'控制回调记录不全')
        # 帧首的回调仍标前一 SDK 时刻，帧尾已经算完此次执行控制。
        applied=self.delivered
        late=False
        for (rec,msg),(sequence,used) in zip(rows,checks):
            at=rec['observed_sdk_ms']
            require(at in (t-50,t) and (not late or at==t),'控制回调时间或执行相位倒退')
            late=at==t
            # C1 以运行号启动，首次接收正式任务上下文时重置序号。启动期被拒的命令不参与入闸。
            identity=(msg.scene_epoch,msg.task_id)
            require(msg.sequence==sequence and sequence>self.serial.get(identity,-1),
                    '控制命令序号或回调顺序不符')
            self.serial[identity]=sequence
            if used is False and self.anchor is None:
                self.before=0
                continue
            require(msg.task_id==f['world']['token']+'/1' and msg.scene_epoch==f['world']['epoch'],
                    '失联条件的执行身份不符')
            if self.anchor is None:
                require(used is True,'起步前无依据切断控制')
                self.delivered=sequence
                if not late:
                    applied=sequence
                self.drive |= msg.throttle>0 or abs(f['speed'])>.05
                self.before=self.before+1 if msg.brake==1. and not self.drive else 0
                if self.before==5:
                    self.anchor=dict(sequence=sequence,stamp=rec['sdk_ms'],seen=t)
                    self.marks['link.anchor']=t
                    self.data['last_delivered']=self.anchor
                continue
            require(used is None,'失联期间有命令送到执行端')
            if not self.dropped:
                self.marks['link.cut']=t
                self.data['first_dropped']=dict(sequence=sequence,stamp=rec['sdk_ms'],seen=t)
            if msg.throttle>0 and 'link.propulsion_request' not in self.marks:
                self.marks['link.propulsion_request']=t
                self.data['propulsion']=dict(sequence=sequence,throttle=msg.throttle,stamp=rec['sdk_ms'])
            self.dropped.add(sequence)
        self.data['cut_samples']=len(self.dropped)
        return applied

    def step(self,f,view):
        from representative_permit_proof import take
        from representative_emergency import TOPIC
        t=f['sim_ms']
        effective=self.commands(f)
        ctrl=f['control']
        if self.dropped:
            require(ctrl['sequence'] not in self.dropped and ctrl['brake']==1. and ctrl['throttle']==0.
                    and (not ctrl['accepted'] or ctrl['sequence']==effective),
                    '控制失联后采用了截断的指令或未保持保护制动')
            if abs(f['speed'])>.05:
                self.marks.setdefault('link.moved',t)
            if ctrl['reason']=='timeout' and t-50-self.anchor['stamp']>500:
                require(not ctrl['accepted'] and f['outputs']['applied_task']==f['world']['token']+'/1',
                        '控制超时标志与执行不符')
                if 'link.timeout' not in self.marks:
                    self.marks['link.timeout']=t
                    self.data['timeout']=view
                self.data['timeout_samples']+=1
        when=self.marks.get('link.timeout')
        button=int(when is not None and t>when)
        signal=list(take(f,TOPIC))
        require(len(signal)==1 and signal[0][1].data==button and when==f['control_link']['gate_timeout_ms']
                and f['navigation']['requested'] is None and not f['wire'].get('/ui/continue')
                and not f['wire'].get('/ui/pause'),'急停与控制断流次序、操作或时限错误')
        if button:
            if 'link.emergency' not in self.marks:
                self.marks['link.emergency']=t
                self.data['emergency']=view
            if t-self.marks['link.emergency']>=1000 and 'link.moved' not in self.marks:
                self.marks.setdefault('link.still',t)
            for rec,msg in take(f,'/trajectory_infos','S.rx'):
                if (rec.get('sdk_ms') is not None and rec['sdk_ms']>=self.marks['link.emergency']
                        and msg.estop_command.command==1):
                    self.marks.setdefault('link.emergency_request',t)

    def finish(self,path):
        from representative_emergency import receipt
        self.data['lp']=receipt(path)
        ordered=('link.cut','link.timeout','link.emergency')
        ready=all(k in self.marks for k in ordered)
        if ready:
            require(self.marks[ordered[0]]<self.marks[ordered[1]]==self.marks[ordered[2]]-50,
                    '缺少真实失联窗口或急停帧错位')
        issues=['起步阶段的请求失联与急停叠加，未验证行驶中停车、独立任务队列锁定或人工复位']
        if not ready:
            issues.append('未形成同任务五次全制动、实际丢弃、超时和独立急停的完整次序')
        if 'callback' not in self.data['lp']:
            issues.append('缺少 LP 急停位有效回调')
        if 'release' in self.data['lp']:
            issues.append('急停持续按下期间出现释放回执')
        return ready,self.data,self.marks,issues
