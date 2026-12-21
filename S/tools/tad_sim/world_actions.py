"""One queue per SDK session. Acceptance is separate from the actual world response."""
import json
import re
import sqlite3
from contextlib import closing
from adapter.editable_world import validate,schedule


def enqueue(job,body,at_ms,epoch,world=None):
    ident=body.get('request_id')
    if type(body.get('scene_epoch')) is not int or body['scene_epoch']!=epoch:
        raise ValueError('路障操作场景代次失效')
    if len(body.keys() & {'undo','navigation','event_edit','trigger','command','tune'})!=1:
        raise ValueError('请选择一项运行操作')
    if 'undo' in body:
        keys={'request_id','undo','scene_epoch'}
    elif 'navigation' in body:
        keys={'request_id','navigation','scene_epoch','task'}
        if body['navigation'] not in ('pause','continue'):
            raise ValueError('未知导航操作')
    elif 'event_edit' in body or 'trigger' in body:
        config=job.manifest['snapshot'].get('business',{})
        current=world or {}
        events={**config.get('draft',{}).get('events',{}),**current.get('event_overrides',{})}
        for pending in getattr(job,'previews',{}).values():
            events.update(pending.get('event_edit',{}))
    if 'event_edit' in body:
        from business_elements import inspect
        keys={'request_id','event_edit','scene_epoch'}
        patch=body['event_edit']
        if not isinstance(patch,dict) or not patch or not all(isinstance(v,dict) and
                v.get('enabled',True) for v in patch.values()):
            raise ValueError('请提供启用的新事件或待修改的事件')
        if any(k in current.get('latest_events',{}) for k in patch):
            raise ValueError('已触发事件不能修改')
        if any('event_edit' in p or 'trigger' in p for p in job.previews.values()):
            raise ValueError('请将事件修改合并到一份预览或撤销之前的操作')
        actors={a['id'] for a in job.manifest['snapshot']['scene_objects']}
        actors.update(a['id'] for a in current.get('entities',[]))
        check=inspect(config.get('elements',{}),dict(events={**events,**patch}),actors=actors)
        if check['issues']:
            raise ValueError('事件检查未通过 '+check['issues'][0]['error'])
    elif 'trigger' in body:
        keys={'request_id','trigger','scene_epoch'}
        if any('event_edit' in p for p in getattr(job,'previews',{}).values()):
            raise ValueError('请先执行或撤销冻结事件修改')
        event=events.get(body['trigger'])
        if not event or not event.get('enabled',True):
            raise ValueError('人工事件不存在或已禁用')
        from adapter.scene_events import has_manual
        if not has_manual(event['condition']):
            raise ValueError('该事件没有人工触发条件')
    elif 'tune' in body:
        keys={'request_id','tune','scene_epoch'}
    elif 'navigation' not in body and 'undo' not in body:
        keys={'request_id','command','scene_epoch'}
        cmd=validate(body['command'])
        if 'reference' in body:
            keys.add('reference')
            if cmd['op']!='add' or body['reference'] not in ('boundary','axle'):
                raise ValueError('仅新增对象可按车体边界或后轴放置')
    if 'command' in keys and body['command']['op'] not in ('add','perception','weather'):
        keys.add('target_created_ms')
        if type(body.get('target_created_ms')) is not int or not 0<=body['target_created_ms']<=at_ms:
            raise ValueError('缺少有效的路障实例创建时刻')
    if (set(body)!=keys or not isinstance(ident,str) or
            not re.fullmatch('[a-zA-Z0-9_-]{1,100}',ident)):
        raise ValueError('操作编号或请求字段无效')
    with closing(sqlite3.connect(job.directory/'world.sqlite')) as db,db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY,at_ms INTEGER,command TEXT)')
        old=db.execute('SELECT at_ms,command FROM inbox WHERE id=?',(ident,)).fetchone()
        if old:
            if json.loads(old[1])!=body:
                raise ValueError('相同操作编号已用于其他路障指令')
            at_ms=old[0]
        else:
            db.execute('INSERT INTO inbox VALUES (?,?,?)',(ident,at_ms,json.dumps(body,allow_nan=False)))
    return dict(token=job.token,scene_epoch=epoch,event=ident,accepted_ms=at_ms,status='queued')


class Inbox:
    def __init__(self,session,epoch):
        self.epoch=epoch
        self.path=session/'world.sqlite'
        self.seq=0

    def poll(self):
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='inbox'").fetchone():
                return []
            rows=db.execute('SELECT rowid,id,at_ms,command FROM inbox WHERE rowid>? ORDER BY rowid',
                            (self.seq,)).fetchall()
        if rows:
            self.seq=rows[-1][0]
        entries=[]
        for _,k,t,raw in rows:
            cmd=json.loads(raw)
            if cmd['scene_epoch']!=self.epoch or cmd.pop('request_id')!=k:
                raise ValueError('操作与运行代次或请求编号不同')
            entries.append(dict(event=k,at_ms=t,**cmd))
        return entries


def convert(recording,selected):
    if not isinstance(selected,list) or not selected or any(not isinstance(k,str) for k in selected):
        raise ValueError('请选择需要转换的人工操作')
    result=[]
    for item in recording.events:
        if item['action']!='barrier':
            continue
        data=item['params']
        if data['origin']=='manual' and not data['error'] and data['event'] in selected:
            frame=recording.at(data['effective_ms'])
            if frame.get('sample_ms')!=data['effective_ms'] or data not in frame['frame']['world']['results']:
                raise ValueError('人工操作缺少对应世界记录')
            result.append(dict(event='manual_'+data['event'],command=data['command'],at_ms=data['effective_ms']))
    if len(result)!=len(selected):
        raise ValueError('人工操作未生效或编号重复')
    return schedule(result)


class TrafficSource:
    """The SDK observes the preceding native tick. The aggregate time can be zero."""
    def __init__(self,objects):
        self.seen=set()
        self.start={obj['id']:float(obj['source'].get('start_t',0))*1000 for obj in objects}
        self.end={obj['id']:float(obj['source']['end_t'])*1000 for obj in objects
                  if float(obj['source'].get('end_t',-1))>0}

    def check(self,ms,traffic):
        present={a['id'] for a in traffic}
        due={k for k,t in self.start.items() if ms>t}
        ended={k for k,t in self.end.items() if ms>t}
        if (self.seen|due)-present-ended:
            raise RuntimeError('原生交通缺少已到场对象，无法确认碰撞或移除')
        for actor in traffic:
            if actor['source_ms']!=max(0,ms-50):
                raise RuntimeError(f"原生交通时刻不一致 {actor['id']} {actor['source_ms']} / {ms}")
        self.seen=present


class ScriptFeedback:
    """Trace velocity targets separately from observed motion, without assigning causality."""
    def __init__(self):
        self.pending={}

    def update(self,t,events,actors):
        result=[]
        for ident,event in events:
            match=re.search(r'type:velocity,value:([-+.0-9Ee]+)(?:,|})',event.get('action',''))
            if not match:
                continue
            target=float(match.group(1))
            info=dict(actor=ident,event=event['id'],target_mps=target,condition_ms=t,
                      kind='script_stop' if target==0 else 'script_speed',effective_ms=None)
            self.pending[ident]=info
            result.append(dict(info,observed_ms=None))
        for actor in actors:
            ident=actor['id']
            info=self.pending.get(ident)
            if info and abs(actor['speed']-info['target_mps'])<=.01:
                result.append(dict(info,observed_ms=t,observed_mps=actor['speed']))
                del self.pending[ident]
        return result
