import base64
import json
from pathlib import Path
import sqlite3

import pytest

from business_map import canonical,sha
from config_transfer import transfer
from editor_scenes import EditorScenes
from map_store import MapStore


def test_interrupted_and_missing_config(tmp_path):
    store=MapStore(tmp_path)
    route='/api/v2/scenes'
    last=[]
    raw=canonical(dict(action='save_elements',revision=7,draft={'notes':'中文'*18000}))
    assert len(raw)>65536
    parts=[raw[i:i+42000] for i in range(0,len(raw),42000)]
    def send(data,apply=last.append):
        return transfer(store,route,dict(data,revision=7,upload='a'*32),apply)
    final=dict(action='config_apply',count=len(parts),sha256=sha(raw))
    def push(i,part):
        data=base64.b64encode(part).decode()
        msg=dict(action='config_part',part=i,data=data,sha256=sha(part))
        assert len(canonical(msg))<65000
        assert send(msg)==dict(part=i,received=len(part))
    push(0,parts[0])
    push(0,parts[0])
    with pytest.raises(ValueError,match='不一致'):
        push(0,b'wrong')
    push(2,parts[2])
    with pytest.raises(ValueError,match='缺块'):
        send(final)
    push(1,parts[1])
    with pytest.raises(ValueError,match='摘要'):
        send(dict(final,sha256='1'*64))
    def fail(_):
        raise InterruptedError()
    with pytest.raises(InterruptedError):
        send(final,fail)
    assert not last
    send(final)
    assert last==[json.loads(raw)]
    with pytest.raises(ValueError,match='缺块'):
        send(final)


def test_large_control_post_respects_wire_limit(tmp_path):
    from control import Control,Handler
    from io import BytesIO
    from types import SimpleNamespace
    from unittest.mock import Mock
    service=Mock(spec=Control)
    service.modules=Mock()
    service.map_store=MapStore(tmp_path)
    service.scene_config.return_value={'revision':2}
    def post(data):
        handler=Handler.__new__(Handler)
        handler.server=SimpleNamespace(control=service)
        handler.path='/api/v2/scenes'
        handler.reply=Mock()
        raw=canonical(data)
        handler.rfile=BytesIO(raw)
        handler.headers=handler.MessageClass()
        handler.headers['Content-Length']=str(len(raw))
        handler.headers['Content-Type']='application/json'
        handler.do_POST()
        return handler.reply.call_args.args
    body=dict(action='save_elements',scene_id=9,revision=1,draft={'text':'路'*25000})
    assert post(body)[0]==400
    raw=canonical(body)
    for n,part in enumerate([raw[:42000],raw[42000:]]):
        assert post(dict(action='config_part',upload='a'*32,revision=1,part=n,
                         data=base64.b64encode(part).decode(),sha256=sha(part)))[0]==200
    service.scene_config.assert_not_called()
    assert post(dict(action='config_apply',upload='a'*32,revision=1,count=2,sha256=sha(raw)))==(200,{'revision':2})
    service.scene_config.assert_called_once_with(body)


def test_combined_snapshot_identity(tmp_path,monkeypatch):
    user=tmp_path/'desktop/userdata'
    root=user/'data/scenario'
    folder=root/'scene'
    folder.mkdir(parents=True)
    (root/'hadmap').mkdir()
    (root/'hadmap'/'same.xodr').write_bytes(b'<OpenDRIVE/>')
    scene=folder/'test.sim'
    scene.write_text('<simulation><mapfile>../hadmap/same.xodr</mapfile><traffic>cars.xml</traffic>'
                     '<environment>rain.xml</environment></simulation>')
    (folder/'cars.xml').write_text('<traffic/>')
    env=folder/'rain.xml'
    env.write_text('<rain>'+' '*90000+'</rain>')
    index=user/'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.execute('CREATE TABLE scenes(id INTEGER,name,path,type)')
        db.execute('INSERT INTO scenes VALUES(1,"test",?,"sim")',(str(scene),))
    temp=EditorScenes(user,tmp_path/'inputs')
    archive=EditorScenes(user,tmp_path/'saved')
    native=temp.capture(1)
    binding=dict(scene_id=1,revision=7)
    a=dict(scene_id=1,scene_digest=native.digest,business={'distance':3})
    b=dict(a,business={'distance':5})
    first=archive.seal(native,a,binding)
    assert first.digest==archive.seal(temp.capture(1),a,binding).digest
    rename=Path.rename
    def stop(p,dest):
        if p.name=='revision':
            raise InterruptedError()
        return rename(p,dest)
    with monkeypatch.context() as m:
        m.setattr(Path,'rename',stop)
        with pytest.raises(InterruptedError):
            archive.seal(native,b,binding)
    assert list(archive.archive.iterdir())==[first.root]
    second=archive.seal(native,b,binding)
    assert first.digest!=second.digest
    assert archive.seal(native,b,dict(binding,revision=8)).digest!=second.digest
    env.write_text('<changed/>')
    assert temp.capture(1).digest!=native.digest
    assert EditorScenes(user,archive.archive).restore(first.digest).configuration['snapshot']==a
    (second.root/'scene/rain.xml').write_text('<edited/>')
    with pytest.raises(ValueError,match='资源已改变'):
        archive.restore(second.digest)
    (first.root/'revision.json').write_text('{}')
    with pytest.raises(ValueError,match='清单已改变'):
        archive.restore(first.digest)
