"""Q27.1/2 的停车定位切换。只应答当前方向的实收请求，禁止合成放行或定位成功回执。"""
import json
import math

from formal import require

TOPIC='/change_locate'
PERMIT='/locate_control'
CLAUSES={'Q27.1':'1a67bff1c132983015d7816c34e5b1b5392673b2050017b3a4ece5991f0565d3',
         'Q27.2':'0c7905111149bd5579b0b227a041e32b57c2765bdccaeae57ea62efd9abc33f5'}


class Input:
    def __init__(self,clause,cid):
        require(clause in CLAUSES and CLAUSES[clause]==cid,'停车定位切换条件错配')
        self.bad=clause=='Q27.2'
        self.last=-50
        self.pending=[]
        self.low=self.request=self.changed=None
        self.motion=False

    def receive(self,t,code):
        require(type(code) is str and t is not None and t>=0,'未记录定位请求时戳或方向')
        self.pending.append((int(t),code))

    def sample(self,t,pose):
        if t==self.last:
            return self.item
        require(t==self.last+50,'定位切换采样不连续')
        self.last=t
        inside=180.<=pose.x<210. and 367.<=pose.y<373.
        near=math.hypot(pose.x-180.,pose.y-370.)<1.
        self.motion |= abs(pose.speed)>.05
        if self.changed is None:
            if not near or abs(pose.speed)>.05 or not self.motion:
                self.low=None
            elif self.low is None:
                self.low=t
            if not near:
                self.request=None
            for seen,direction in self.pending:
                if direction=='g2l' and near and self.motion and t-50==seen:
                    self.request=seen
                elif direction!='g2l':
                    self.request=None
            if self.request is not None and self.low is not None and t-self.low>=1000:
                self.changed=t
        self.pending.clear()
        target=self.changed is not None
        self.item=dict(input=dict(source='S',simulated='非 GPS，室内候选' if target else '室外',
                            area='q27_west+q27_east',inside=inside,topic='/locate_type',code=0 if target else 2),
                       suppressed=[],start_ms=self.changed,request_ms=self.request,near=near,low_ms=self.low,
                       x_dev=2. if target and self.bad else 0.)
        return self.item


def observe(runtime):
    sub=runtime.node.get_publishers_info_by_topic(TOPIC)
    return sorted([[p.node_namespace,p.node_name,p.topic_type,bytes(p.endpoint_gid).hex()] for p in sub])


def verify_source(sources):
    require(len(sources)==1 and len(sources[0])==4 and
            sources[0][:3]==['/','move_base','std_msgs/msg/String'] and
            len(sources[0][-1])>=32 and int(sources[0][-1],16)>0,
            '未核实定位请求的唯一发布者')
    return sources[0][-1]


def readback(path):
    from recording_storage import logs,open_log
    mod=json.loads((path/'module-readback.json').read_bytes())['parameters']
    stop=mod['move_base/need_locate_stop']
    threshold=mod['move_base/point_check_dis']
    require(stop is False and threshold==1.,'冻结定位切换参数变化')
    item=dict(need_locate_stop=stop,point_check_dis=threshold)
    for file in logs(path,'glog/*/local_path_planner/local_path_planner_2*'):
        with open_log(path,file) as stream:
            for no,line in enumerate(stream,1):
                for label,key in [('mode','[INPUT /locate_type]'),('quality','ERRORCODE011 [定位异常]'),
                                  ('reaction','[定位异常] locate_state=')]:
                    if key in line:
                        marks=item.setdefault(label,[])
                        if len(marks)<4:
                            marks.append(dict(file=str(file.relative_to(path)),line=no,text=line.strip()))
    return item


