import base64
import math
import uuid
import pytest

from business_map import BusinessMap,canonical,sha
from business_editor import apply,topology,arc
from map_store import MapStore
from test_business_map import road
from site_map import SiteMap


def call(store,action,revision=0,**data):
    return store.request(dict(action=action,request_id=uuid.uuid4().hex,map_id='test',revision=revision,**data))


def load(store,raw):
    response = call(store,'part',upload='file',part=0,data=base64.b64encode(raw).decode(),sha256=sha(raw))
    assert response['received']==len(raw)
    return call(store,'import',upload='file',name='yard',count=1,sha256=sha(raw))


def test_edit_repair_and_reimport(tmp_path):
    store = MapStore(tmp_path)
    raw = canonical(road(lanewidth=4.,leftlanenum=0))
    first = load(store,raw)
    original = store.versions/first['source_id']/'map.json'
    bridge = dict(op='draw',id='bridge',shape='line',start='b',end='c',b=[115,0],width=4.,speed=1.5,direct=108)
    bend = dict(op='draw',id='bend',shape='bezier',start='c',end='d',b=[125,10],width=3.,speed=1.,direct=108,
                controls=[[120,0],[125,5]])
    call(store,'edit',1,changes=[bridge,bend])
    edits = [dict(op='edit',id='road',properties=dict(lanewidth=2.5,maxspeed=.8),
                  simulation=dict(markings=['broken'],material='asphalt')),
             dict(op='edit',id='bend',controls=[[121,0],[125,4]]),
             dict(op='building',id='shed',solid=False,outline=[[1,4],[5,4],[5,8],[1,8]])]
    call(store,'edit',2,changes=edits)
    call(store,'edit',3,changes=[dict(op='drop',id='bridge')])
    assert call(store,'read',4)['topology']['disconnected']
    with pytest.raises(ValueError,match='断路'):
        call(store,'publish',4)
    call(store,'edit',4,changes=[bridge])
    result = call(store,'publish',5)
    published = SiteMap.load(tmp_path,result['bundle_id'])
    exported = call(store,'export',6)
    data = base64.b64decode(exported['data'])
    assert sha(data)==exported['sha256'] and original.read_bytes()==raw
    model = BusinessMap(data,exported['supplement'])
    assert model.identity == published.source.identity
    assert model.references['road']['width']['projected'] == [1.25,1.25]
    assert model.references['road']['maxspeed'] == .8
    assert model.references['road']['markings'] == ['broken']
    assert model.references['bridge']['direction'] == 108
    assert model.references['bend']['points'][1][:2] == [121,0]
    assert model.supplement['buildings'][0]['id'] == 'shed'
    assert topology(model)['components']==[['a','b','c','d']]
    assert published.bundle.effective_path.read_bytes()==data
    with pytest.raises(ValueError,match='已更新'):
        call(store,'edit',1,changes=edits)
    call(store,'revert',6,target=1)
    assert store.model(call(store,'read',7)).raw==raw


def test_move_arc_and_connection():
    graph = BusinessMap(canonical(road()))
    modified = apply(graph,[dict(op='draw',id='semicircle',start='b',end='c',shape='arc',via=[110,10],
                                 b=[100,20],width=3.,direct=108,speed=1.)])
    assert len(modified.edges)==3 and not topology(modified)['disconnected']
    assert modified.references['semicircle']['points'][-1][:2]==pytest.approx([110,10])
    next_map = apply(modified,[dict(op='move_node',id='b',point=[99,1])])
    assert next_map.references['road']['points'][-1]==next_map.references['semicircle']['points'][0]
    assert 's_arc' not in next_map.edges['semicircle']['properties']
    with pytest.raises(ValueError,match='共线'):
        arc([0,0,0],[1,0,0],[2,0,0])


def test_corrupt_upload(tmp_path):
    store=MapStore(tmp_path)
    raw=canonical(road())
    data=base64.b64encode(raw).decode()
    with pytest.raises(ValueError,match='分块'):
        call(store,'part',upload='file',part=0,data=data,sha256='wrong')
    request=dict(action='part',map_id='test',upload='file',part=0,data=data,sha256=sha(raw),revision=0,request_id='same')
    assert store.request(request)==store.request(dict(request,request_id='again'))
    with pytest.raises(ValueError,match='缺块'):
        store.request(dict(request,action='import',map_id='other',count=1,name='other',request_id='other'))
    assert store.request(request)==store.request(request)
    with pytest.raises(ValueError,match='冲突'):
        store.request(dict(request,part=1))
    with pytest.raises(ValueError,match='缺块'):
        call(store,'import',upload='file',count=2,name='yard',sha256=sha(raw))
    with pytest.raises(ValueError,match='整体'):
        call(store,'import',upload='file',count=1,name='yard',sha256='wrong')
    assert call(store,'list')['maps']==[]
    assert call(store,'import',upload='file',count=1,name='yard',sha256=sha(raw))['revision']==1
