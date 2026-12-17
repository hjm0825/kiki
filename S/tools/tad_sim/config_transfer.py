"""Stage versioned editor inputs within the existing 64 KiB HTTP request limit."""
import base64
import re

from business_map import parse,sha

ROUTES={'/api/v2/maps','/api/v2/scenes','/api/v2/modules'}


def transfer(store,route,body,method):
    if route not in ROUTES or body.get('action') not in ('config_part','config_apply'):
        return method(body)
    ident=body['upload']
    if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):
        raise ValueError('配置上传编号无效')
    revision=body.get('revision')
    if revision is not None and (type(revision) is not int or revision<0):
        raise ValueError('配置修订无效')
    scope=f'{route}/{revision}/{ident}'
    with store.transaction() as db:
        if body['action']=='config_part':
            index=body['part']
            if type(index) is not int or not 0<=index<2**31:
                raise ValueError('配置分段编号无效')
            data=base64.b64decode(body['data'],validate=True)
            if not 0<len(data)<=42000 or sha(data)!=body['sha256']:
                raise ValueError('配置分段内容不符')
            old=db.execute('SELECT data FROM parts WHERE upload=? AND part=?',(scope,index)).fetchone()
            if old and old[0]!=data:
                raise ValueError('同编号配置分段不一致')
            if not old:
                db.execute('INSERT INTO parts VALUES(?,?,?)',(scope,index,data))
            return dict(part=index,received=len(data))
        parts=db.execute('SELECT part,data FROM parts WHERE upload=? ORDER BY part',(scope,)).fetchall()
        if (type(body['count']) is not int or not parts or len(parts)!=body['count'] or
                any(i!=seq for seq,(i,_) in enumerate(parts))):
            raise ValueError('配置存在缺块')
        raw=b''.join(data for _,data in parts)
        if sha(raw)!=body['sha256']:
            raise ValueError('配置整体摘要不符')
        value=parse(raw)
        if not isinstance(value,dict) or value.get('revision')!=revision:
            raise ValueError('配置修订不一致')
    # The original operation still checks its own revision and publishes atomically.
    # Never hold the staging writer lock during the service call.
    reply=method(value)
    with store.transaction() as db:
        db.execute('DELETE FROM parts WHERE upload=?',(scope,))
    return reply