class Audit:
    def __init__(self,bad):
        self.bad=bad
        self.data=dict(requests=0,channels={},zone_frames=0,quality_samples=0,
                       simulated='区外 GPS，两端地图区类型 11。停稳及入区请求后提供非 GPS 位姿候选')
        self.marks={}
        self.motion=False
        self.low=None
        self.request=None
        self.first=None

    def step(self,f,row,view):
        t=f['sim_ms']
        x,y=f['x'],f['y']
        zone=180<=x<210 and 367<=y<373
        near=(x-180)**2+(y-370)**2<1.
        require(row['near']==near and row['input']['inside']==zone and not row['suppressed']
                and not f['wire'].get(PERMIT),'停车切换区、断流或定位放行错配')
        if zone:
            self.data['zone_frames']+=1
            if 'locate.enter' not in self.marks:
                self.marks['locate.enter']=t
                self.data['entry']=view
        elif 'locate.enter' in self.marks and x>=210.:
            self.marks.setdefault('locate.exit',t)
        if f.get('locate_publishers') is not None:
            sources=f['locate_publishers']
            verify_source(sources)
            self.data['channels']['owner']=sources
            self.marks.setdefault('locate.owner',t)
        self.motion |= abs(f['speed'])>.05
        if self.first is None:
            if near and self.motion and abs(f['speed'])<=.05:
                if self.low is None:
                    self.low=t
            else:
                self.low=None
            if not near:
                self.request=None
        for rec,msg in self.signals:
            seen=rec['observed_sdk_ms']
            key=verify_source(rec.get('publishers_at_callback',[]))
            channels=self.data['channels']
            require(channels.setdefault('request_gid',key)==key and
                    ('owner' not in channels or verify_source(channels['owner'])==key),
                    '本次定位请求的发布端发生变化')
            self.data['requests']+=1
            self.marks.setdefault('locate.request_seen',t)
            self.data.setdefault('first_request',dict(source=rec['sequence'],seen_ms=seen,code=msg.data))
            if self.first is None:
                if not near or msg.data!='g2l':
                    self.request=None
                elif self.motion and seen==t-50:
                    self.request=seen
        if self.first is None and self.low is not None and t-self.low>=1000 and self.request is not None:
            self.first=t
            self.marks.update({'locate.request':self.request,'locate.low':self.low,'locate.input':t})
            self.data['attempt']=view
        changed=self.first is not None
        require(row['input']['code']==(0 if changed else 2) and row['start_ms']==self.first
                and row['x_dev']==(2. if self.bad and changed else 0.)
                and row['request_ms']==self.request and row['low_ms']==self.low,'没有同时满足本次请求与实际停稳')
        if changed:
            self.data['quality_samples']+=1
            if abs(f['speed'])>.05:
                self.marks.setdefault('locate.restart',t)

    def finish(self,path):
        lp=self.data['readback']=readback(path)
        issues=['区内模拟非 GPS 输出不等同于室内定位确认，未代发定位放行']
        if self.first is not None:
            require('request_gid' in self.data['channels'],'未核实本次请求回调时的发布者')
            issues.append('记录了回调时唯一发布端，ROS 订阅未提供单条消息的发布端标识')
        if 'locate.enter' not in self.marks:
            issues.append('未进入切换区，入口附近的停稳或切换输入不能证明入区')
        if self.first is None:
            issues.append('实载停车切换关闭，未观察到入区方向请求与停稳同时成立')
        if self.bad and self.first is not None and not lp.get('quality'):
            issues.append('已发送模拟激光定位异常，缺 LP 质量回调证据')
        return self.first is not None and 'locate.enter' in self.marks,self.data,self.marks,issues


def replay(runtime,check,f):
    from representative_permit_proof import take
    rows=list(take(f,TOPIC,'S.rx'))
    # 同帧后半程收到的信号只在下一步使用。
    t=f['sim_ms']
    before,check.pending=getattr(check,'pending',[]),[]
    for rec,msg in rows:
        (before if rec['observed_sdk_ms']<t else check.pending).append((rec,msg))
    check.signals=before
    for rec,msg in before:
        runtime.switch.receive(rec['observed_sdk_ms'],msg.data)
