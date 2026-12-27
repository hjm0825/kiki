"""S01-02、07 的单向右借授权。保留 S01-06 的真实避停测试。"""
import json
from pathlib import Path

from formal import APPROVAL, BATCH, PLAN, digest, require
from formal_gaps import DOCS, MOVE, citations, material
from history import read_run
from recording_storage import STORE, index
from release_store import digest_file


SELECTION='44256c86cb89058f850ae2aa67d7265b9bf55032fee6f6e383c513ab4a7e5822'
PROOF='88bb6c6e0540e2a84eab84e47077e7908982a3eff1036307024ca8665134081c'
LP='local_path_planner/src/local_path_planner.cpp'
BASIS={'right_only':dict(owner='P1.0.0 地图接入、move_base 与局部规划',
    reason='冻结 P1 不能独立落实左禁右准。地图接入只传车道数和整体绕障模式，'
           'move_base 发布的左右换道标志均为真。避停模式同时关闭自由绕障，'
           '不能用车道数、挡住左侧或允许两侧来表达单向授权。此缺口不判右绕动作本身。',
    plan=[46,670,675,682,727,732,1401],
    source=[('sta_common_msgs/msg/NavLimit.msg',7,11),
            ('route_map_server/src/map_parser.cpp',426,465),(MOVE,526,527),(MOVE,4184,4188),
            (MOVE,4349,4351),('local_decision/src/local_decision_node.cpp',862,871),
            ('local_decision/src/ros_msg_converter.cpp',825,826),
            ('local_decision/src/lane_change_scene_recognizer.cpp',76,93),
            (LP,6054,6060),(LP,6420,6427),(LP,7499,7506),(LP,9326,9336)])}


def select(plan):
    require(len(plan['conditions'])==1342 and len(plan['slots'])==4026,'原始分母')
    groups=[]
    for ordinal,case,clause,offset in ((2,'S01-02','Q19.1',3),(83,'S01-07','Q19.5',0)):
        row=plan['conditions'][ordinal-1]
        cid=digest(row)
        start=(ordinal-1)*3
        slots=plan['slots'][start:start+3]
        p=row['params']
        require(row['category']=='S01' and row['cases']==[case] and row['clause']==clause
                and p['borrow']=='右' and p['ego_offset_m']==offset and p['road_m']==6
                and p['obstacles'][0]['y_m']==offset and slots==[
                    dict(cid=cid,id=row['id'],slot=start+j,seed=55,rep=j) for j in (1,2,3)],
                '仅右借的用例、位置或重复号')
        groups.append(dict(category='S01',cid=cid,ordinal=ordinal,id=row['id'],clause=clause,
                           trigger=row['trigger'],basis='right_only',slots=[s['slot'] for s in slots]))
    require(digest([g['cid'] for g in groups])==SELECTION,'方向条件摘要')
    return groups


def observations(repo,docs,identity):
    """只借用已运行左借组证明发布行为，不冒充两组右借试验。"""
    probe=docs/'permission.json'
    first=json.loads(probe.read_bytes())
    raw=first['permission']
    require(first['unchanged'] and first['service_stopped'] and
            raw['observed']['rules']==[['straight',3,True,True]]
            and raw['observed']['publishers']['/map/map_element_context']==['move_base']
            and [raw['source'][k] for k in ('leftlanenum','rightlanenum','lanewidth','obstype')]==[1,0,3,1],
            '首测方向上下文')
    facts={'permission':dict(sha256=digest_file(probe),observed=raw['observed'])}
    for slot,folder in ((8,'s-q11-0nc8fa5t'),(4046,'s-q11-7de1vjsg')):
        item=json.loads((docs/f'formal/position-{slot}.json').read_bytes())
        result=item['result']
        run=read_run(repo/'S/runs'/folder/'S/runs/tad-sim/runs',item['run_id'])
        manifest=run.manifest
        info=index(run.path/STORE)
        stats=result['review']['statistics']
        require(item['root']==folder and run.status=='complete' and run.locked
                and info['manifest']==digest_file(run.path/'manifest.json') and info['run']==run.run_id
                and digest(info)==item['archive_sha256'] and run.run_id==result['run_id']
                and digest(result)==item['result_sha256'] and result['platform']=='通过'
                and result['audit']=='verified' and manifest['binding']['planning']['identity']==identity
                and manifest['campaign']==item['campaign'] and item['campaign']['batch']==BATCH
                and item['campaign']['slot']==slot and manifest['formal']['scope']==APPROVAL
                and all(len(stats[k])==1 and stats[k][0]['count']>0 for k in ('gp','lp','rules'))
                and stats['gp'][0]['value']==stats['lp'][0]['value']==['static',1.5,3,1,0,1,3]
                and stats['rules'][0]['value']==[3,True,True],'正式方向回读或原档')
        facts[str(slot)]=dict(source=folder,token=run.run_id,archive=digest(info),result=digest(result),
                              readback={k:stats[k] for k in ('gp','lp','widths','rules')})
    return facts


def build(repo):
    repo=Path(repo).resolve()
    docs=repo/DOCS
    plan,identity=material(repo)
    approval=json.loads((docs/'formal/scope-approval.json').read_bytes())
    draft=docs/'formal/scope-draft.json'
    require(digest_file(draft)==approval['files'][draft.name],'方向审定范围')
    scope=json.loads(draft.read_bytes())['groups']
    groups=select(plan)
    for group in groups:
        i=group['ordinal']
        entry,=[v for v in scope if any(a<=i<=b for a,b in v['condition_ordinals'])]
        require(entry['group']=='S01 '+plan['conditions'][i-1]['cases'][0]
                and entry['cid_list_sha256']==digest([group['cid']]),'不能覆盖左借候选')
    return dict(schema=1,approval=APPROVAL,plan=PLAN,source=plan['source'],source_sha256=plan['source_sha256'],
                planning=identity,denominator=4026,groups=groups,positions=6,counts={'S01':2},
                selection=SELECTION,evidence=citations(repo,BASIS),observations=observations(repo,docs,identity))
