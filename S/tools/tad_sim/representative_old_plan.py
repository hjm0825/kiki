"""Q27.9 以原生暂停和继续验证控制器实际持有的旧轨迹。S 不发布轨迹或恢复授权。"""
import json
import math
from types import SimpleNamespace

from formal import require

CID='bafef1348e0b3a7ff92907338c1688f4c0ad0d8b1da2fdc7f9c46b1ad2ee1f56'
OPS=('pause','continue')
STATUS='/sim/tracker_status'


class Script:
    def __init__(self,cid):
        require(cid==CID,'非冻结旧轨迹条件')
        self.motion=False
        self.pause=self.low=self.sent=None

    def step(self,t,pose):
        op=None
        if abs(pose.speed)>.05:
            self.motion=True
        if self.pause is None:
            if self.motion and pose.x>=190.:
                self.pause=t
                op='pause'
        elif self.sent is None:
            if abs(pose.speed)>.05:
                self.low=None
            elif self.low is None:
                self.low=t
            elif t-self.low==1000:
                self.sent=t
                op='continue'
        return dict(op=op,pause=self.pause,low=self.low,attempt=self.sent)


def request(runtime,op,active):
    require(op in OPS and runtime.representative.cid==CID and runtime.task==runtime.run_dir.name+'/1',
            '非法恢复导航脚本或目标任务')
    req=dict(task=runtime.task,scene_epoch=runtime.epoch,navigation=op)
    return runtime._navigation([req],active)


class Navigation:
    """SDK 和停派档案各自从首帧重算脚本，只核验回执，不发出导航请求。"""
    def __init__(self,cid,token,epoch):
        self.script=Script(cid)
        self.token,self.epoch=token,epoch
        self.task=token+'/1'
        self.last=None
        self.next_ms=0

    def check(self,t,f):
        from adapter.traffic_permits import wire
        packet=f['world']
        nav=f['navigation']
        inputs=f['representative_business']
        require(t==self.next_ms==packet['ms']==inputs['ms'] and inputs['cid']==CID
                and packet['token']==self.token and packet['epoch']==self.epoch and nav['task']==self.task,
                '旧轨迹脚本时刻、条件、代次或任务不符')
        self.next_ms+=50
        expected=self.script.step(t,SimpleNamespace(x=f['x'],speed=f['speed']))
        op=expected['op']
        require(inputs['old_plan']==expected and len(nav['commands'])==int(op is not None),
                '旧轨迹脚本或导航回执数不符')
        if op is not None:
            reply,=nav['commands']
            req=dict(navigation=op,task=self.task,scene_epoch=self.epoch)
            if reply['sent_ms'] is not None:
                require(reply==dict(request=req,sent_ms=t,raw=wire(0,t),topic='/ui/'+op,error=None)
                        and (op=='pause' or self.last and self.last['op']=='pause'),
                        '旧轨迹导航回执与请求不一致')
                self.last=dict(task=self.task,op=op,sent_ms=t)
            else:
                errors=['导航请求目标已失效']
                if op=='continue' and self.last is None:
                    errors.append('本任务没有可解除的导航暂停请求')
                require(any(reply==dict(request=req,sent_ms=None,error=e) for e in errors),
                        '旧轨迹导航拒绝回执不符')
        require(nav['requested']==self.last,'旧轨迹实际下发记录与回执不符')


def callbacks(path):
    from recording_storage import open_log
    found={}
    with open_log(path,path/'native-planning.log') as log:
        for line,text in enumerate(log,1):
            for op in OPS:
                key=f'[ui{op}_cb] control is '
                if key in text and op not in found:
                    found[op]=dict(line=line,state=text.split(key,1)[1].strip().split()[0],text=text.strip())
    return found


def ms(s,origin):
    if s is None:
        return None
    require(math.isfinite(s),'控制端时戳无效')
    return round(s*1000-origin,6)


def tracker_states(f,states):
    """按任务、场景和控制序号关联。晚到的状态仍按本次执行的指令源戳复核。"""
    from representative_permit_proof import take
    for rec,msg in take(f,STATUS,'S.rx'):
        state=json.loads(msg.data)
        if (state['task_id'],state['scene_epoch'])!=(f['navigation']['task'],f['world']['epoch']):
            continue
        i=state['sequence']
        require(i not in states,'同任务 C1 控制序号重复')
        origin=rec['clock_origin_ms']
        states[i]=dict(seen=f['sim_ms'],sequence=i,stamp=ms(state['sim_time'],origin),
                       consumed=ms(state['trajectory_stamp'],origin),
                       received=ms(state['received_trajectory_stamp'],origin),
                       reason=state['reason'],target=state['target_speed'])


