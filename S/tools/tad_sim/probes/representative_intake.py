"""对照 103 关闭原件复核后两段交接，输出准备状态。不会修改正式批次或派车。"""
from collections import Counter
from functools import lru_cache
import json
import math

from formal import PLAN, approved, digest, require
from formal_archive import ReadLedger
from representative import CHANGE, SOURCE, build, read
from release_store import digest_file
from representative_coverage import SELECTION

DOCUMENTS = ('s03/scenes','s03/geometry','s03/events','s03/wire','s04/scenes','s04/messages',
             'business/preflight','business/inputs')


@lru_cache(maxsize=1)
def original_business():
    """交接时的阻断依据取冻结原件。当前接入清单另由 representative_stages.inventory 核对。"""
    path=CHANGE/'representative/business/preflight.json'
    require(digest_file(path)=='31142000bba15f531999fe59673fededf4edb9d523b868ae17fce95cf731aac1',
            '末段初始交接记录变更')
    records=read(path)['records']
    result={x['cid']:digest(x) for x in records}
    require(len(records)==len(result)==31,'末段初始交接记录缺失或重复')
    return result


def checked_scene(item, row, expected, positions):
    cid = digest(row)
    require(item['cid']==cid and item[positions]==expected and item['clause']==row['clause'],
            '交接条件、条款或位置不符')
    if row['category']=='S03':
        import representative_s03 as driver
        archive = item['archive']
        require(item['case']==row['cases'][0] and item['params']==row['params']
                and item['condition']['source']==PLAN and item['condition']['condition_sha256']==cid
                and item['condition']['condition_id']==row['id'] and driver.matches(row)
                and item['maps']==list(driver.hashes(row)) and digest(item['inputs'])==digest(driver.inputs(row))
                and digest(item['positions_m'])==digest(driver.positions(row))
                and archive['scene_digest'] and archive['native_scene_digest'] and archive['loaded']
                and (archive['generic_checked']!=archive['candidate_checked'])==('s03_walls' in item['inputs']),
                'S03 临时封存、场地、起点或完整几何不符')
        spec = driver.trigger(row)
        require(item['condition'].get('obstacle_trigger')==spec, 'S03 动作定义不可重现')
    elif row['category']=='S04':
        import representative_s04 as driver
        require(item['cases']==row['cases'] and item['condition']==row['id'] and item['first']==expected[0]
                and driver.matches(row) and item['bundle']==driver.hashes(row)[0]
                and item['blockers']==driver.blockers(row) and item['script']==driver.definition(row)
                and item['script']['script_sha256']==digest(driver.inputs(row))
                and item['offline']['frames']>0, 'S04 绑定、脚本或阻断依据不符')
        if not item['blockers']:
            require(item['sealed'] and item['loaded'] and item['file_check']=='加载文件及候选配置已核对',
                    'S04 未核验封存及重开')
        elif item['file_check']=='地图审计阻断':
            require(item['course'] in ('borrow','opposite'), '额外的地图问题未记录')
    else:
        import representative_business as driver
        files = item['files']
        require(item['category']==row['category'] and item['condition']==row['id'] and driver.matches(row)
                and digest(item)==original_business().get(cid)
                and files['inputs']==digest(driver.inputs(row)) and files['scenario'] and files['traffic']
                and files['projection'] and files['roads']==list(driver.layout(row)[1]), '末段业务或地图输入不符')
        for k in ('start','goal'):
            require(math.dist(files[k],driver.positions(row)[k]['pose'])<1e-5, '业务起终点变化')
    return dict(first=expected[0], slots=expected, category=row['category'], cid=cid, condition=row['id'],
                inputs=digest(driver.inputs(row)), bundle=driver.hashes(row)[0],
                blockers=(list(driver.blockers(row)) if row['category'] in ('S03','S04')
                          else list(item['blockers'])), receipt=digest(item))


