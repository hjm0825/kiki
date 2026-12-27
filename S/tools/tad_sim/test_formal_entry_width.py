from types import SimpleNamespace as Obj

import pytest

from formal_entry_width import first_width,progress


def frame(width):
    cells = [Obj(occupied=True,unknown=False,has_world_position=True,dynamic=False,
                 x=199.51,y=370+sign*(width/2+.025)) for sign in (-1,1)]
    grid = Obj(occupied_cells=cells,resolution=.05,occupied_regions=[],obstacle_map_valid=True)
    info = Obj(entry_center_valid=True,entry_center_x=199.5,entry_center_y=370.,
               geometry_required_width=1.53,vehicle_required_width=1.53,available_width=width-.35,
               geometry_passable=False,passable=False,need_stop=True,entry_path_ready=False,
               entry_observation_frames=1)
    return Obj(scene_recognition=Obj(narrow_passage_info=info),obstacle_map_context=grid)


def test_grid_center_is_not_face():
    msg = frame(1.8)
    shape = dict(left=.72,right=.71)
    data = first_width(msg,1.8,shape,.2)
    assert data['margin_m']==pytest.approx(-.08)
    assert data['center_span_m']==pytest.approx(1.85)
    with pytest.raises(ValueError,match='可用'):
        first_width(msg,1.8,shape,.175)
    msg.obstacle_map_context.occupied_regions = [1]
    with pytest.raises(ValueError,match='不适用'):
        first_width(msg,1.8,shape,.2)


def test_contact_and_unresolved_take_precedence():
    p = dict(final=dict(ms=1500,front_to_entry_m=2),count=31,marks={},stops=[],
             violations={},unresolved=[])
    assert progress(p)=='未确认整车驶出'
    p['stops'].append(dict(first=dict(ms=500),confirmed=dict(ms=1500),last=dict(ms=1500)))
    assert progress(p)=='末段停在入口前'
    p['marks']['entry'] = dict(ms=200)
    assert progress(p)=='未确认整车驶出'
    p['marks'].update(exit=dict(ms=400),cleared=dict(ms=500,rear_to_exit_m=-.01))
    assert progress(p)=='整车驶出'
    assert progress(dict(p,unresolved=[1]))=='扫掠待核'
    assert progress(dict(p,violations=dict(boundary=1)))=='扫掠违规或碰撞'
