"""Map defaults, per-scene patches and referential checks for the business editor."""
from copy import deepcopy
import json
import re

from business_map import canonical, number, sha
from road_export import sampled
from site_map import SiteMap, matches_id

AREAS={'traffic','obs_check','speed','no_bypass','location'}
POINTS={'stop','wait'}
LINES={'stop_line','dock','trigger'}
KEY=re.compile(r'[\w.-]{1,64}')


def check_key(k):
    if not isinstance(k,str) or not KEY.fullmatch(k) or k in ('__proto__','constructor','prototype'):
        raise ValueError('元素编号仅支持文字、数字、点、横线和下划线')
    return k


def fields(rows,partial=False):
    if not isinstance(rows,dict):
        raise ValueError('元素集合须按编号保存')
    for k,row in rows.items():
        check_key(k)
        if not isinstance(row,dict) or row.keys()-{'kind','name','points','enabled','distance','speed',
                                                  'zone','entries','event','area','road','mode'}:
            raise ValueError(f'{k} 未知业务属性')
        if not partial or 'kind' in row:
            if row.get('kind') not in AREAS|POINTS|LINES:
                raise ValueError(f'{k} 未知元素类型')
        if 'enabled' in row and type(row['enabled']) is not bool:
            raise ValueError(f'{k} 启用状态有误')
        for field in ('event','area','road'):
            if row.get(field):
                check_key(row[field])
        if 'name' in row and not isinstance(row['name'],str):
            raise ValueError(f'{k} 名称有误')
        if 'entries' in row:
            if not isinstance(row['entries'],dict):
                raise ValueError(f'{k} 入口应与停车点配对')
            for entry,stop in row['entries'].items():
                check_key(entry)
                check_key(stop)
        pts=row.get('points',[])
        if not isinstance(pts,list) or not all(isinstance(p,list) and len(p)==2 and all(map(number,p)) for p in pts):
            raise ValueError(f'{k} 坐标应为平面米制点列')


def overlay(base,draft):
    if not isinstance(draft,dict) or draft.keys()-{'added','patch','events'}:
        raise ValueError('未知场景覆盖字段')
    added,patch=draft.get('added',{}),draft.get('patch',{})
    fields(base)
    fields(added)
    fields(patch,True)
    if added.keys() & base.keys() or added.keys() & patch.keys():
        raise ValueError('新增编号与继承元素重复')
    rows=deepcopy({**base,**added})
    errors=[]
    for key,values in patch.items():
        if key not in base:
            errors.append(dict(object=key,error='基础元素已删除，请移除覆盖或重新关联'))
        elif 'kind' in values and values['kind']!=base[key]['kind']:
            raise ValueError('继承元素不能改变类型')
        else:
            rows[key].update(deepcopy(values))
    return rows,errors


def links(item):
    for field in ('area','event'):
        if item.get(field):
            yield field,item[field]
    for entry,stop in item.get('entries',{}).items():
        yield 'entry',entry
        yield 'stop',stop