def messages(receipts, records, index):
    geometry = receipts['s03/geometry']['records']
    require(list(geometry)==[str(n) for n,r in records.items() if r['category']=='S03'], 'S03 几何遗漏')
    for n, proof in geometry.items():
        item = records[int(n)]
        require(proof['cid']==item['cid'] and proof['positions']==item['slots']
                and proof['initial_geometry']==item['inputs'] and proof['parts']>0
                and {'boundary',*proof['side']}==proof['minimum'].keys()
                and all(check['lower_m']>0 for check in proof['minimum'].values()),
                'S03 参考中心线净距或墙体记录')
    s03 = {str(k):r['cid'] for k,r in records.items()
           if r['category']=='S03' and index[k]['condition'].get('obstacle_trigger')}
    events = receipts['s03/events']['records']
    wire = receipts['s03/wire']['records']
    require(set(events)==set(wire)==set(s03) and len(s03)==9 and
            all(item['cid']==s03[k] and item['samples'] and events[k]['steps']>0
                for k,item in wire.items()), 'S03 事件或接收证据错配')
    samples = receipts['s04/messages']
    seen = set()
    for r in samples['records']:
        require(r['first'] in records and records[r['first']]['category']=='S04'
                and r['first'] not in seen and records[r['first']]['cid']==r['cid'] and r['frames']
                and all(f['ms']>=0 and f['ms']%50==0 and f['fields_sha256'] for f in r['frames']),
                'S04 离线消息身份或时钟')
        seen.add(r['first'])
    require(len(seen)==21 and sum(len(r['frames']) for r in samples['records'])==samples['samples']
            and len(samples['historical_pilot'])==3, 'S04 消息覆盖')
    data = receipts['business/inputs']['records']
    business = {n:r for n,r in records.items() if r['category'] not in ('S03','S04')}
    require(len(data)==len(business)==31 and [x['slots'][0] for x in data]==list(business), '末段组序')
    for x in data:
        item = business[x['slots'][0]]
        require(x['cid']==item['cid'] and x['slots']==item['slots'] and
                bool(x['offline'].get('blocked'))==bool(item['blockers']), '业务参考输入和阻断不符')
    return dict(s03_geometry_intervals=sum(r['parts'] for r in geometry.values()),
                s03_frames=sum(r['steps'] for r in events.values()),
                s03_messages=sum(len(r['samples']) for r in wire.values()),
                s04_frames=sum(index[n]['offline']['frames'] for n,r in records.items() if r['category']=='S04'),
                s04_messages=samples['samples'],business_frames=sum(x['offline'].get('samples',0) for x in data))


def verify(directory=CHANGE/'representative'):
    plan, _ = build()
    require(digest(plan)==SELECTION and plan==read(directory/'selection.json'), '选样发生变化')
    receipts = {name:read(directory/(name+'.json')) for name in DOCUMENTS}
    require(all(o['formal_executed']==0 and o.get('plan',PLAN)==PLAN for o in receipts.values()),
            '离线材料含正式结果或来源变化')
    state = SOURCE/'S/runs/tad-sim'
    rows, candidates, _, _ = approved(state)
    with ReadLedger(state).transaction() as db:
        original = ReadLedger._positions(db,plan['batch'])
    groups = [g for g in plan['groups'] if g['stage']=='待接入']
    records, index = {}, {}
    for key in ('s03/scenes','s04/scenes','business/preflight'):
        positions = 'positions' if key=='s03/scenes' else 'slots'
        for item in receipts[key]['records']:
            n = item[positions][0]
            require(n not in index and n%3==1 and 1<=n<=4024, '重复交接或错误的原始位置')
            row = rows[(n-1)//3]
            category = row['category']
            require(key=={'S03':'s03/scenes','S04':'s04/scenes'}.get(category,'business/preflight')
                    and digest(row) not in candidates, '专项交接或左借例外错配')
            expected = [n,n+1,n+2]
            for j in expected:
                r = original[j-1]
                require(r['data']==row and r['cid']==item['cid'] and r['kind']=='original'
                        and r['slot']==j and r['rep']==j-n+1 and not r['result'], '103 冻结位置错配')
            index[n] = item
            records[n] = checked_scene(item,row,expected,positions)
    require(list(records)==[g['first'] for g in groups] and
            [n for r in records.values() for n in r['slots']]==plan['positions']['待接入'] and
            [r['cid'] for r in records.values()]==[g['cid'] for g in groups], '交接遗漏或顺序、身份错误')
    blocked = Counter(r['category'] for r in records.values() if r['blockers'])
    counts = Counter(r['category'] for r in records.values())
    require(counts==dict(S03=18,S04=41,S05=7,S06=7,S07=2,S08=5,S09=10), '专项交接覆盖')
    return dict(selection=SELECTION,plan=PLAN,stage='离线准备，尚未核验正式接入或真实回执',
                groups=len(records),positions=len(records)*3,
                categories={k:dict(groups=n,positions=3*n,blockers=3*blocked[k]) for k,n in counts.items()},
                offline=messages(receipts,records,index),files={s:digest_file(directory/(s+'.json')) for s in DOCUMENTS},
                records=list(records.values()))


if __name__=='__main__':
    print(json.dumps(verify(),ensure_ascii=False,indent=2,allow_nan=False))
