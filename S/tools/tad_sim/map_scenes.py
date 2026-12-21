"""Pin business scenes to immutable exports and journal the native named SIM entry."""
from copy import deepcopy
import os
import json
import math
from pathlib import Path
import re
import uuid
from xml.etree import ElementTree as ET

import yaml
from business_map import canonical,sha
from ego_geometry import expected,scene_geometry
from map_positions import position,relocate
from native_scene import native_pose,grid_yaw,lonlat
from site_map import SiteMap


def scene_path(state):
    return Path(state)/'desktop/userdata'


def attach(db,state):
    index=scene_path(state)/'sys/scenario/simu_scene.sqlite'
    if not index.is_file():
        raise ValueError('请先启动场景编辑器')
    db.execute('ATTACH DATABASE ? AS editor',(str(index),))
    config=state/'ego-config.sqlite'
    if config.is_file():
        db.execute('ATTACH DATABASE ? AS ego',(str(config),))


def barrier_config(db,i):
    if 'ego' in {row[1] for row in db.execute('PRAGMA database_list')}:
        row=db.execute('SELECT rev,value FROM ego.configs WHERE k=?',(f'{i}/Ego_001',)).fetchone()
        if row:
            return row[0],json.loads(row[1])
    return 0,{}


def sync_barriers(db,i,objects):
    revision,config=barrier_config(db,i)
    changed=False
    for event in config.get('barriers',[]):
        command=event['command']
        if command['op']=='remove':
            continue
        item=objects['event/'+event['event']]
        pose=dict(zip(('x','y','yaw'),item['pose']))
        if any(command[k]!=v for k,v in pose.items()):
            command.update(pose)
            changed=True
    if changed:
        db.execute('UPDATE ego.configs SET rev=?,value=? WHERE k=?',
                   (revision+1,canonical(config).decode(),f'{i}/Ego_001'))


def digest(paths):
    return sha(canonical([sha(path.read_bytes()) for path in paths]))


def versions(rows):
    return {r['revision']:r for r in rows if r['bundle_id']}


def references(db,ident,rows):
    pinned={i:json.loads(body) for i,body in db.execute('SELECT id,body FROM scene_maps WHERE map_id=?',(ident,))}
    by_name={'site_'+r['bundle_id']+'.xodr':r for r in reversed(rows) if r['bundle_id']}
    result=[]
    for i,name,source,native in db.execute('SELECT id,name,path,map FROM editor.scenes ORDER BY id'):
        ref=pinned.get(i)
        if ref:
            from business_elements import saved
            ref['business_revision']=saved(db,i)[0]
            revision,config=barrier_config(db,i)
            existing=ref['objects']
            objects={k:v for k,v in existing.items() if not k.startswith('event/')}
            for event in config.get('barriers',[]):
                command=event['command']
                if command['op']=='remove':
                    continue
                key='event/'+event['event']
                pose=[command[k] for k in ('x','y','yaw')]
                obj=existing.get(key,{})
                objects[key]=obj if obj.get('pose')==pose else dict(kind='barrier',mode='road',pose=pose)
            ref.update(objects=objects,ego_revision=revision if config.get('barriers') else 0)
            result.append(dict(ref,scene_id=i,name=name))
        elif native in by_name:
            result.append(dict(scene_id=i,name=name,map_revision=by_name[native]['revision'],revision=0,
                               objects={},error='原生独立场景，尚未指定对象定位'))
    return result


def recover(store,db):
    """Resolve staged SIM changes from the committed reference after a writer exit."""
    journal=store.root/'pending-scenes'
    if not journal.exists():
        return
    for entry in journal.glob('*.json'):
        item=json.loads(entry.read_bytes())
        row=db.execute('SELECT body FROM scene_maps WHERE id=?',(item['id'],)).fetchone()
        path=scene_path(store.state)/'data/scenario/scene'/item['name']
        if path.parent!=scene_path(store.state)/'data/scenario/scene' or path.is_symlink():
            raise ValueError('恢复路径异常')
        committed=row and json.loads(row[0])['native_digest']==item['digest']
        desired=item['next'] if committed else item['old']
        actual=sha(path.read_bytes()) if path.exists() else None
        if actual!=desired:
            if actual not in (item['old'],item['next']):
                raise ValueError('恢复期间发现原生场景外部改写，保留现场')
            if desired:
                raw=(store.root/'native-revisions'/desired).read_bytes()
                if sha(raw)!=desired:
                    raise ValueError('待恢复的原生场景摘要失配')
                pending=path.with_suffix('.'+uuid.uuid4().hex+'.pending')
                pending.write_bytes(raw)
                pending.replace(path)
            else:
                path.unlink()
        entry.unlink()