def inspect(base,draft,roads=None,actors=None):
    rows,errors=overlay(base,draft)
    events=draft.get('events',{})
    if not isinstance(events,dict):
        raise ValueError('事件应按编号保存')
    refs={}
    def issue(i,message):
        errors.append(dict(object=i,error=message))
    def require(i,dest,kinds=None,event=False):
        target=(events if event else rows).get(dest)
        refs.setdefault(('event/' if event else '')+dest,[]).append(i)
        if not target or not target.get('enabled',True) or kinds and target.get('kind') not in kinds:
            issue(i,f'关联 {dest} 缺失、已禁用或类型不符')
    for k,v in events.items():
        check_key(k)
        if (not isinstance(v,dict) or type(v.get('enabled',True)) is not bool or
                not all(isinstance(v.get(f,[]),list) for f in ('targets','requires'))):
            raise ValueError('事件引用格式有误')
    seen,visiting=set(),set()
    def visit(k):
        if k in visiting:
            issue('event/'+k,'事件依赖成环')
        if k in seen or k not in events or not events[k].get('enabled',True):
            return
        visiting.add(k)
        seen.add(k)
        row=events[k]
        parents=set(row.get('requires',[]))
        targets=set(row.get('targets',[]))
        if 'condition' in row or 'actions' in row or actors is not None:
            from adapter.scene_events import validate_event,condition_refs
            from adapter.editable_world import validate
            def check_actor(ident):
                if actors is not None and ident!='ego' and (type(ident) is not int or ident not in actors):
                    issue('event/'+k,f'关联原生对象 {ident} 缺失')
            def scan(c):
                if 'actor' in c:
                    check_actor(c['actor'])
                for item in c.get('items',[]):
                    scan(item)
            try:
                targets.update(condition_refs(row['condition']))
                scan(row['condition'])
                for a in row['actions'].values():
                    if 'until' in a:
                        targets.update(condition_refs(a['until']))
                        scan(a['until'])
                    cmd=a.get('command',{})
                    if isinstance(cmd,dict) and cmd.get('op')=='permit':
                        if cmd.get('target'):
                            targets.add(cmd['target'])
                    elif isinstance(cmd,dict) and cmd.get('op')=='velocity':
                        check_actor(cmd.get('actor'))
                        issue('event/'+k,'原生脚本动态调速尚无执行回读，仅可保存草稿')
                    else:
                        try:
                            validate(cmd)
                        except ValueError as exc:
                            issue('event/'+k,str(exc))
                parents.update(validate_event(row,rows)[0])
            except (KeyError,TypeError,ValueError,AttributeError) as exc:
                issue('event/'+k,'事件未完成 '+str(exc))
        for child in sorted(parents,key=str):
            if not child:
                issue('event/'+k,'请选择前置事件')
                continue
            require('event/'+k,check_key(child),event=True)
            visit(child)
        for target in sorted(targets):
            require('event/'+k,check_key(target))
        visiting.remove(k)
    for k in events:
        visit(k)
    zone_ids={}
    for k,row in rows.items():
        if not row.get('enabled',True):
            continue
        kind,pts=row['kind'],row.get('points',[])
        if (kind in POINTS and len(pts)!=1 or kind in LINES and len(pts)<2 or
                any(a==b for a,b in zip(pts,pts[1:]))):
            issue(k,'点位或线段不完整')
        if kind in AREAS and (len(pts)<3 or abs(sum(x*v-y*u for (x,y),(u,v) in zip(pts,pts[1:]+pts[:1])))<1e-8):
            issue(k,'请绘制有效区域')
        if kind=='traffic':
            if type(row.get('zone')) is not int or not 0<=row['zone']<2**31 or not row.get('entries'):
                issue(k,'请设置区域编号及入口对应停车点')
            elif row['zone'] in zone_ids:
                issue(k,'区域编号与 '+zone_ids[row['zone']]+' 重复')
            else:
                zone_ids[row['zone']]=k
        if kind=='speed' and (not number(row.get('speed')) or row['speed']<=0):
            issue(k,'请设置正数限速')
        if 'distance' in row and (not number(row['distance']) or row['distance']<0):
            issue(k,'停车距离须为非负数')
        if roads is not None and row.get('road') and row['road'] not in roads:
            issue(k,'关联道路已删除')
        for role,target in links(row):
            require(k,target,{'area':AREAS,'entry':{'trigger','stop_line'},'stop':POINTS}.get(role),role=='event')
    return dict(elements=rows,issues=errors,references={k:sorted(set(v)) for k,v in refs.items()})


