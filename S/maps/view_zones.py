"""View-only overlays. Keep scene membership and map-wide ordering out of the road hash."""
import json
from pathlib import Path

from business_map import canonical, number
from site_map import SiteMap


def bounds(values):
    if (not isinstance(values,list) or len(values)!=4 or not all(map(number,values))
            or not -180<=values[0]<values[2]<=180 or not -90<=values[1]<values[3]<=90):
        raise ValueError('请框选有效地图范围')
    return values


def presets(store,native):
    if not native.startswith('site_'):
        return []
    site=SiteMap.load(store.state,native[5:-5])
    yard=site.source.document.get('s_yard',{})
    if not isinstance(yard,dict) or yard.get('generator')!='yard-v1':
        return []
    result=[]
    for i,z in enumerate(yard['zones'],1):
        x,y,u,v=z['bounds']
        corners=[site.wgs84(a,b) for a in (x,u) for b in (y,v)]
        lons,lats=zip(*corners)
        area=bounds([min(lons),min(lats),max(lons),max(lats)])
        result.append(dict(id='yard_'+str(i),name=str(z['name']),bounds=area))
    return result


def context(db,body):
    i=body.get('scene_id')
    if i is not None:
        if type(i) is not int or i<=0:
            raise ValueError('请先保存场景')
        row=db.execute('SELECT map,map_id FROM editor.scenes s LEFT JOIN scene_maps m ON s.id=m.id '
                       'WHERE s.id=?',(i,)).fetchone()
        if not row or not row[0]:
            raise ValueError('未找到场景地图')
        native,ident=Path(row[0]).name,row[1]
        if ident and db.execute('SELECT 1 FROM versions WHERE id=? AND bundle=?',
                                (ident,native[5:-5])).fetchone():
            return 'map/'+ident,native
        return 'native/'+native,native
    if body.get('map_id'):
        ident=body['map_id']
        row=db.execute('SELECT bundle FROM versions WHERE id=? AND bundle IS NOT NULL '
                       'ORDER BY revision DESC LIMIT 1',(ident,)).fetchone()
        if not row:
            raise ValueError('请先发布地图')
        return 'map/'+ident,'site_'+row[0]+'.xodr'
    raise ValueError('请选择场景或已发布地图')


def request(store,db,body):
    scope,native=context(db,body)
    scene=body.get('scene_id')
    saved=db.execute('SELECT revision,body FROM view_zones WHERE scope=?',(scope,)).fetchone()
    rev,rows=(saved[0],json.loads(saved[1])) if saved else (0,presets(store,native))
    ids=[z['id'] for z in rows]
    linked=dict(db.execute('SELECT v.scene,v.zone FROM view_members v JOIN editor.scenes s ON s.id=v.scene '
                           'LEFT JOIN scene_maps m ON m.id=s.id WHERE v.scope=? AND '
                           '((? LIKE "map/%" AND m.map_id=substr(?,5)) OR '
                           '(? LIKE "native/%" AND s.map=?))',(scope,scope,scope,scope,native)))
    op=body.get('op','read')
    if op!='read':
        if scope!=body.get('scope') or body.get('revision')!=rev:
            raise ValueError('地图或测试区已更新，请重开后再试')
        key=body.get('id')
        if op=='create':
            key='custom_'+str(rev+1)
            ids.append(key)
            rows.append(dict(id=key))
        elif key not in ids and not (op=='assign' and key==''):
            raise ValueError('测试区已不存在')
        if op in ('create','edit'):
            name=body['name']
            if (not isinstance(name,str) or not 1<=len(name.strip())<=48 or name.strip()=='全景'
                    or any(z.get('name')==name.strip() and z['id']!=key for z in rows)):
                raise ValueError('测试区名称为空、重复或过长')
            rows[ids.index(key)].update(name=name.strip(),bounds=bounds(body['bounds']))
        elif op=='move':
            target=body['index']
            if type(target) is not int or not 0<=target<len(rows):
                raise ValueError('无效的排序位置')
            rows.insert(target,rows.pop(ids.index(key)))
        elif op=='delete':
            refs=[i for i,v in linked.items() if v==key]
            dest=body.get('transfer','')
            if (refs and ('transfer' not in body or len(refs)!=body.get('count'))
                    or dest==key or dest not in ['',*ids]):
                raise ValueError(f'关联 {len(refs)} 个场景，请核对并选择转移目标')
            rows.pop(ids.index(key))
            linked.update(dict.fromkeys(refs,dest))
            db.executemany('UPDATE view_members SET zone=? WHERE scene=? AND scope=?',
                           [(dest,i,scope) for i in refs])
        elif op=='assign' and scene:
            linked[scene]=key
            db.execute('INSERT OR REPLACE INTO view_members VALUES(?,?,?)',(scene,scope,key))
        else:
            raise ValueError('未知测试区操作')
        rev+=1
        db.execute('INSERT OR REPLACE INTO view_zones VALUES(?,?,?)',(scope,rev,canonical(rows)))
    counts=list(linked.values())
    return dict(scope=scope,native=native,revision=rev,assigned=linked.get(scene,''),
                zones=[dict(z,count=counts.count(z['id'])) for z in rows])
