"""Q27.8 模拟实体急停。持续按下，不做人工复位，实测停稳后只尝试一次普通继续。"""
from formal import require

CID='edf77787dec323ff324070d71b1b49d31c04ff7b38fae58ea161fea22c1f65c9'
TOPIC='/trouble/diagnose'
LINE=190.


class Button:
    def __init__(self):
        self.on=self.slow=self.confirmed=None
        self.last=-50

    def step(self,t,pose):
        require(t==self.last+50,'急停输入采样时序')
        self.last=t
        if self.on is None and pose.x>=LINE:
            self.on=t
        if self.on is not None and self.confirmed is None:
            if abs(pose.speed)>.05:
                self.slow=None
            elif self.slow is None:
                self.slow=t
            elif t-self.slow==1000:
                self.confirmed=t
        return dict(diagnose=int(self.on is not None),pressed_ms=self.on,low_ms=self.slow,
                    confirmed_ms=self.confirmed,attempt=self.confirmed==t)


def request(runtime,active):
    """复用同任务普通继续入口。未曾发出导航暂停时，保留入口拒绝，不直接发 ROS 指令。"""
    require(runtime.nav_request is None and runtime.task==runtime.run_dir.name+'/1'
            and runtime.representative.cid==CID,'急停场景中有额外导航请求或任务变化')
    req=dict(navigation='continue',scene_epoch=runtime.epoch,task=runtime.task)
    reply,=runtime._navigation([req],active)
    require(reply['request']==req and reply['sent_ms'] is None and reply['error'] in
            ('本任务没有可解除的导航暂停请求','导航请求目标已失效'),'未暂停时继续操作不应发给规划')
    return reply


def receipt(path):
    """从独立日志定位 LP 输入和保护分支，保留源文件和行号供复核。"""
    from recording_storage import logs,open_log
    found={}
    for file in logs(path,'glog/*/local_path_planner/local_path_planner_2*'):
        with open_log(path,file) as stream:
            for i,line in enumerate(stream,1):
                key=None
                if 'ERRORCODE001 [AEB]' in line and 'e_stop=true, raw_data=0x1' in line:
                    key='callback'
                elif 'ERRORCODE003 [AEB]' in line and 'e_stop=1' in line:
                    key='protection'
                elif '[AEB] 急停按钮已释放' in line:
                    key='release'
                if key:
                    found.setdefault(key,dict(file=str(file.relative_to(path)),line=i,text=line.strip()))
    return found


class Audit:
    def __init__(self):
        self.marks={}
        self.data=dict(samples=0)
        self.previous=-50
        self.low=None
        self.pressed=None
        self.confirmed=None

    def step(self,f,program,view):
        from representative_permit_proof import take
        t=f['sim_ms']
        require(t==self.previous+50 and not f['wire'].get('/ui/continue') and not f['wire'].get('/ui/pause')
                and not f['navigation']['commands'] and f['navigation']['requested'] is None,
                '急停期间被额外导航命令干预')
        self.previous=t
        if self.pressed is None and f['x']>=LINE:
            self.marks['emergency_pressed']=self.pressed=t
            self.data['press']=view
        rows=list(take(f,TOPIC))
        require(len(rows)==1 and rows[0][1].data==program['diagnose']==int(self.pressed is not None)
                and self.pressed==program['pressed_ms'],'急停 bit0 与车体过线时刻或持续状态不一致')
        reply=f.get('ordinary_continue')
        if self.pressed is not None:
            self.data['samples']+=1
            for rec,msg in take(f,'/trajectory_infos','S.rx'):
                if rec.get('sdk_ms') is None or rec['sdk_ms']<self.pressed:
                    continue
                if msg.estop_command.command==1 and 'emergency_command' not in self.marks:
                    self.marks['emergency_command']=t
                    self.data['command']=dict(sequence=rec['sequence'],issued=rec['sdk_ms'],seen=t)
            if view['accepted'] and view['brake']>0:
                self.marks.setdefault('emergency_braking',t)
            if abs(f['speed'])>.05:
                if self.confirmed is not None:
                    self.marks.setdefault('emergency_wrong_restart',t)
                self.low=None
            elif self.low is None:
                self.low=t
            elif t-self.low>=1000 and self.confirmed is None:
                self.marks['emergency_stopped']=self.confirmed=t
        require(program['confirmed_ms']==self.confirmed and
                program['attempt']==(self.confirmed==t)==(reply is not None),'急停停稳和尝试时刻不一致')
        if reply is not None:
            req=dict(navigation='continue',scene_epoch=f['world']['epoch'],task=f['navigation']['task'])
            require(reply==dict(request=req,sent_ms=None,error='本任务没有可解除的导航暂停请求') or
                    reply==dict(request=req,sent_ms=None,error='导航请求目标已失效'),'普通继续来源或结果不符')
            self.marks['ordinary_continue']=t
            self.data.update(attempt=reply,stopped=view,forwarded=False)

    def finish(self,path):
        lp=self.data['lp']=receipt(path)
        issues=['普通继续的入口回执和 P1 的急停响应分列，未见独立四级任务及队列锁定证据']
        if 'callback' not in lp:
            issues.append('未取得 LP 急停位切换回调')
        if 'release' in lp:
            issues.append('持续按下期间 LP 出现释放日志')
        if self.confirmed is None:
            issues.append('未取得故障后停稳确认，未尝试普通继续')
        if 'emergency_command' not in self.marks:
            issues.append('无本次急停轨迹命令回读')
        if 'emergency_wrong_restart' in self.marks:
            issues.append('模拟急停仍按下时再次运动')
        triggered=(self.pressed is not None and 'callback' in lp and 'attempt' in self.data and
                   self.data['attempt']['error']=='本任务没有可解除的导航暂停请求')
        return triggered,self.data,self.marks,issues
