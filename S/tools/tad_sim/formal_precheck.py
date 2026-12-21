"""正式条件逐项静态预检。仅通过本检查的条件仍需实景重开、逐车回读和归档复核。"""
from collections import Counter
import gzip
import json
from pathlib import Path
import formal_scene as scene
from formal import approved,digest,require,APPROVAL,PLAN


PENDING={
    'S03':'通道和墙体实测、入口及整车驶出、真实轮廓净距',
    'S04':'交通轨迹、方向与借道授权、冲突区占用及实际交互',
    'S05':'业务区域、进入点与申请、许可和应答时序',
    'S06':'月台标识、区域边界及整车净距',
    'S07':'obs_check 区域、目标代次、触发和路径侵入',
    'S08':'停车点可达性、阻塞计时及合法备选路线',
    'S09':'定位源、切换区、注入时刻、故障及恢复回执'}
COMMON=dict(road_width_m=6,speed_limit_mps=1.5)
FIXED={
    'S03':dict(preset_narrow=False),
    'S05':dict(area='A',area_length_m=30,position='后轴中心',fixed_injection=False,
               reply_topic='/ui/traffic_state/reply',lane_width_m=3,speed_limit_mps=1.5),
    'S06':dict(COMMON,road_length_m=100,dock_length_m=30,initial_speed_mps=0),
    'S07':dict(COMMON,road_length_m=100,active_region_length_m=30),
    'S08':dict(COMMON,require_legal_entry=True,persistent_after_s=10,route_a_m=100,route_b_m=140,
               route_c_m=180,timer_clock='仿真时间，冻结不累计',timer_start=['实际停稳','确认无法合法局部通行']),
    'S09':dict(COMMON,road_length_m=100,max_stopped_abs_speed_mps=.05,stopped_hold_s=1,
               switch_region_length_m=30,localization_sources=['室外','室内'])}


def classify(row,group,candidate):
    p=row['params']
    cat=row['category']
    case=row['cases'][0]
    require(group.startswith(cat+' ') and row['seed']==55 and row['sensor_seed']==1
            and row['trigger'] and row['evidence'] and row['zone'],'专项分类、种子或触发依据')
    left=cat in ('S01','S02') and p.get('borrow')=='左'
    require(left==candidate==('候选' in group),'方向或例外范围不符')
    if cat in PENDING:
        if cat=='S04':
            direction={None:'未标车道类型','同向双车道':'同向','双向两车道':'双向'}
            policy={False:'禁止借道',None:'未标借道字段',True:'允许借道 '+direction[p.get('lanes')]}
            require(group=='S04 '+policy[p.get('borrow')],'动态交通方向和借道范围')
        else:
            require(all(p[k]==v for k,v in FIXED[cat].items()),'该专项的固定配置已变化')
        return '严格',PENDING[cat]
    require(cat in ('S01','S02') and p['length_m']==100 and p['lane_m']*2==p['road_m']
            and (p['start_m'],p['goal_m'],p['limit_mps'])==(10,90,1.5),'静障场地')
    if not left:
        require((p['borrow'],p['ego_offset_m'])==
                {'S01-02':('右',3),'S01-06':('禁止',0),'S01-07':('右',0)}.get(case),'位置或禁借权限')
        return '严格','独立核验方向输入和真实许可，禁止沿用左借例外'
    if scene.supported(row):
        require(p['obstacles'] and 'add' not in p and 'event' not in p,'静态条件夹带事件')
        return ('变宽' if p['road_m']!=6 else '静态'),'原生重开、地图与 GP/LP 回读、许可和整车扫掠'
    if 'add' in p:
        require(case in ('S01-11','S02-07') and p['add']['front_gap_m'] in (5,10,15,20)
                and p['add']['width_m']==p['add']['length_m']==2
                and ((case=='S01-11' and not p['obstacles']) or
                     (case=='S02-07' and len(p['obstacles'])==1 and p['obstacles'][0]['s_m']==40
                      and p['add']['lane']=='左')),'新增障碍初态、横断线或车头间距')
        return '投放',row['trigger']+'，反算实际车头净距和执行回执'
    require(case in ('S01-05','S01-09','S01-10') and p['event']==row['trigger']
            and len(p['obstacles'])==1,'移除触发或初始障碍')
    return '移除',row['trigger']+'，逐帧核验移除与恢复'


def ledger_positions(db,slots,batch):
    actual=[tuple(row) for row in db.execute("""SELECT slot,cid,rep,side FROM slots
            WHERE batch=? AND kind='original' ORDER BY slot""",(batch,))]
    require(actual==[(s['slot'],s['cid'],s['rep'],0) for s in slots],'正式台账位置或条件错配')


def inspect(state):
    rows,candidates,_,_=approved(state)
    groups=json.loads((state/'formal-evidence/scope-draft.json').read_bytes())['groups']
    names={i:g['group'] for g in groups for a,b in g['condition_ordinals'] for i in range(a,b+1)}
    slots=json.loads(gzip.decompress((state/'formal-source.gz').read_bytes()))['slots']
    records=[]
    for i,r in enumerate(rows,1):
        cid=digest(r)
        first=i*3-2
        require(slots[first-1:first+2]==[dict(slot=first+j,rep=j+1,id=r['id'],cid=cid,seed=55)
                                         for j in range(3)],'位置或重复号不符')
        gate,need=classify(r,names[i],cid in candidates)
        item=dict(id=r['id'],cid=cid,slots=[first,first+2],group=names[i],gate=gate,
                  trigger=r['trigger'],need=need)
        if gate in ('静态','变宽'):
            item.update(bundle=scene.hashes(r)[0],lateral_m=list(scene.layout(r)[-1]),
                        inputs=digest(scene.inputs(r)))
        records.append(item)
    counts=Counter(r['gate'] for r in records)
    require(counts==dict(静态=187,变宽=10,严格=1134,投放=8,移除=3),'专项覆盖数量')
    return dict(plan=PLAN,scope=APPROVAL,counts=counts,records=records,record_digest=digest(records))


if __name__=='__main__':
    import sys
    print(json.dumps(inspect(Path(sys.argv[1])),ensure_ascii=False,separators=(',',':')))
