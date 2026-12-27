"""Q26.8 在原生协调器暂停并恢复，同一锁定任务只允许一次。"""
import json
import time

from formal import require

CID='b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
HOLD_NS=2_000_000_000


class Stop:
    """只选实际运动后、A 路障之前的第一次持续停稳。独立阻塞原因由回读另核。"""
    def __init__(self):
        self.moved=False
        self.low=None
        self.due=None

    def step(self,ms,pose,world):
        from formal_blockage import WALL
        from adapter.editable_world import object_id
        require(world is not None and len(world['entities'])==1,'仿真暂停原始物体缺失')
        obj,=world['entities']
        require(obj['id']==object_id(WALL) and obj['kind']=='static' and obj['speed']==0 and
                all(obj[k]==WALL[k] for k in ('x','y','yaw','length','width','height')),'暂停前封路条件变化')
        if abs(pose.speed)>.05:
            self.moved=True
            self.low=None
        elif not self.moved or abs(pose.y-510.)>3 or not 150.<=pose.x<204.:
            self.low=None
        elif self.low is None:
            self.low=ms
        elif self.due is None and ms-self.low==1000:
            self.due=ms
        return self.due


def sample(service,session):
    current=service.latest(session)
    if not current.get('packet') or current['status']!='recording':
        return None
    f=current['packet']['frame']
    extra=f['representative_business']
    t=f['sdk_ms']
    require(extra['cid']==CID and f['world']['token']==session.token and t==extra['ms']==f['sim_ms']
            ==current['packet']['sample_ms']==50*(current['count']-1) and not current['interventions'],
            '暂停实况跨任务、人工干预或计数错位')
    return dict(ms=t,due=extra['freeze_due_ms'],stamp=f['monotonic_ns'],speed=f['speed'])


def watch(service,session):
    require(session.manifest['formal']['condition_sha256']==CID and
            session.manifest['campaign']['cid']==CID and session.manifest['recording']=='locked' and
            session.manifest['mode']=='formal' and not getattr(session,'formal_pause',None),
            '无效或重复的正式暂停')
    token=session.token
    claim=session.formal_pause=dict(token=token,cid=CID,status='unreached')
    while not session.completed.wait(.05):
        if session.phase!='running':
            continue
        s=sample(service,session)
        if not s or s['due'] is None:
            continue
        require(abs(s['speed'])<=.05 and s['due']<=s['ms'],'请求暂停前已恢复运动')
        claim.update(status='requested',request=s,request_ns=time.monotonic_ns())
        paused=service.pause(dict(token=token))
        try:
            require(paused==dict(phase='paused',token=token) and session.phase=='paused' and
                    session.resume_ended.is_set() and not session.completed.wait(.1),'未确认原生协调器暂停')
            frozen=sample(service,session)
            require(frozen and frozen['due']==s['due'] and abs(frozen['speed'])<=.05,'实况未在停稳段暂停')
            claim.update(status='paused',frozen=frozen,begin_ns=time.monotonic_ns())
            require(not session.completed.wait(HOLD_NS/1e9) and session.phase=='paused' and
                    sample(service,session)==frozen,'原生暂停时实况仍推进或任务被终止')
            claim['end_ns']=time.monotonic_ns()
        finally:
            if session.phase=='paused' and service.active_token==token:
                resumed=service.resume(dict(token=token))
                require(resumed==dict(token=token,phase='running'),'原任务未恢复')
                claim.update(status='resumed',resume=resumed)
        require(claim['status']=='resumed','恢复对象错配')
        break


def validate(claim,token):
    require(claim and claim['cid']==CID and claim['token']==token,'暂停凭证错代')
    if claim['status']=='unreached':
        require(set(claim)=={'status','token','cid'},'未触发但存在暂停凭证')
        return
    r,f=claim['request'],claim['frozen']
    require(claim['status']=='resumed' and claim['resume']==dict(token=token,phase='running')
            and 0<=r['due']==f['due']<=r['ms']<=f['ms'] and max(abs(r['speed']),abs(f['speed']))<=.05
            and 0<r['stamp']<=claim['request_ns']<=claim['begin_ns']<=claim['end_ns']-HOLD_NS
            and r['stamp']<=f['stamp']<=claim['begin_ns'],'原生暂停会话、时序或持续时间错误')


class Audit:
    def __init__(self,run):
        self.claim=json.loads((run.path/'formal-finished.json').read_bytes())['pause']
        validate(self.claim,run.run_id)
        self.freeze=self.claim.get('frozen')
        self.events={}
        self.controls=[]
        self.due=None
        self.previous=-1

    def step(self,f,extra):
        t=f['sim_ms']
        stamp=f['monotonic_ns']
        require(self.previous<stamp,'暂停回放单调时刻倒退')
        self.previous=stamp
        if extra['freeze_due_ms'] is not None:
            if self.due is None:
                self.due=t
            require(extra['freeze_due_ms']==self.due,'重复停车触发暂停')
        if not self.freeze:
            return
        before=self.freeze['ms']
        request=self.claim['request']
        for key,item in (('request',request),('frozen',self.freeze)):
            if t==item['ms']:
                require(t==f['sdk_ms'] and item['due']==self.due and stamp==item['stamp']
                        and item['speed']==f['speed'],'暂停实况与正式 SDK 逐帧档案不同')
                self.events[key]=t
        if request['ms']<=t<=before:
            require(abs(f['speed'])<=.05,'暂停生效前车辆重新运动')
        if t==before+50:
            require(stamp>=self.claim['end_ns'] and stamp-self.freeze['stamp']>=HOLD_NS,
                    'SDK 时钟在原生暂停窗口内推进')
            self.events['resumed']=t
        if before<=t<=before+1000:
            ctrl=f['control']
            self.controls.append(dict(ms=t,stamp=stamp,speed=f['speed'],accepted=ctrl['accepted'],
                age=ctrl['lease_age'],sequence=ctrl['sequence'],brake=ctrl['brake'],reason=ctrl['reason']))

    def finish(self,counts):
        if not self.freeze:
            require(self.due is None,'达到暂停条件但无协调器凭证')
            return dict(receipt=self.claim),{},False
        require(self.due is not None and self.events.keys()=={'request','frozen','resumed'},
                '暂停请求、冻结或第一帧恢复回读缺失')
        begin,end=self.claim['begin_ns'],self.claim['end_ns']
        # 同一仿真戳可有多个回调。单独记录墙钟窗口内到达的消息，不推断分支执行时刻。
        received=[v for v in counts if begin<=v['monotonic_ns']<end]
        at=self.events['frozen']
        prior=[v for v in counts if v['stamp_ms']<at]
        held=[v for v in counts if v['stamp_ms']==at]
        later=[v for v in counts if v['stamp_ms']>at]
        data=dict(receipt=self.claim,controls=self.controls,elapsed_ns=end-begin,
                  received_during_hold=received,before=prior[-1] if prior else None,at_hold=held,
                  after=later[0] if later else None,simulation_advance_ms=0)
        return data,dict(freeze_due=self.due,**{'freeze_'+k:v for k,v in self.events.items()}),True
