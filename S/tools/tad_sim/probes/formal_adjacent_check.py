"""Q22.13–14 前车与邻道车辆同帧真值、导出道路和截面核对。"""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from adapter.editable_world import Owner,Receiver,object_id
from business_elements import inspect
from formal import PLAN,approved,digest,require
from formal_adjacent import model,readback,draft,gaps,detour
from formal_native_inputs import frozen_car
from probes.formal_queue_check import reference
from probes.isolated import ROOT
from site_map import SiteMap


def run(row,vehicle):
    state,data = draft(row,vehicle)
    p = row['params']
    shape = vehicle['envelope_m']
    front,side = [object_id(dict(id=i,kind='vehicle')) for i in (22,24)]
    ids = {front} if state=='空闲' else {front,side}
    info = inspect({},data,actors=set())
    require(len(info['issues'])==1 and not inspect({},data,actors=ids)['issues'],'引用变化')
    program = dict(events=data['events'],elements=info['elements'])
    owner = Owner(row['id'],1,shape,[],[],program=program)
    reader = Receiver(row['id'],1,program=program,shape=shape)
    stopped = int((p.get('at_m',20)+2)*1000)
    frames = []
    still = 0
    released,clear,beyond = None,None,None
    for t in range(0,p.get('observe_s',90)*1000+1,50):
        pose = reference(t)
        packet = owner.step(t,pose,[],[])
        entities = reader.accept(t,packet,[],[],pose)
        live = {o['id']:o for o in entities}
        require(len(entities)==len(ids) and set(live)==ids and not packet['ego_contacts'] and
                not packet['script_contacts'] and all(not r['error'] for r in packet['results']),'编号、接触或动作')
        lead,adj = live[front],live.get(side)
        require(all(o['source_ms']==t and o['created_ms']==0 and o['source']=='S' and o['kind']=='vehicle'
                    and not {'failure','cause','route'} & o.keys() for o in entities),'车辆标识或未声明信息')
        held = t>=stopped and ('hold_s' not in p or t<stopped+p['hold_s']*1000)
        require((lead['speed']==0)==held,'前车停车时段')
        if t==stopped:
            sample = dict(lead)
            parked = dict(adj) if adj else None
            geometry = detour(vehicle,sample)
            widths = gaps(lead,adj)
            if adj:
                require(abs(adj['x']-lead['x'])<1e-6 and max(widths)<vehicle['dimensions']['width_m'],
                        '停车截面仍有车宽空间 '+str((adj['x'],lead['x'],widths)))
        if held:
            require(pose.x==180. and pose.y==400. and pose.speed==0. and
                    dict(lead,source_ms=stopped)==sample,'主车参考停位或前车静止姿态变化')
            if adj and (state=='持续占用' or t<stopped+5000):
                require(adj['speed']==0 and dict(adj,source_ms=stopped)==parked and gaps(lead,adj)==widths,
                        '停放区间内占道截面变化')
                still += 1
        if adj:
            if adj['speed']>0 and released is None:
                released = t
            if t>=stopped and clear is None and adj['x']-adj['length']/2>lead['x']+lead['length']/2:
                clear = t
            if t>=stopped and state=='占用后恢复空闲':
                # 所有弧段沿道路纵向单调，后轴最远为前车中心加 14 m。
                radius = (max(shape['front'],shape['rear'])**2+max(shape['left'],shape['right'])**2)**.5
                past = adj['x']-adj['length']/2>sample['x']+14+radius
                if past and beyond is None:
                    beyond = t
                require(past==(beyond is not None),'邻车再次进入参考扫掠范围')
        frames.append((t,lead['x'],lead['speed'],adj['x'] if adj else None,adj['speed'] if adj else None))
    if state=='占用后恢复空闲':
        require(released==stopped+5000 and clear and beyond and beyond>clear>released,'邻车驶离')
    else:
        require(released is clear is None,'意外移车')
    return dict(state=state,script=digest(data),frames=len(frames),motion=digest(frames),borrow=p['borrow'],
                stopped_ms=stopped,section_m=widths,blocked_frames=still,hold_s=p.get('hold_s'),lead=sample,release_ms=released,disjoint_ms=clear,
                beyond_path_ms=beyond,empty_lane_geometry=geometry,issues=info['issues'])


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    vehicle = frozen_car()
    maps = {}
    for allow in (False,True):
        with TemporaryDirectory() as tmp:
            site = SiteMap.publish(Path(tmp),model(allow))
            maps[str(allow)] = readback(SiteMap.load(Path(tmp),site.bundle.identity),allow)
    require(maps['True']['bundle']!=maps['False']['bundle'],'权限地图未区分')
    require(maps['True']['xodr']==maps['False']['xodr'] and maps['True']['road']==maps['False']['road'],
            '导出授权字段须重新审查')
    records = []
    for i,r in enumerate(rows):
        if r['clause'] in ('Q22.13','Q22.14'):
            records.append(dict(cid=digest(r),positions=[3*i+j for j in (1,2,3)],clause=r['clause'],
                                **run(r,vehicle)))
    require(Counter(v['state'] for v in records)=={'空闲':8,'持续占用':4,'占用后恢复空闲':1},'场景覆盖')
    return dict(plan=PLAN,source=closed.name,maps=maps,records=records,formal_executed=0,
                scope='临时地图和脚本真值。未验证 P1 授权、停因接收、邻车意图或自主绕行。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