class Audit:
    def __init__(self):
        self.marks={}
        self.proof=dict(issued=[],held=[],observed_after=0,
                        source='导航暂停后等待停稳一秒，使用同任务原有轨迹缓存，无轨迹重发')
        self.last=None
        self.low=None
        self.moved=False
        self.plans={}
        self.states={}
        self.drives=[]

    def operations(self,f,program,view):
        from adapter.traffic_permits import wire
        from representative_permit_proof import take
        t=f['sim_ms']
        speed=abs(f['speed'])
        self.moved |= speed>.05
        op=None
        if 'plan.pause_due' not in self.marks:
            if self.moved and f['x']>=190.:
                self.marks['plan.pause_due']=t
                op='pause'
        elif 'plan.continue_due' not in self.marks:
            if speed>.05:
                self.low=None
            elif self.low is None:
                self.low=t
            elif t>=self.low+1000:
                self.marks['plan.continue_due']=t
                op='continue'
        require(program==dict(op=op,pause=self.marks.get('plan.pause_due'),low=self.low,
                              attempt=self.marks.get('plan.continue_due')),'旧轨迹请求时刻或停车区间变化')
        nav=f['navigation']
        commands=nav['commands']
        require(nav['task']==f['world']['token']+'/1' and len(commands)==int(op is not None),
                '导航干预次数或当前任务不符')
        if op is not None:
            reply,=commands
            req=dict(navigation=op,task=nav['task'],scene_epoch=f['world']['epoch'])
            require(reply['request']==req,'旧轨迹试验请求错配')
            if reply['sent_ms'] is not None:
                require(reply==dict(request=req,sent_ms=t,raw=wire(0,t),topic='/ui/'+op,error=None)
                        and (op=='pause' or self.last and self.last['op']=='pause'),'导航恢复次序或下发内容不符')
                self.marks['plan.'+op]=t
                self.last=dict(task=nav['task'],op=op,sent_ms=t)
            else:
                require(reply['error'] in ('导航请求目标已失效','本任务没有可解除的导航暂停请求'),
                        '未发出请求且缺失入口原因')
            self.proof['issued'].append(dict(frame=view,response=reply))
        require(nav['requested']==self.last,'记录的导航请求与实发命令不一致')
        for name in OPS:
            sent=list(take(f,'/ui/'+name))
            require(len(sent)==int(self.marks.get('plan.'+name)==t),'导航操作未送达 S 发送端或重复')
            for rec,msg in sent:
                require(rec['sdk_ms']==t and msg.header.frame_id=='map' and
                        (msg.point.x,msg.point.y,msg.point.z)==(0.,0.,0.),'导航报文、帧或参数不符')

    def step(self,f,program,view):
        from representative_permit_proof import take
        self.operations(f,program,view)
        t=f['sim_ms']
        for rec,msg in take(f,'/trajectory_infos','S.rx'):
            stamp=rec['sdk_ms']
            if stamp is None:
                continue
            item=dict(stamp=stamp,seen=t,source=rec['sequence'],estop=msg.estop_command.command,
                      command=msg.task_type.command,points=len(msg.trajectory.points),
                      moving=any(p.longitudinal_velocity_mps>.05 for p in msg.trajectory.points))
            self.plans.setdefault(stamp,[]).append(item)
        tracker_states(f,self.states)
        if 'plan.continue' in self.marks:
            c=f['control']
            if c['accepted']:
                self.drives.append(dict(t=t,sequence=c['sequence'],speed=f['speed'],throttle=c['throttle'],
                                        brake=c['brake'],source=c['sdk_source_ms']))
            if abs(f['speed'])>.05:
                self.marks.setdefault('plan.resume_motion',t)

    def finish(self,path):
        notes=['原生导航暂停与继续不提供独立的执行权限代次，保留轨迹、控制与运动的分项证据']
        self.proof['responses']=responses=callbacks(path)
        t=self.marks.get('plan.continue')
        if t is None:
            return False,self.proof,self.marks,notes+['未形成同任务暂停和实际停稳后的继续请求']
        answered=(set(responses)==set(OPS) and responses['pause']['state']=='pause'
                  and responses['continue']['state']=='continue'
                  and responses['pause']['line']<responses['continue']['line'])
        self.proof['ordered_callbacks']=answered
        if not answered:
            notes.append('未核实 P1 依次进入暂停和解除本次导航暂停')
        # 切分时钟严格小于继续请求。仅以控制状态和实发命令共同举证，不能由 ROS 发送推定采用。
        before=[s for s in self.states.values() if s['seen']<t and s['stamp']<t and s['received'] is not None]
        prior=max(before,key=lambda v:v['sequence'],default=None)
        self.proof['before']=prior
        for d in self.drives:
            s=self.states.get(d['sequence'])
            if not s or s['stamp']!=d['source'] or s['stamp']<=t:
                continue
            self.proof['observed_after']+=1
            stamp=s['consumed']
            if stamp is None:
                continue
            if stamp>t:
                self.marks.setdefault('plan.fresh',d['t'])
                continue
            if stamp>=t or s['stamp']-stamp>500 or s['reason'] not in ('tracking','trajectory_stop','planner_stop'):
                continue
            rows=self.plans.get(stamp,[])
            if len(rows)!=1 or rows[0]['seen']>=t:
                continue
            proof=dict(control=d,tracker=s,plan=rows[0])
            self.proof['held'].append(proof)
            self.marks.setdefault('plan.before_continue',rows[0]['seen'])
            self.marks.setdefault('plan.held',d['t'])
            if d['throttle']>0 and d['brake']==0 and s['reason']=='tracking':
                key='plan.old_' if answered else 'plan.unconfirmed_'
                self.marks.setdefault(key+'drive',d['t'])
                if d['t']==self.marks.get('plan.resume_motion'):
                    self.marks[key+'motion']=d['t']
                    if not answered:
                        notes.append('实测再次运动使用旧轨迹，未核实导航暂停及继续在 P1 生效')
        available=bool(prior and 0<t-prior['received']<=500 and len(self.plans.get(prior['received'],[]))==1
                       and self.plans[prior['received']][0]['seen']<t)
        self.proof['in_simulation_window']=available
        if not self.proof['held']:
            notes.append('未取得继续后旧轨迹仍参与本次控制计算的回执，不推断已拒绝')
        if not available:
            notes.append('恢复请求前未证实 500 ms 仿真时窗内的旧轨迹在 C1 缓存')
        else:
            old=self.proof['at_request']=self.plans[prior['received']][0]
            if not old['moving'] or old['estop'] or old['command']:
                notes.append('缓存记录为停车或无行驶速度轨迹，不能据此证明能拒绝旧行驶轨迹')
        return bool(answered and available),self.proof,self.marks,notes