def rebase(old,new,draft,choices):
    before,after=[m.supplement.get('elements',{}) for m in (old,new)]
    result=deepcopy(draft)
    conflicts=[]
    for k in result.get('added',{}).keys() & after.keys():
        conflicts.append(dict(object=k,error='新版地图与场景新增元素重名，请先重命名'))
    for k,patch in list(result.get('patch',{}).items()):
        if k not in after:
            if choices.get(k,{}).get('*')=='map':
                del result['patch'][k]
            else:
                conflicts.append(dict(object=k,error='基础元素已删除',field='*',scene=patch))
            continue
        for f,v in list(patch.items()):
            a,b=before.get(k,{}).get(f),after[k].get(f)
            if a==b:
                continue
            decision=choices.get(k,{}).get(f)
            if decision=='map' or v==b:
                del patch[f]
            elif decision!='scene':
                conflicts.append(dict(object=k,error='地图与场景同时修改',field=f,old=a,scene=v,map=b))
        if not patch:
            del result['patch'][k]
    if not conflicts:
        conflicts=inspect(after,result,new.references)['issues']
    return result,conflicts


def saved(db,i):
    row=db.execute('SELECT revision,bundle,body FROM business_scenes WHERE scene=?',(i,)).fetchone()
    return (row[0],row[1],json.loads(row[2])) if row else (0,None,{})


def write(db,i,revision,bundle,draft):
    db.execute('INSERT OR REPLACE INTO business_scenes VALUES(?,?,?,?)',(i,revision+1,bundle,canonical(draft)))


def describe(db,i,site,draft=None,actors=None):
    revision,expected,previous=saved(db,i)
    if expected and expected!=site.bundle.identity:
        raise ValueError('业务配置的地图版本不一致，请先检查场景引用')
    source=getattr(site,'source',None)
    base=source.supplement.get('elements',{}) if source else {}
    value=previous if draft is None else draft
    info=inspect(base,value,source.references if source else None,
                 {a['id'] for a in actors} if actors is not None else None)
    return dict(revision=revision,bundle=site.bundle.identity,base=base,draft=value,**info)


def request(store,city,body,read_actors=None):
    i=body['scene_id']
    if type(i) is not int or i<=0:
        raise ValueError('请先保存场景')
    with store.transaction(editor=True) as db:
        row=db.execute('SELECT map FROM editor.scenes WHERE id=?',(i,)).fetchone()
        if not row:
            raise ValueError('场景已不存在')
        if row[0].startswith('site_') and matches_id(row[0][5:-5]):
            site=SiteMap.load(store.state,row[0][5:-5])
        elif row[0]=='sim_map_downtown_001.xodr':
            site=city
        else:
            raise ValueError('不支持该场景地图')
        op=body['action']
        actors=read_actors(i,site) if read_actors else None
        result=describe(db,i,site,body['draft'] if op!='elements' else None,actors)
        if op=='elements':
            result['actors']=actors or []
            if hasattr(site,'source'):
                result['paths']={k:sampled(ref) for k,ref in site.source.references.items()}
            else:
                result['paths']={f['properties']['id']:f['geometry']['coordinates']
                                 for f in json.loads(site.bundle.effective_path.read_bytes())['features']
                                 if f['geometry']['type']=='LineString'}
            return result
        if body['revision']!=result['revision'] or body['bundle']!=result['bundle']:
            raise ValueError('地图或场景已更新，请重新打开')
        if op=='save_elements':
            write(db,i,result['revision'],result['bundle'],result['draft'])
            result['revision']+=1
        return result


class InvalidDraft(ValueError):
    def __init__(self, info):
        self.info = info
        super().__init__('业务草稿未通过检查：'+'，'.join(e['object']+' '+e['error'] for e in info['issues']))


def freeze(store,i,site,actors=()):
    with store.transaction() as db:
        info=describe(db,i,site,actors=actors)
    if info['issues']:
        raise InvalidDraft(info)
    if not info['elements'] and not info['draft']:
        return {}
    from adapter.editable_world import engine
    engine(dict(events=info['draft'].get('events',{}),elements=info['elements']))
    return dict(business=info,business_sha256=sha(canonical(info)))
