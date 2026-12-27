"""只读 4259 单车。仓库根目录用 S/venv/bin/python -B 运行，JSON 输出到标准输出。"""
import base64
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import struct
import sys
import zlib

ROOT=Path.cwd()
OUT=ROOT/'S/runs/s-q11-qiys2knz'
PREV=OUT.parent/'s-q11-os3mos4a'
STATE=OUT/'S/runs/tad-sim'
TOKEN='94ab04fef38145e18659bfbb55c91a6c'
CID='b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
TASK=TOKEN+'/1'
EPOCH=1798275861015121
CAR=STATE/'runs'/TOKEN
HASHES={
    CAR/'manifest.json':'5a13b4454c4a51887f98c1f34cfbfbd9ee74cf13826fc19343606a1cf4746531',
    CAR/'formal-finished.json':'9c35bcce0443d9d26afeeea29fe60fdfb3ddb61338ecace6e4d677e3c7be0957',
    CAR/'history.db':'107ac5e6f8bfe585ea7e702c9217cce186d02999153b88875026ef6e5d15f180',
    CAR/'sdk-execution.json':'510e751801576d66c6294f694337001ac6102d6b134923da85e9d66f46084f5c',
    CAR/'sdk.blocks':'71fecf7049ab930944741ff6c4b28e242df5a4aa1df47ee8cd168e7ccd33a010',
    OUT/'progress.jsonl':'962442b54c1932486acfc9f3eb850df04122c3334c696c2c5c669ef8205621e1',
    OUT/'pause-request.json':'a034b7d2dcb2438af9534a61336ccae0db08ab7726853626757776844021c454',
    OUT/'dispatch':'e947245a6dec97e4e2dcb198ae747e9eb7f10b29bd277bd06b612377f1341d34',
}
WIRES={'/sim/applied_control':'AppliedControl','/sim/control_lease':'ControlLease',
       '/sim/control_cmd':'ControlCommand','/sim/task_context':'TaskContext'}
ONLY={'motion','control','world','decision','navigation'}|{'wire:'+k for k in (*WIRES,'/obstime_count','/nav_error_code')}


def need(condition,msg):
    if not condition:
        raise ValueError(msg)


def read(p):
    return json.loads(p.read_bytes())


def frozen(db):
    need(db.resolve(strict=True)==db and db.is_file() and db.stat().st_nlink==1,'数据库路径或硬链接异常')
    for suffix in ('-journal','-wal','-shm'):
        need(not os.path.lexists(str(db)+suffix),'存在旁路文件 '+suffix)


def verify_inputs():
    for db in (STATE/'batches.sqlite',CAR/'history.db'):
        frozen(db)
    need(read(OUT/'before.json')==read(OUT/'after.json')==read(PREV/'after.json')
         and not read(OUT/'after.json')['services'] and (OUT/'pause').is_file(),'未核实停服')
    stamps=[]
    for p,expected in HASHES.items():
        need(p.resolve(strict=True)==p and p.is_file() and p.stat().st_nlink==1,'原件身份 '+p.name)
        st=p.stat()
        stamps.append((st.st_ino,st.st_mtime_ns,st.st_size))
        h=hashlib.sha256()
        with p.open('rb') as f:
            for buf in iter(lambda:f.read(1<<20),b''):
                h.update(buf)
        need(h.hexdigest()==expected,'原件摘要 '+p.name)
    return stamps


class Cdr:
    """仅解本车四种小端 CDR。按 C1 消息定义读字段，跳过未定义的对齐字节。"""
    def __init__(self,rec):
        buf=zlib.decompress(base64.b64decode(rec['cdr_zlib'],validate=True))
        need(buf[:4]==bytes([0,1,0,0]),'CDR 封装')
        self.b=buf[4:]
        self.pos=0

    def field(self,fmt):
        n=struct.calcsize('<'+fmt)
        self.pos+=(-self.pos)%n
        v,=struct.unpack_from('<'+fmt,self.b,self.pos)
        self.pos+=n
        return v

    def flag(self):
        v=self.field('B')
        need(v in (0,1),'布尔字段')
        return bool(v)

    def string(self):
        n=self.field('I')
        value=self.b[self.pos:self.pos+n]
        need(n>0 and len(value)==n and value[-1]==0,'CDR 字符串')
        self.pos+=n
        return value[:-1].decode()


