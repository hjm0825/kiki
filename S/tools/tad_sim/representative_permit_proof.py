"""逐次核对区域访问、实际发令、回显及后轴过点。S 侧发令记录不代表 P1 解除了等待。"""
from adapter.traffic_permits import REPLY,TOPIC
from formal import require
from formal_permit_conflict import GLOBAL


def take(f,topic,source='S.tx'):
    from pilot_readback import decode
    t=f['sdk_ms']
    for rec in f['wire'].get(topic,()):
        require(rec['source']==source and rec['observed_sdk_ms'] in ((t,) if source=='S.tx' else (t-50,t)),
                '业务报文来源或接收时钟 '+topic)
        yield rec,decode(rec)


def raw(msg):
    stamp=msg.header.stamp
    return dict(header=dict(frame_id=msg.header.frame_id,stamp=dict(sec=stamp.sec,nanosec=stamp.nanosec)),
                point=dict(x=msg.point.x,y=msg.point.y,z=msg.point.z))


def queue_release(run):
    """按单份日志的原顺序检查 S04 前车先放行。回调、许可消费与位置另列。"""
    from formal_permit_conflict import callbacks
    from recording_storage import logs,open_log
    proof=[]
    for file in logs(run.path,'glog/move_base*'):
        if file.is_dir():
            continue
        with open_log(run.path,file) as stream:
            entries=[v for v in callbacks(stream) if 'topic' in v or 'check' in v]
        allowed=queue_consumption(entries)
        proof.append(dict(file=str(file.relative_to(run.path)),events=len(entries),
                          received=[v for v in entries if 'topic' in v],allowed=allowed))
    return proof


def queue_consumption(entries):
    received=[v for v in entries if 'topic' in v]
    if len(received)!=1:
        return None
    command=received[0]
    if (command['topic']!=TOPIC or command['area']!='s_22' or command['zone']!=22 or not command['run']):
        return None
    return next((v['line'] for v in entries if v['line']>command['line'] and v.get('check')=='allow'),None)


class Visits:
    topics=(TOPIC,REPLY,GLOBAL)

    def __init__(self,row,elements):
        self.row=row
        self.elements=elements
        self.zones={k:v for k,v in elements.items() if v['kind']=='traffic' and v.get('enabled',True)}
        self.last_x=None
        self.inside=set()
        self.visits={}
        self.events=[]
        self.actual=[]
        self.confirmed=set()
        self.unmatched=[]
        self.globals=[]
        self.marks={}
        self.count=0

    def step(self,f,additional=None):
        t=f['sdk_ms']
        packet=f['world']['permits']
        sends=packet['sends']
        replies=packet['replies']
        require([raw(m) for _,m in take(f,TOPIC)]==[s['raw'] for s in sends] and
                [(r['observed_sdk_ms'],raw(m)) for r,m in take(f,REPLY,'S.rx')]==
                    [(r['observed_ms'],r['raw']) for r in replies] and
                [raw(m) for _,m in take(f,GLOBAL)]==([additional['raw']] if additional else []),
                '许可记录与 ROS 实际发令、应答不符')
        self.observe(t,f['x'],packet,additional)

    def observe(self,t,x,packet,additional=None):
        """先检查由上一姿态引起的越线，再加入当前帧才发布的许可。"""
        require(t==50*self.count and packet['visits'].keys()==self.zones.keys(),'访问帧或区域错配')
        self.count+=1
        for name,v in packet['visits'].items():
            key=name+'.'+str(v['visit'])
            if v['inside'] and key not in self.visits:
                require(v['entered_ms']==t and v['zone']==self.zones[name]['zone'],'访问起点或区域')
                self.inside.add(key)
                self.marks['entry.'+key]=t
                self.visits[key]=dict(name=name,zone=v['zone'],entry=v['entry'],stop=v['stop'],
                    candidates=v['entry_candidates'],entered=t,permit=None,cross=None,exited=None)
            if key not in self.inside:
                continue
            item=self.visits[key]
            if item['stop']:
                stop=self.elements[item['stop']]['points'][0][0]
            else:
                # 对多候选入口只能判定越过所有候选点的事实，禁止自行为 P1 选点。
                stops=[self.elements[self.zones[name]['entries'][k]]['points'][0][0]
                       for k in item['candidates'] if k in self.zones[name]['entries']]
                stop=max(stops,default=None)
            if (stop is not None and self.last_x is not None and self.last_x<=stop<x and
                    item['cross'] is None):
                item.update(cross=t,before=self.last_x,after=x,stop_x=stop,permit_before=item['permit'])
                item['echo_before']=[e['seq'] for e in self.events if e['visit']==key and e['valid']
                                     and e['seq'] in self.confirmed and any(u<t for u in e['responses'])]
                self.marks['cross.'+key]=t
                self.marks['before_cross.'+key]=t-50
                if item['permit'] is None:
                    self.actual.append(t)
            if not v['inside']:
                self.inside.remove(key)
                self.marks['exit.'+key]=t
                item['exited']=t
        self.last_x=x
        if additional:
            self.marks['global.'+str(additional['index'])]=t
            self.globals.append(additional)
        for send in packet['sends']:
            v=send['visit']
            key=send['target']+'.'+str(v['visit'])
            seq=send['seq']
            require(seq==len(self.events)+1 and send['sent_ms']==t and
                    v==packet['visits'][send['target']],'许可顺序、访问或发令时间')
            valid=bool(key in self.inside and v.get('entry') and v.get('stop') and
                       send['raw']['point']['x']==v['zone'] and send['replay_seq'] is None and
                       send['metadata']==dict(request=self.row['id'],vehicle='Ego_001',visit=v['visit']))
            event=dict(ms=t,seq=seq,visit=key,valid=valid,raw=send['raw'],x=x)
            self.events.append(event)
            self.marks.setdefault('permit.valid' if valid else 'permit.invalid',t)
            if valid and self.visits[key]['permit'] is None:
                self.visits[key]['permit']=seq
        for r in packet['replies']:
            seq=r['seq']
            if seq is None:
                self.unmatched.append(t)
                continue
            require(1<=seq<=len(self.events) and r['raw']==self.events[seq-1]['raw'] and
                    self.events[seq-1]['ms']<=r['observed_ms']<=t,'许可回显未匹配原令')
            self.confirmed.add(seq)
            self.marks.setdefault('permit.echo',t)
            self.events[seq-1].setdefault('responses',[]).append(t)

    def facts(self):
        marks=self.marks
        scope='实发许可按区域、唯一入口、访问及实测后轴过点核对，回显只证实报文匹配'
        proof=dict(visits=self.visits,sends=self.events,echoed=sorted(self.confirmed),
                   unmatched_ms=self.unmatched,global_sends=self.globals,scope=scope)
        issues=[]
        if self.events and not self.confirmed:
            issues.append('区域许可无对应回显')
        if self.unmatched:
            issues.append('存在未匹配回显')
        # 无独立接收证据时即使已发有效许可，也不把实际过点判定为完成验收。
        uncertain=any(v.get('permit_before') and not v.get('echo_before') for v in self.visits.values())
        if uncertain:
            issues.append('越线前该次访问的有效区域许可无匹配回显，不能以后续回显补证')
        metric=None
        if self.actual or (self.visits and not uncertain and all(v['stop'] for v in self.visits.values())):
            metric=dict(value=len(self.actual),ms=self.actual[0] if self.actual else (self.count-1)*50,
                        samples=self.count,method=scope)
        return proof,marks,issues,metric
