"""防止把静障双车道的许可和观测套给门洞。"""
import pytest

from formal_scene_readback import edge_of,identity
from test_formal_s03_scene import rows,site,prepare

INFO = dict(origin_m=[150.,370.],lateral_m=[-3.,3.],roads=['pilot_straight'],independent_authorization='不适用')
EDGE = dict(id='pilot_straight',width=6.,roadwidth=6.,left=0,right=0,speed=1.5,
            direction=108,obstype=0,start='a',end='b')
GRAPH = dict(edges=[EDGE],nodes=dict(a=[150,370,0],b=[250,370,0]))


@pytest.mark.parametrize('change',[dict(left=1),dict(width=3.),dict(obstype=1),dict(start='b'),
                                  dict(speed=2),dict(direction=0),dict(id='static')])
def test_map_drift(change):
    assert edge_of(GRAPH,INFO)==EDGE
    with pytest.raises(ValueError):
        edge_of(dict(GRAPH,edges=[dict(EDGE,**change)]),INFO)


@pytest.mark.parametrize('change',[dict(independent_authorization='未通过'),dict(lateral_m=[-1.5,4.5]),
                                  dict(strict_stop=True),dict(obstacle_trigger={})])
def test_never_extend_exception(change):
    with pytest.raises(ValueError):
        edge_of(GRAPH,dict(INFO,**change))


def test_strict_static():
    info = dict(origin_m=[130.,330.],lateral_m=[-1.5,4.5],roads=['static'],
                independent_authorization='未通过',strict_stop=True)
    edge = dict(EDGE,id='static',left=1,width=3.)
    graph = dict(edges=[edge],nodes=dict(a=[130,330,0],b=[230,330,0]))
    assert edge_of(graph,info)==edge
    with pytest.raises(ValueError):
        edge_of(graph,dict(info,strict_stop=False))


def test_candidate_identity_requires_consistent_mode(tmp_path,site,rows):
    import formal_s03
    from formal import digest
    row = rows[211]
    scene,snap,binding = prepare(tmp_path,site,row)
    config = formal_s03.validate(snap,binding,row,site=site,scene=scene)
    m = dict(snapshot=snap,binding=binding,mode='formal',formal=config,campaign=dict(cid=digest(row)))
    assert identity(m,row,site=site,scene=scene)==config
    with pytest.raises(ValueError):
        identity(m,row)
    for change in [dict(pilot=config),dict(mode='pilot'),dict(campaign=dict(cid='other')),
                   dict(formal=dict(config,roads=['static']))]:
        with pytest.raises(ValueError):
            identity(dict(m,**change),row,site=site,scene=scene)