def activate(store,i,name,source,pending,ref,previous):
    folder=scene_path(store.state)/'data/scenario/scene'
    target=folder/(name+'.sim')
    if (target.parent!=folder or target.is_symlink() or
            (source is not None and (target!=source or external_change(store,source,previous)))):
        raise ValueError('场景入口已变化，请重新加载')
    if source is None and target.exists():
        raise ValueError('该场景文件已存在')
    versions=store.root/'native-revisions'
    journal=store.root/'pending-scenes'
    for directory in (versions,journal):
        directory.mkdir(exist_ok=True)

    def preserve(path):
        raw=path.read_bytes()
        key=sha(raw)
        if not (versions/key).exists():
            temp=versions/uuid.uuid4().hex
            temp.write_bytes(raw)
            temp.replace(versions/key)
        if sha((versions/key).read_bytes())!=key:
            raise ValueError('场景版本摘要异常')
        return key

    intent=dict(id=i,name=target.name,old=preserve(source) if source else None,
                next=preserve(pending),digest=ref['native_digest'])
    temp=journal/(str(i)+'.tmp')
    temp.write_bytes(canonical(intent))
    temp.replace(journal/(str(i)+'.json'))
    if source:
        if external_change(store,source,previous):
            raise ValueError('原生场景更新期间已被更改')
        pending.replace(target)
    else:
        os.link(pending,target)
        pending.unlink()
    return target


def scene_files(store,site,name,objects,source=None):
    """Write a new private SIM and traffic pair. No old indexed file is overwritten."""
    folder=scene_path(store.state)/'data/scenario/scene'
    filename='s_'+uuid.uuid4().hex
    sim=folder/(filename+'.pending')
    traffic=folder/(filename+'_traffic.xml')
    doc,roads=scene_documents(site,name,objects,traffic.name,source)
    for path,data in [(sim,doc),(traffic,roads)]:
        with path.open('xb') as out:
            data.write(out,encoding='utf-8',xml_declaration=True)
    return sim,traffic


def scene_documents(site,name,objects,traffic_name,source=None):
    template=Path(__file__).parent/'desktop/scenes'
    doc=ET.parse(source or template/'路口转弯.sim')
    roads=ET.parse((source.parent if source else template)/doc.findtext('traffic'))
    pts=[objects['start']]+sorted([o for o in objects.values() if o['kind']=='waypoint'],
                                  key=lambda o:o['order'])+[objects['goal']]
    coords=[native_pose(site,*o['pose']) for o in pts]
    geo=[f'{lon},{lat},0' for lon,lat,_ in coords]
    if doc.find('info') is None:
        ET.SubElement(doc.getroot(),'info')
    doc.find('info').text=name
    doc.find('traffic').text=traffic_name
    doc.find('mapfile').text='../hadmap/'+site.name
    lon,lat=site.wgs84(0.,0.)
    doc.find('mapfile').attrib.update(lon=str(lon),lat=str(lat),alt='0',unrealLevelIndex='0')
    for route in doc.findall('.//route'):
        route.attrib.update(start=geo[0],end=geo[-1])
    for angle in doc.findall('.//theta'):
        angle.text=str(coords[0][2])
    for path in doc.findall('.//InputPath'):
        path.set('points',';'.join(geo))
    route=roads.find("routes/route[@id='0']")
    if route is not None:
        route.attrib.update(start=geo[0],end=geo[-1])
    spec=yaml.safe_load((Path(__file__).resolve().parents[2]/'vehicle/t100.yaml').read_text())
    scene_geometry(doc,expected(spec),fix=True)
    return doc,roads


def persist(store,db,ident,row,name,objects,previous=None):
    site=SiteMap.load(store.state,row['bundle_id'])
    source=None
    if previous:
        source=Path(db.execute('SELECT path FROM editor.scenes WHERE id=?',(previous['scene_id'],)).fetchone()[0])
        if external_change(store,source,previous):
            raise ValueError('原生场景已改写，请重新核对后再更新')
    sim,traffic=scene_files(store,site,name,objects,source)
    if previous:
        i=previous['scene_id']
        sync_barriers(db,i,objects)
        db.execute('UPDATE editor.scenes SET path=?,map=? WHERE id=?',(str(sim),site.name,i))
    else:
        if db.execute('SELECT 1 FROM editor.scenes WHERE name=?',(name,)).fetchone():
            raise ValueError('已有同名场景')
        i=db.execute("INSERT INTO editor.scenes(name,map,path,info,label,sets,content,type,traffictype) "
                     "VALUES(?,?,?,?,'',',1,','','sim','')",(name,site.name,str(sim),name)).lastrowid
        db.execute("UPDATE editor.scenesets SET content=rtrim(coalesce(content,','),',')||','||?||',' WHERE id=1",(i,))
    data=dict(map_revision=row['revision'],bundle_id=row['bundle_id'],objects=objects,
              revision=previous['revision']+1 if previous else 1,native_digest=digest([sim,traffic]))
    target=activate(store,i,name,source,sim,data,previous)
    db.execute('UPDATE editor.scenes SET path=? WHERE id=?',(str(target),i))
    db.execute('INSERT OR REPLACE INTO scene_maps VALUES(?,?,?)',(i,ident,canonical(data)))
    return dict(data,scene_id=i,name=name)


