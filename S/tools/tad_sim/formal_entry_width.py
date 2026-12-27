"""Q21.1 居中短门洞。核对第一条入口消息中的物理几何、栅格、可用与要求宽度。"""
from math import isclose,isfinite

from formal import require


def close(a,b):
    return isclose(a,b,abs_tol=1e-5,rel_tol=0)


def first_width(msg,width,shape,buffer):
    n = msg.scene_recognition.narrow_passage_info
    m = msg.obstacle_map_context
    require(n.entry_center_valid and close(n.entry_center_x,199.5) and close(n.entry_center_y,370.)
            and m.obstacle_map_valid and not m.occupied_regions and close(m.resolution,.05)
            and isfinite(buffer) and buffer>=0,'入口或栅格证据不适用')
    points = []
    for c in m.occupied_cells:
        require(c.has_world_position and c.occupied and not c.unknown and not c.dynamic
                and isfinite(c.x) and isfinite(c.y) and 199.45<=c.x<=200.55 and 366.95<=c.y<=373.05,
                '无效或无关占用栅格')
        points.append(c.y-370.)
    left = min((y for y in points if y>0),default=0.)
    right = min((-y for y in points if y<0),default=0.)
    require(all(close(y,width/2+m.resolution/2) for y in (left,right)),'内缘栅格中心偏移')
    available = left+right-2*buffer
    vehicle = shape['left']+shape['right']
    required = vehicle+2*.05
    require(close(available,n.available_width) and close(required,n.vehicle_required_width)
            and close(required,n.geometry_required_width),'可用或要求宽度不同')
    return dict(physical_m=width,cell_m=m.resolution,cells=len(points),nearest_center_m=[left,right],
                center_span_m=left+right,per_side_buffer_m=buffer,recomputed_m=available,
                reported_m=n.available_width,body_m=vehicle,required_m=n.vehicle_required_width,
                margin_m=n.available_width-n.vehicle_required_width,geometry_passable=n.geometry_passable,
                passable=n.passable,need_stop=n.need_stop,entry_ready=n.entry_path_ready,
                frames_seen=n.entry_observation_frames)


def progress(p):
    marks = p['marks']
    require(p['final']['ms']==(p['count']-1)*50,'末帧时间')
    stop = next((s for s in p['stops'] if s['last']['ms']==p['final']['ms'] and 'resumed' not in s),None)
    if p['violations']:
        return '扫掠违规或碰撞'
    if p['unresolved']:
        return '扫掠待核'
    if 'cleared' in marks:
        require(marks['entry']['ms']<=marks['exit']['ms']<marks['cleared']['ms']
                and marks['cleared']['rear_to_exit_m']<0,'通过次序或车尾位置')
        return '整车驶出'
    if stop and 'entry' not in marks and p['final']['front_to_entry_m']>0:
        require(stop['first']['ms']+1000==stop['confirmed']['ms']<=p['final']['ms'],'连续低速不足')
        return '末段停在入口前'
    return '未确认整车驶出'