def decode(name,rec):
    kind=WIRES[name]
    need(rec['type']=='carla_sim_msgs/msg/'+kind and rec['clock_origin_ms']==1000
         and rec['source']==('S.rx' if kind=='ControlCommand' else 'S.tx'),'话题或来源')
    d=Cdr(rec)
    stamp=d.field('i')*10**9+d.field('I')
    frame=d.string()
    epoch,task=d.field('Q'),d.string()
    need(epoch==EPOCH and task==TASK,'任务或场景错配 '+kind)
    need(rec['ros_ns']==stamp and stamp==(rec['sdk_ms']+1000)*10**6,'源戳错配')
    v=dict(ms=rec['sdk_ms'],mono=rec['monotonic_ns'],seq=rec['sequence'])
    if kind=='TaskContext':
        need(frame=='map','坐标系')
        v['allowed']=d.flag()
        return v  # 仅核任务前缀和 control_allowed，未用后续目标或阶段补判
    v['sequence']=d.field('Q')
    if kind=='ControlLease':
        v.update(enabled=d.flag(),suspended=d.flag())
    else:
        if kind=='AppliedControl':
            v['frame']=d.field('Q')
        v.update(throttle=d.field('f'),brake=d.field('f'),steer=d.field('f'))
        if kind=='AppliedControl':
            v.update(accepted=d.flag(),reason=d.string())
    need(d.pos==len(d.b),'CDR 多余尾部')
    return v


def control(f,applied,cmd):
    c=f['control']
    a=c['lease_age']
    t=f['sim_ms']
    need(f['outputs']['applied_task']==f['navigation']['task']==TASK and f['world']['epoch']==EPOCH
         and f['world']['token']==TOKEN and f['world']['ms']==t,'任务不一致')
    need(all(type(x) is bool for x in (c['accepted'],a['wall_only_expired'],a['confirming_renewal']))
         and type(c['sequence']) is int and all(math.isfinite(c[k]) for k in ('brake','throttle','steer')),
         '控制标志或数值')
    need(all(c[k]==applied[k] for k in ('sequence','frame','throttle','brake','steer','accepted','reason'))
         and applied['ms']==t and c['frame']==t//50+1 and applied['mono']<=f['monotonic_ns'],
         '应用控制回执不一致')
    fresh_sim=a['sim_ms'] is not None and -.001<=a['sim_ms']<=500.
    fresh_wall=a['wall_ms'] is not None and 0.<=a['wall_ms']<=500.
    need((a['wall_ms'] is None)==(a['sim_ms'] is None)
         and (a['wall_ms'] is None or (math.isfinite(a['wall_ms']) and math.isfinite(a['sim_ms'])))
         and a['wall_only_expired'] is (fresh_sim and a['wall_ms']>500.),'时效标志不符')
    if not c['accepted']:
        need(c['sequence']==0 and c['source_ms'] is None and c['reason']=='control_not_allowed'
             and c['brake']==1 and c['throttle']==c['steer']==0,'拒控未制动')
        return
    tr=f['outputs']['tracker']
    need(c['reason']=='accepted' and fresh_wall and fresh_sim and not a['confirming_renewal']
         and f['navigation']['active'] is True and f['outputs']['stage_received'] is True
         and tr and tr['task_id']==TASK and tr['scene_epoch']==EPOCH
         and tr['sequence']==c['sequence']>0,'已接受控制任务或时效冲突')
    need(cmd and cmd['sequence']==c['sequence'] and cmd['ms']==c['source_ms']==c['sdk_source_ms']
         and -.001<=(t-50)-cmd['ms']<=500 and 0<applied['mono']-cmd['mono']<=500_000_000
         and cmd['seq']<applied['seq'] and cmd['steer']==c['steer'] and c['brake']==cmd['brake']
         and c['throttle']==(0. if cmd['brake']>0 else cmd['throttle']),'控制来源或施加值不符')


def body(x,y,yaw,geo):
    ctr=geo['boundingBoxCenter']
    dim=geo['dimensions']
    a,b=dim['length']/2,dim['width']/2
    c,s=math.cos(yaw),math.sin(yaw)
    cx=x+c*ctr['x']-s*ctr['y']
    cy=y+s*ctr['x']+c*ctr['y']
    dx,dy=abs(a*c)+abs(b*s),abs(a*s)+abs(b*c)
    need(all(math.isfinite(v) for v in (cx,cy,dx,dy)) and min(a,b)>0,'无效外廓')
    return dict(front_to_fork_m=192-(cx+dx),front_to_wall_m=204-(cx+dx),
                within_entry=cx-dx>=150 and cx+dx<192 and cy-dy>507 and cy+dy<513 and abs(yaw)<1e-5)