def external_change(store,source,ref):
    folder=scene_path(store.state)/'data/scenario/scene'
    if source.resolve().parent!=folder.resolve() or not source.is_file():
        return True
    traffic=source.parent/ET.parse(source).findtext('traffic')
    return (traffic.resolve().parent!=folder.resolve() or not traffic.is_file()
            or digest([source,traffic])!=ref['native_digest'])


def after_save(store,editor,i):
    """Refresh native-authored task positions only after a confirmed editor save."""
    _,source,root=editor._row(i)
    doc=ET.parse(source)
    native=(doc.findtext('mapfile') or '').strip()
    if not Path(native).name.startswith('site_'):
        return
    path=(source.parent/native).resolve()
    if not path.is_relative_to(root):
        raise ValueError('地图文件不在原生场景目录内')
    site=SiteMap.for_scene(store.state,path)
    traffic=(source.parent/doc.findtext('traffic')).resolve()
    if traffic.parent!=source.parent:
        raise ValueError('交通文件不在当前场景目录')
    ego=doc.find('planner/egolist/egoinfo')
    route=ego.find('route')
    start=lonlat(route.get('start'))
    yaw=grid_yaw(site,*start,float(ego.findtext('theta','0')))
    poses=dict(start=[*site.xy(*start),yaw],goal=[*site.xy(*lonlat(route.get('end'))),None])
    points=ego.find('InputPath')
    if points is not None:
        for n,point in enumerate(points.get('points','').split(';')[1:-1]):
            poses['waypoint_'+str(n)]=[*site.xy(*lonlat(point)),None]
    with store.transaction() as db:
        pinned=db.execute('SELECT map_id,body FROM scene_maps WHERE id=?',(i,)).fetchone()
        if pinned:
            ident,raw=pinned
            ref=json.loads(raw)
            if site.bundle.identity!=ref['bundle_id']:
                raise ValueError('原生保存改变了地图，请核对版本')
        else:
            matches=db.execute('SELECT id,max(revision) FROM versions WHERE bundle=? GROUP BY id',
                               (site.bundle.identity,)).fetchall()
            if len(matches)!=1:
                return
            ident,revision=matches[0]
            ref=dict(map_revision=revision,bundle_id=site.bundle.identity,revision=0,objects={})
        updated={k:v for k,v in ref['objects'].items() if v['kind'] not in ('start','goal','waypoint')}
        errors=[]
        for key,pose in poses.items():
            prev=ref['objects'].get(key)
            if (prev and math.dist(prev['pose'][:2],pose[:2])<1e-5 and
                    (pose[2] is None or abs(math.remainder(pose[2]-prev['pose'][2],math.tau))<1e-6)):
                updated[key]=prev
                continue
            try:
                if pose[2] is None:
                    pose[2]=site.road_pose(*pose[:2])[2]
                item=dict(kind=key,pose=pose,mode=prev['mode'] if prev else 'road')
                if key.startswith('waypoint_'):
                    item.update(kind='waypoint',order=int(key.split('_')[1]))
                updated[key]=position(site.source,item)
            except ValueError as error:
                errors.append(key+' '+str(error))
        doc_traffic=ET.parse(traffic)
        for tag in ('vehicles/vehicle','pedestrians/pedestrian','obstacles/obstacle'):
            for actor in doc_traffic.findall(tag):
                errors.append(tag+' '+actor.get('id','?')+' 的原生车道和路线需要重新匹配')
        ref.update(native_digest=digest([source,traffic]),revision=ref['revision']+1,objects=updated)
        if errors:
            ref['error']='，'.join(errors)
        else:
            ref.pop('error',None)
        db.execute('INSERT OR REPLACE INTO scene_maps VALUES(?,?,?)',(i,ident,canonical(ref)))


