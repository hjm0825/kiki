"""离线验证待接入位置的路网和实际投影入口。只读冻结清单，在临时目录生成原生文件。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from adapter.traffic_map import project
from representative_cases import blockers, by_cid, driver, eligible
from representative_dynamic_safety import Sweep
from representative_s04_check import Workspace, sources
from representative_s04_map import FOLLOW
from review_index import EVIDENCE, HERE, RUNS, check, digest, read, registries, sha

ROOT = RUNS.parents[1]
OPPOSITE = 's04_opposite'
DEPLOYMENT = 's-q11-a_2ivsov'
RETRY = 's-q11-uuxh597u'
LISTENER_BASE = 's-q11-qiys2knz'
LISTENER = HERE/'waiting-audit-listener-4259.json'
SHARED_BASE = 's-q11-v66j_8rv'
CURRENT = HERE/'waiting-audit-shared-4276.json'
RUNTIME = 'S/adapter/tad_ros_runtime.py'


def roads(site):
    """从选样生成的 OpenDRIVE 独立读取道路方向、宽度、路段链接和换道标记。"""
    path=site.bundle.xodr_path
    check(sha(path.read_bytes())==site.bundle.xodr_sha256,'OpenDRIVE 与本次选样不符')
    model=ET.parse(path)
    result={}
    for key,x,y,heading in ((FOLLOW,150.,400.,0.),(OPPOSITE,350.,403.,math.pi)):
        road,=[r for r in model.findall('road') if r.attrib['name']==key]
        segment,=road.findall('planView/geometry')
        check(segment.find('line') is not None and
              all(math.isclose(float(segment.attrib[k]),v,abs_tol=1e-8,rel_tol=0.)
                  for k,v in zip(('x','y','hdg','s','length'),(x,y,heading,0.,200.))),
              '对向道路轴线或长度变化')
        lane,=road.findall(".//lane[@type='driving']")
        offset,=road.findall('lanes/laneOffset')
        width,=lane.findall('width')
        check(lane.attrib['id']=='-1' and float(width.attrib['a'])==3. and float(offset.attrib['a'])==1.5
              and all(float(p.attrib[k])==0 for p in (offset,width) for k in 'bcd'),'行驶车道断面变化')
        ref=site.source.references[key]
        check(ref['points']==[[x,y,0.],[500.-x,y,0.]] and ref['maxspeed']==1.5,'地图源方向、位置或限速漂移')
        result[key]=dict(id=road.attrib['id'],points=ref['points'],heading=heading,
                         lane=lane.attrib['id'],width_m=float(width.attrib['a']),
                         links=[dict(n.attrib,tag=n.tag) for n in road.findall('link/*')],
                         lane_links=[dict(n.attrib,tag=n.tag) for n in lane.findall('link/*')],
                         surface=ref.get('surface'),permissions=ref.get('permissions'),
                         markings=[n.attrib for n in road.findall('.//roadMark')],
                         audit=site.audit['issues'].get(key,[]))
        check(result[key]['markings'] and all(n.get('laneChange')=='none' for n in result[key]['markings']),
              '车道线出现换道许可或缺少路面标线')
    forward,opposite=result[FOLLOW],result[OPPOSITE]
    check(not opposite['links'] and not opposite['lane_links']
          and not any(n.get('elementId')==opposite['id'] for n in forward['links'])
          and any('借道授权需核对独立执行通道' in issue for issue in forward['audit']),
          '路段链接或独立执行通道核验依据变化')
    return dict(bundle=site.bundle.identity,xodr=site.bundle.xodr_sha256,roads=result)


def permission_pair(left,right):
    params=left['params']
    check(params.get('overtake') is True and right['params']==dict(params,overtake=False),
          '超车许可对照不再是单变量')
    def inputs(row):
        impl=driver(row)
        return dict(map_hashes=impl.hashes(row),poses=impl.positions(row),
                    events=impl.inputs(row),seed=row['seed'],sensor_seed=row['sensor_seed'])
    a,b=inputs(left),inputs(right)
    check(digest(a)==digest(b) and a['events']==dict(draft={},barriers=[]),
          '许可对照的地图、起终点、编辑器草稿或屏障有变化，需要重新取证')
    return dict(first=[2443,2446],permission=[True,False],fingerprint=digest(a),
                same=['地图','起终点和途经点','编辑器草稿和屏障','交通和感知种子'],editor=a['events'],
                note='只比较列出的输入，条件摘要不同。场地准入受阻，不能推断逐帧脚本、规划端实收或实际行为。')


def blocked_dynamic(work,n,row,bundle):
    impl=driver(row)
    report=work.exercise(n,row)
    site=work.sites[bundle]
    check(report['bundle']==bundle==site.bundle.identity and report['cid']==digest(row)
          and report['blockers'],'待接入路网、条件或标志有变')
    try:
        Sweep(row)
    except ValueError as exc:
        check('动态交通路界与独立授权待复核' in str(exc),'动态交通复核异常')
        sweep=str(exc)
    else:
        raise ValueError('动态复核来源有变，应重新审查')
    proof=dict(course=report['course'],file_check=report['file_check'],sweep=sweep,
               map_sha256=site.bundle.map_sha256,xodr_sha256=site.bundle.xodr_sha256)
    if row['params'].get('borrow'):
        check(report['file_check']=='地图审计阻断' and '借道授权' in report['reason'],'借道授权校验变化')
        proof['reason']=report['reason']
    else:
        check(report['file_check']=='加载文件已核对，通道待核实','加载文件未经核对')
        if row['clause']=='Q22.25':
            marks=impl.inputs(row)['draft']['added']
            source=site.bundle.effective_path
            mapped,areas=project(source,work.root,marks)
            check({v['kind'] for v in marks.values()}=={'speed','stop_line'}
                  and mapped==source and areas is None,'路口标注或投影行为变化')
            proof.update(marks=marks,projected_areas=areas,projection_unchanged=True,
                         via=impl.positions(row).get('via'))
    return proof


def source_checks():
    paths={
        '算法/P1/src/move_base/src/move_base.cpp':(
            'lane_boundary.lane_change_left_allowed = true;',
            'lane_boundary.lane_change_right_allowed = true;',
            'intersection.start_s_on_global_path = junction_s;',
            'intersection.end_s_on_global_path = junction_s;',
            'intersection.has_stop_line = false;',
            'intersection.has_conflict_zone = false;',
            'if (val >= 65) {','cell.unknown = false;','obstacle.obstacle_type = 0;'),
        '算法/P1/src/move_base/config/move_base_params.yaml':('obs_time: 5000.0','plan_retry_time: 0'),
        'S/adapter/tad_ros_runtime.py':("for topic in ('/up_control_stop', '/up_control_stop_all'):",
            'self._send(topic,UInt8(data=0))',"self._send('/chassis/state',UInt8MultiArray(data=[1]))",
            'if self.representative is not None and (navigation or manual or tuning or patch):'),
        'S/tools/tad_sim/representative_s04.py':(
            "and not snapshot['waypoints'] and not snapshot['coincident_goal_waypoints']",)}
    package=ROOT/'S/runs/tad-sim/modules/P1_Planning'
    registration=read(package/'import.json')
    check(registration==read(ROOT/'S/tools/tad_sim/frozen_modules.json')['P1_Planning']['registration'],
          'P1 注册版本与冻结文件不符')
    result={}
    for path,anchors in paths.items():
        raw=(ROOT/path).read_bytes()
        lines=[s.strip() for s in raw.decode().splitlines()]
        check(all(lines.count(k)==1 for k in anchors),'源文件与待复核依据不一致 '+path)
        result[path]=dict(sha256=sha(raw),lines=[dict(line=lines.index(k)+1,text=k) for k in anchors])
        if path.startswith('算法/P1/'):
            installed=package/'source'/Path(path).relative_to('算法/P1')
            check(installed.read_bytes()==raw,'P1 本次引用的源码与已注册包不同 '+path)
            result[path].update(installed=str(installed.relative_to(ROOT)),registration=digest(registration))
    return result


def collect():
    _,selected,_,_,waiting=registries()
    table,config=sources()
    groups={n:selected[n]['condition'] for n,r in sorted(waiting.items()) if n==r['first']}
    check(len(waiting)==81 and len(groups)==27 and all(n+j in waiting for n in groups for j in range(3)),
          '待核实集合变化')
    records=[]
    with TemporaryDirectory(prefix='q28-waiting-') as tmp:
        work=Workspace(Path(tmp),config)
        for n,row in groups.items():
            reg=waiting[n]
            cid=reg['cid']
            bundle=reg['bundle']
            check(by_cid(cid)==row and not eligible(row,{}) and driver(row).hashes(row)[0]==bundle
                  and list(blockers(row))==[v['reason'] for v in reg['checks']],f'{n} 条件、阻断依据或场地变化')
            record=dict(first=n,slots=selected[n]['slots'],cid=cid,bundle=bundle,
                        category=row['category'],clause=row['clause'],checks=reg['checks'])
            if row['category']=='S04':
                check(table[n]==row,'S04 原件不符')
                record.update(blocked_dynamic(work,n,row,bundle))
            records.append(record)
        opposing=[v for v in records if v.get('course')=='opposite']
        check([v['first'] for v in opposing]==[2590,2677,2725] and len({v['bundle'] for v in opposing})==1,
              '对向条件或地图不再相同')
        pair=roads(work.sites[opposing[0]['bundle']])
    check([(r['first'],r['via']) for r in records if r.get('via')]==[
        (3172,dict(kind='waypoint',order=1,road='s04_back',pose=[192.,388.,math.pi]))],
        '环路途经点有变化')
    return dict(scope='仅核对冻结场地、投影、代码与阻断依据。未派发，不构成已确认缺口、实测或算法判定。',
                status='待接入',groups=len(groups),originals=len(waiting),
                positions=dict(Counter(v['category'] for v in waiting.values())),
                source_checks=source_checks(),opposite=pair,
                permit=permission_pair(groups[2443],groups[2446]),records=records)


def listener_change():
    """用当时的关闭副本核对监听改动，不把后续适配器当作 4259 原件。"""
    from representative_transition import environments
    before,old=environments(RUNS/LISTENER_BASE/'S')
    after,new=environments(RUNS/SHARED_BASE/'S')
    check(len(old)==47 and old.keys()==new.keys()
          and digest(old)=='bca7241f5e0189ddaa8931fa56ec6a2947f6dbb0551aee820555a911f772d50d'
          and digest(new)=='12738c8ebe4f19e544484ec23397630d6e04cced2ea71d5f46525bcebb9e67da',
          '4259 监听前后运行环境不符')
    delta={k:[old[k],new[k]] for k in old if old[k]!=new[k]}
    check(delta.keys()=={'recording.py','tad_ros_runtime.py'},'双路监听以外的运行环境变化')
    return before,after,delta


def shared_change():
    """4259 到 4276 之间监听版本不变，后续只允许共享输入核验和帧末拒绝改变运行环境。"""
    from representative_transition import environments
    before,old=environments(RUNS/SHARED_BASE/'S')
    after,new=environments(ROOT/'S')
    check(len(old)==47 and old.keys()==new.keys()
          and digest(old)=='12738c8ebe4f19e544484ec23397630d6e04cced2ea71d5f46525bcebb9e67da'
          and digest(new)=='a84b842497a8b171c59c2373458244617158291f536e8e1e1017b4c40680ced1',
          '4276 共享输入核验前后运行环境不符')
    delta={k:[old[k],new[k]] for k in old if old[k]!=new[k]}
    check(delta.keys()=={'tad_ros_runtime.py'},'共享输入适配器以外的运行环境变化')
    return before,after,delta


def verify_shared_deployed():
    from representative_transition import require_pinned
    old,new,delta=shared_change()
    proof=require_pinned(read(EVIDENCE/f'migration-R1-{SHARED_BASE}.json'))
    check(proof['source']==SHARED_BASE and proof['count']==564 and proof['complete']==561 and len(proof['scenes'])==107
          and proof['old_environment']==old and proof['new_environment']==new and proof['changed']==delta,
          '4276 共享输入核验与正式迁移凭证不符')


def verify_deployed():
    """最终验收另外要求封账后的正式迁移证明。"""
    from representative_transition import require_pinned
    old,new,delta=listener_change()
    proof=require_pinned(read(EVIDENCE/f'migration-R1-{LISTENER_BASE}.json'))
    check(proof['source']==LISTENER_BASE and proof['count']==541 and len(proof['scenes'])==102
          and proof['old_environment']==old and proof['new_environment']==new and proof['changed']==delta,
          '4259 监听变更与正式迁移凭证不符')


def verify_change(original,current):
    """保留各次适配器更新的原件与锚点，逐次核对全部阻断依据。"""
    from copy import deepcopy
    from wait_boundary_4252 import MIGRATION
    from wait_order_3801 import SOURCE as paused, MIGRATION as registered
    from wait_retry_4265 import SOURCE as interleaved, MIGRATION as observer
    previous=read(HERE/'waiting-audit-after-4255.json')
    retry=read(HERE/'waiting-audit-after-4252.json')
    initial=read(HERE/'waiting-audit-after-3801.json')
    observed=read(HERE/'waiting-audit-after-4265.json')
    listener=read(LISTENER)
    check(digest(original)=='00b80ca31c324895c4d6a74f61fa17388b014257a3a4f967b37027efc0761da3'
          and digest(previous)=='87830f79dc0880dec3ffffde65a2a5366b7ed50569d1ca04ace820f35e1bde6e'
          and digest(retry)=='6a1ff51900ec2ef55f35ff043911e8aca46266d2ec511e71e10612a557b647ee'
          and digest(initial)=='36b22be4b6f327b6f2ce43f2cee2b7af1339a77a849ac0843a4081cd68f568f1'
          and digest(observed)=='7915cf7ce0509ca49c7e6a75a4032345716137788fda2be625a3617123c50b2f'
          and digest(listener)=='30887877b731484148de83a381f418c0d543dce393197558cc8c2c2a84a1d9c3'
          and digest(current)=='d1a2e532e0fe9b5dadc3776a02d3b1c970f888cebb6699efd5b93fa11f0f1d70',
          '待接入原件或复算结果变化')
    for folder,doc in ((RUNS/DEPLOYMENT,original),(RUNS/RETRY,previous),(RUNS/paused,retry),
                       (RUNS/interleaved,initial),(RUNS/LISTENER_BASE,observed),
                       (RUNS/SHARED_BASE,listener),(ROOT,current)):
        source=folder/RUNTIME
        section=doc['source_checks'][RUNTIME]
        data=source.read_bytes()
        lines=data.decode().splitlines()
        check(source.resolve(strict=True)==source and sha(data)==section['sha256'] and len(section['lines'])==4
              and all(lines[row['line']-1].strip()==row['text'] for row in section['lines']),
              '待接入运行文件或行号不符')
    first='9e4d54d334c569fe49d8f73aacc1cb3b8b7fd34b53a50ae4d800ee783dea5224'
    for name,pin,count,groups,delta,before,after in ((DEPLOYMENT,first,521,99,21,original,previous),
                                                    (RETRY,MIGRATION,525,99,13,previous,retry),
                                                    (paused,registered,537,102,0,retry,initial),
                                                    (interleaved,observer,538,102,86,initial,observed)):
        proof=read(EVIDENCE/f'migration-R1-{name}.json')
        old=before['source_checks'][RUNTIME]['sha256']
        new=after['source_checks'][RUNTIME]['sha256']
        check(digest(proof)==pin and proof['source']==name and proof['count']==count
              and len(proof['scenes'])==groups and proof['changed']=={'tad_ros_runtime.py':[old,new]},
              '待接入适配器版本迁移错配')
        expected=deepcopy(before)
        target=expected['source_checks'][RUNTIME]
        target['sha256']=new
        for row in target['lines']:
            row['line']+=delta
        check(expected==after,'待接入条件、场地、投影或阻断依据变化')
    _,_,changed=listener_change()
    expected=deepcopy(observed)
    target=expected['source_checks'][RUNTIME]
    old,new=changed['tad_ros_runtime.py']
    check(target['sha256']==old,'4259 运行文件摘要不符')
    target['sha256']=new
    for row in target['lines']:
        row['line']+=55
    check(expected==listener,'4259 监听变更影响待接入位置、投影或阻断依据')
    _,_,changed=shared_change()
    old,new=changed['tad_ros_runtime.py']
    check(target['sha256']==old,'4276 之前的运行文件摘要不符')
    target['sha256']=new
    for row in target['lines']:
        row['line']+=10
    check(expected==current,'4276 共享输入核验影响待接入位置、投影或阻断依据')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    result=collect()
    verify_change(read(HERE/'waiting-audit.json'),result)
    path=CURRENT
    if path.exists():
        check(read(path)==result,'本轮与已保存的待接入复核不一致')
    elif args.save:
        with path.open('x') as output:
            json.dump(result,output,ensure_ascii=False,indent=2,allow_nan=False)
            output.write('\n')
    print(result['status'],result['groups'],result['positions'],result['opposite']['bundle'],digest(result))