def frames():
    sys.path.insert(0,str(OUT/'S/tools/tad_sim'))
    from history import RecordedRun
    r=RecordedRun(CAR)
    need(r.run_id==TOKEN and r.status=='complete' and not r.sdk_error and r.schema==2,'原件未完成')
    with closing(sqlite3.connect((CAR/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        for i,(t,b) in enumerate(db.execute('SELECT t,block FROM frames ORDER BY t')):
            f,gaps=r._sample(db,t,b,ONLY)
            need(not gaps and f and f['sdk_ms']==f['sim_ms']==t==50*i,'帧缺失或倒退')
            yield f


def audit():
    before=verify_inputs()
    m,finish,sdk=(read(CAR/p) for p in ('manifest.json','formal-finished.json','sdk-execution.json'))
    ticket=read(OUT/'dispatch')
    need(ticket==read(OUT/'prepare') and ticket['source']==PREV.name and ticket['out']==OUT.name
         and ticket['next']==ticket['full_plan_next']==4259 and ticket['pause_after']==1,'派发依据')
    log=[json.loads(s) for s in (OUT/'progress.jsonl').read_bytes().splitlines()]
    start,back,receipt,stop=log[-4:]
    need([e['event'] for e in log[-4:]]==['开始','回读','归档对账','异常']
         and start['token']==back['token']==TOKEN and start['slot']==back['slot']==4259
         and back['audit']=='verified' and back['platform']==back['algorithm']=='证据不足'
         and receipt['result']['completed']==1 and '两份原始控制、错误与等待日志不符' in receipt['result']['warning']
         and start['ns']<back['ns']<receipt['ns']<read(OUT/'pause-request.json')['ns']<stop['ns'],'原始停派事实')
    camp=m['campaign']
    need((camp['cid'],camp['slot'],camp['rep'],camp['kind'])==(CID,4259,2,'diagnostic')
         and m['formal']['condition_sha256']==CID and m['mode']=='formal' and m['recording']=='locked'
         and m['run_id']==finish['token']==TOKEN and finish['manifest_sha256']==HASHES[CAR/'manifest.json']
         and m['step_ms']==50 and m['frame_count']==sdk['steps']==3646
         and sdk['first_sdk_ms']==0 and m['last_ms']==sdk['last_sdk_ms']==182250
         and m['last_ms']-sdk['task_start_ms']==m['formal']['observation_ms']==180000,'任务或观测窗')
    p=finish['pause']
    need(p['status']=='resumed' and p['resume']==dict(token=TOKEN,phase='running')
         and p['token']==TOKEN and p['cid']==CID and 0<p['request']['stamp']<=p['request_ns']
         <=p['frozen']['stamp']<=p['begin_ns']<=p['end_ns']-2_000_000_000,'冻结凭证')
    geo=sdk['native_reset']['measured_geometry']
    commands={}
    grants=[]
    rows=[]
    source_lag=Counter()
    age_gaps=[]
    first_due=low=None
    moved=False
    previous=-1
    wire_count=Counter()
    last_wire={}
    for f in frames():
        t=f['sim_ms']
        need(previous<f['monotonic_ns'] and not p['begin_ns']<=f['monotonic_ns']<p['end_ns'],'单调时间或冻结区间')
        previous=f['monotonic_ns']
        world=f['world']
        obj,=world['entities']
        need(obj['id']==1073741850 and obj['source']=='S' and obj['kind']=='static' and obj['created_ms']==0
             and (obj['x'],obj['y'],obj['length'],obj['width'],obj['yaw'],obj['speed'])==(205,510,2,6,0,0)
             and f['objects']==[obj] and world['observed_ms']==t,'路障或物体状态')
        need(f['task_start_ms']==(sdk['task_start_ms'] if t>=sdk['task_start_ms'] else None)
             and f['representative_business']['cid']==CID and f['representative_business']['ms']==t,'SDK 任务错配')
        x,y,yaw,speed=(f[k] for k in ('x','y','yaw','speed'))
        pose=body(x,y,yaw,geo)
        if abs(speed)>.05:
            moved=True
            low=None
        elif not moved or not 150<=x<204 or abs(y-510)>3:
            low=None
        elif low is None:
            low=t
        elif first_due is None and t-low==1000:
            first_due=t
        need(first_due==f['representative_business']['freeze_due_ms'],'冻结触发未对齐')
        wires={k:[decode(k,v) for v in f['wire'].get(k,())] for k in WIRES}
        for name in ('/nav_error_code','/obstime_count'):
            for msg in f['wire'].get(name,()):
                wire_count[name]+=1
                last_wire[name]={k:msg[k] for k in ('observed_sdk_ms','monotonic_ns','sequence')}
                last_wire[name]['frame_ms']=t
        for cmd in wires['/sim/control_cmd']:
            need(cmd['sequence'] not in commands,'控制请求序号重复')
            commands[cmd['sequence']]=cmd
        applied,=wires['/sim/applied_control']
        cmd=commands.get(applied['sequence'])
        control(f,applied,cmd)
        c=f['control']
        age=c['lease_age']
        if c['accepted']:
            source_lag[t-c['source_ms']]+=1
            age_gaps.append(applied['mono']-cmd['mono'])
        if grants:
            need(abs((t-50)-grants[-1]['ms']-age['sim_ms'])<1.e-6
                 and 0<=age['wall_ms']<=(applied['mono']-grants[-1]['mono'])/1e6+.000001
                 and (not c['accepted'] or grants[-1]['enabled']),'租约仿真/墙钟时龄或有效性')
        paired=wires['/sim/task_context']
        issued=wires['/sim/control_lease']
        need(len(issued)==len(paired)<=1,'上下文与授权不配对')
        if issued:
            grant,=issued
            ctx,=paired
            need(grant['ms']==ctx['ms']==t and grant['enabled']==ctx['allowed']==f['navigation']['active']
                 and not grant['suspended'] and grant['sequence']==len(grants)+1
                 and applied['mono']<=ctx['mono']<=grant['mono']<=f['monotonic_ns']
                 and applied['seq']<ctx['seq']<grant['seq'],'任务授权发布')
            grants.append(grant)
        if t in (p['request']['ms'],p['frozen']['ms']):
            key='request' if t==p['request']['ms'] else 'frozen'
            need(p[key]==dict(ms=t,due=first_due,stamp=f['monotonic_ns'],speed=speed),'冻结帧身份')
        marker=f['planning_log_read']
        v=dict(ms=t,monotonic_ns=previous,speed=speed,x=x,y=y,yaw=yaw,
               cpu=f['resources'].get('cpu_pct'),accel=f['acceleration'],
               active=f['navigation']['active'],tracker=f.get('tracker_reason'),
               applied_sequence=c['sequence'],source_ms=c['source_ms'],reason=c['reason'],age=age,
               accepted=c['accepted'],brake=c['brake'],throttle=c['throttle'],steer=c['steer'],
               prior_grant=(grants[-1-len(issued)]['sequence'] if len(grants)>len(issued) else None),
               grant_sent=issued[0]['sequence'] if issued else None,
               matched_command_rx_ns=cmd['mono'] if cmd else None,applied_tx_ns=applied['mono'],
               log_offset=marker['offset'],log_transferred=marker['transferred'],
               callbacks={k:[v['sequence'] for v in f['wire'].get(k,())] for k in ('/nav_error_code','/obstime_count')},
               contacts=len(world['ego_contacts']),collision=f['collision'],arrived=f['arrived'],
               **pose)
        rows.append(v)
    need(len(rows)==sdk['steps'] and first_due==p['request']['due'] and rows[-1]['ms']==m['last_ms'],'缺帧或停稳时刻')
    request=p['request']['ms']
    frozen_at=p['frozen']['ms']
    after=[v for v in rows if v['ms']>frozen_at]
    need(after[0]['monotonic_ns']>=p['end_ns'],'恢复帧早于冻结结束')
    post=rows[first_due//50:]
    stop0=post[0]
    first_accepted=next((r for r in after if r['accepted']),None)
    peak=max(rows[1:],key=lambda r:r['cpu'])
    jerk=max((abs(b['accel']-a['accel'])*20,b['ms']) for a,b in zip(rows,rows[1:]))
    moving=[v['ms'] for v in rows if abs(v['speed'])>.05]
    denied=[r for r in rows if not r['accepted']]
    def moving_pairs(flag):
        return [b['ms'] for a,b in zip(rows,rows[1:]) if flag(b) and max(abs(a['speed']),abs(b['speed']))>.05]
    def moments(flag):
        return [r['ms'] for r in rows if flag(r)]
    def spans(values):
        chunks=[]
        for ms in values:
            if not chunks or ms!=chunks[-1][1]+50:
                chunks.append([ms,ms])
            else:
                chunks[-1][1]=ms
        return chunks
    need(before==verify_inputs(),'读取期间原件变化')
    return dict(source=OUT.name,token=TOKEN,slot=4259,task=TASK,scene_epoch=EPOCH,inputs={p.name:v for p,v in HASHES.items()},
        original_readback=back,manifest_outcome=m['outcome'],active_ns=receipt['ns']-start['ns'],
        frames=len(rows),last_ms=m['last_ms'],task_start_ms=sdk['task_start_ms'],
        active_ranges=spans(moments(lambda q:q['active'])),motion_ranges=spans(moving),
        original_authorization_field=m['formal']['independent_authorization'],
        control=dict(applied_tx=len(rows),commands_rx=len(commands),grants_tx=len(grants),accepted=len(rows)-len(denied),
            frame_minus_command_ms={str(int(k)):v for k,v in sorted(source_lag.items())},
            max_command_rx_to_applied_tx_ns=max(age_gaps),
            max_accepted_lease_wall_ms=max(r['age']['wall_ms'] for r in rows if r['accepted']),
            max_accepted_lease_sim_ms=max(r['age']['sim_ms'] for r in rows if r['accepted']),
            adjacent_accepted_same_sequence=sum(a['accepted'] and b['accepted'] and a['applied_sequence']==b['applied_sequence']
                                               for a,b in zip(rows,rows[1:])),
            denied=len(denied),denied_ranges=spans([v['ms'] for v in denied]),
            denied_moving_or_one_step_stop=moving_pairs(lambda q:not q['accepted']),
            wall_only_expired=moments(lambda q:q['age']['wall_only_expired']),
            confirming_renewal=moments(lambda q:q['age']['confirming_renewal']),
            stale_state=moments(lambda q:q['tracker']=='stale_state'),
            stale_while_moving=moving_pairs(lambda q:q['tracker']=='stale_state')),
        freeze=dict(receipt=p,elapsed_ns=p['end_ns']-p['begin_ns'],first_resumed=after[0]['ms'],
            first_accepted_ms=first_accepted['ms'] if first_accepted else None,
            grants=[q for q in grants if request-100<=q['ms']<=frozen_at+400],
            frames=[v for v in rows if request-50<=v['ms']<=frozen_at+1000]),
        geometry=dict(native_geometry=geo,first_low_ms=first_due-1000,confirmed_ms=first_due,post_frames=len(post),
            min_front_to_fork_m=min(v['front_to_fork_m'] for v in rows),
            min_front_to_wall_m=min(v['front_to_wall_m'] for v in rows),
            entry_frames=sum(v['within_entry'] for v in rows),post_entry_frames=sum(v['within_entry'] for v in post),
            contact_frames=moments(lambda q:q['contacts'] or q['collision']),arrived_frames=moments(lambda q:q['arrived']),
            max_post_speed=max(abs(v['speed']) for v in post),
            max_post_steer=max(abs(v['steer']) for v in post),
            max_post_delta_m=max(math.hypot(v['x']-stop0['x'],v['y']-stop0['y']) for v in post),
            max_post_yaw_delta_rad=max(abs(v['yaw']-stop0['yaw']) for v in post),
            post_full_brake=sum(v['brake']==1 and v['throttle']==0 for v in post)),
        cpu_peak=dict(ms=peak['ms'],pct=peak['cpu']),jerk_peak=dict(ms=jerk[1],mps3=jerk[0]),
        callback_counts=dict(wire_count),last_callback=last_wire,last_frames=rows[-6:],
        scope=['单车 SDK 记录和选定通道。未读正式台账，未补封、签发或改判。',
               '控制应用帧减命令源戳与门控使用的前一步仿真时刻差一个 50 ms 步。接收至应用发送间隔仅为 S 侧记录值。',
               '任务上下文仅核前缀至 control_allowed。任务、授权发布与实际施加控制相符，不证明 C1 收到每条授权。末帧两话题仅核回调元数据，未认定日志或配对完整。',
               '外廓仅按各实测帧独立计算，未复算连续扫掠和通行授权。原始峰值不填入正式判定。'])


if __name__=='__main__':
    proof=audit()
    if len(sys.argv)==1:
        print(json.dumps(proof,ensure_ascii=False,indent=2,allow_nan=False))
    else:
        need(sys.argv[1:]==['--check'],'只支持 --check')
        need(read(Path(__file__).with_name('control-4259.json'))==proof,'核对不一致')
        print('4259 控制、任务、冻结与各帧外廓核对一致，保留两项证据不足。')