def check_start(store,target,objects,name=None):
    from start_area import assess
    site=SiteMap.load(store.state,target['bundle_id'])
    vehicle=yaml.safe_load((Path(__file__).resolve().parents[2]/'vehicle/t100.yaml').read_text())
    if name and 'static' in site.audit['issues']:
        from first_cases import creation_site
        site=creation_site(site,name,objects)
        if name.startswith(('正式S01-','正式S02-')):
            import formal_scene
            from formal import approved
            rows,candidates,_,_=approved(store.state)
            row=next((r for r in rows if formal_scene.name(r)==name),None)
            if row and formal_scene.digest(row) in candidates and set(objects)=={'start','goal'} and all(
                    objects[k]['pose']==v['pose'] and objects[k].get('anchor',{}).get('road')==v['road']
                    for k,v in formal_scene.positions(row).items()):
                site=formal_scene.geometry(site,row)
        if name.startswith(('试跑S01-','试跑S02-')) and (store.state/'pilot-source.gz').is_file():
            # 创建阶段只检查起点轮廓。发车另查具体条件、活动批次和七项依据。
            import pilot
            row=next((r for r in pilot.selected(store.state/'pilot-source.gz') if pilot.name(r)==name),None)
            if row and set(objects)=={'start','goal'} and all(
                    objects[k]['pose']==v['pose'] for k,v in pilot.positions(row).items()):
                site=pilot.geometry(site,row)
    assess(site,objects['start']['pose'],vehicle['envelope_m'])


def scene_request(store,db,body,ident,rows):
    op=body['action']
    published=versions(rows)
    current=references(db,ident,rows)
    if op=='references':
        return dict(scenes=current,published=list(published))
    if not published:
        raise ValueError('请先发布可用地图')
    target=published.get(body.get('target',max(published)))
    if not target:
        raise ValueError('目标地图尚未发布')
    new=store.model(target)
    if op=='new_scene':
        name=body['name']
        if not isinstance(name,str) or not re.fullmatch(r'[^\W_][\w+().-]{0,79}',name):
            raise ValueError('场景名称不合规')
        objects=body['objects']
        if objects['start']['kind']!='start' or objects['goal']['kind']!='goal':
            raise ValueError('请设置主车起终点')
        objects,conflicts=relocate(new,new,objects)
        if conflicts:
            raise ValueError(json.dumps(conflicts,ensure_ascii=False))
        check_start(store,target,objects,name)
        created=persist(store,db,ident,target,name,objects)
        if body.get('zone'):
            from view_zones import request
            request(store,db,dict(scene_id=created['scene_id'],scope='map/'+ident,
                                  op='assign',id=body['zone'],revision=body['zone_revision']))
        return created
    requested=body['scenes']
    if not isinstance(requested,list) or not requested:
        raise ValueError('请选择需要更新的场景')
    selected={r['scene_id']:r for r in current}
    proposals=[]
    for request in requested:
        i=request['scene_id']
        ref=selected.pop(i,None)
        if (not ref or ref.get('error') or type(request['revision']) is not int
                or ref.get('ego_revision',0)!=request.get('ego_revision',0)
                or request['revision']!=ref['revision']):
            raise ValueError('场景重复、未绑定或修订过期')
        old=store.model(published[ref['map_revision']])
        objects=deepcopy(ref['objects'])
        for key,patch in request.get('positions',{}).items():
            if not isinstance(patch,dict) or patch.keys()-{'mode','anchor','road','pose'}:
                raise ValueError('定位修改字段有误')
            item=objects[key]
            item.pop('anchor',None)
            item.update(patch)
        result,errors=relocate(old,new,objects)
        if 'start' in result:
            try:
                check_start(store,target,result)
            except ValueError as exc:
                errors.append(dict(object='start',error=str(exc)))
        from business_elements import saved,rebase
        revision,bundle,draft=saved(db,i)
        if revision!=request.get('business_revision',0) or bundle and bundle!=ref['bundle_id']:
            raise ValueError('业务属性或地图已更新，请重开后再试')
        updated_draft,issues=rebase(old,new,draft,request.get('resolutions',{}))
        errors.extend(issues)
        source=Path(db.execute('SELECT path FROM editor.scenes WHERE id=?',(i,)).fetchone()[0])
        if external_change(store,source,ref):
            errors.append(dict(object=ref['name'],error='原生文件已改写，不能覆盖'))
        proposals.append(dict(scene=ref,objects=result,conflicts=errors,draft=updated_draft))
    if op=='preview_upgrade' or any(p['conflicts'] for p in proposals):
        return dict(applied=False,target=target['revision'],proposals=proposals)
    updated=[persist(store,db,ident,target,p['scene']['name'],p['objects'],p['scene']) for p in proposals]
    from business_elements import write
    for p in proposals:
        if p['scene']['business_revision']:
            write(db,p['scene']['scene_id'],p['scene']['business_revision'],target['bundle_id'],p['draft'])
    return dict(applied=True,target=target['revision'],scenes=updated)
