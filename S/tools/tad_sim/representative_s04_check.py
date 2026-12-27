"""Q28-R1 S04 离线预检。只在临时目录生成场景，结果输出到标准输出。"""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from business_elements import write
from adapter.traffic_map import project
from editor_scenes import EditorScenes
from formal import PLAN, digest, require
from formal_native_inputs import frozen_car, verify
from formal_scene import name
from map_scenes import scene_documents
from map_store import MapStore
from native_scene import loaded_inputs, materialize, scene_task, traffic_inputs
from release_store import digest_file
import representative_s04 as s04
from site_map import SiteMap

CHANGE = Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline'
PREFLIGHT = '2ad0454849d42697aafbcbf5e65a1611540ea8cd44671ce45633ba128f045789'
GROUPS = '5fae82c4e23c9626f2d3dc353296573af2ba1440540d318834beabb3d517c98f'


def sources():
    plan = json.loads((CHANGE/'representative/selection.json').read_bytes())
    groups = [g for g in plan['groups'] if g['condition']['category']=='S04']
    rows = s04.selected()
    require(plan['plan']==PLAN and plan['version']=='Q28-R1' and digest(groups)==GROUPS and
            list(rows)==[g['first'] for g in groups] and all(
                digest(rows[g['first']])==g['cid']==digest(g['condition'])
                and g['slots']==list(range(g['first'],g['first']+3)) for g in groups),
            'S04 选样原件与冻结来源不一致')
    path = CHANGE/'evidence/formal/preflight.json'
    require(digest_file(path)==PREFLIGHT,'S04 首批配置原件已变更')
    return rows,json.loads(path.read_bytes())


class Workspace:
    def __init__(self, root, config):
        self.root = root
        self.store = MapStore(root)
        self.config = config
        user = root/'desktop/userdata'
        self.data = user/'data/scenario'
        self.db = user/'sys/scenario/simu_scene.sqlite'
        self.editor = EditorScenes(user,root/'scene-snapshots')
        self.sites = {}
        for folder in (self.data/'scene',self.data/'hadmap',self.db.parent):
            folder.mkdir(parents=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,type)")

    def create(self, n, row):
        bundle,_,_ = s04.hashes(row)
        if bundle not in self.sites:
            site = SiteMap.publish(self.root,s04.model(row))
            self.sites[bundle] = site
            shutil.copyfile(site.bundle.xodr_path,self.data/'hadmap'/site.name)
        site = self.sites[bundle]
        sim = self.data/'scene'/(name(row)+'.sim')
        traffic = sim.with_name(f's04_{n}_traffic.xml')
        doc,world = scene_documents(site,name(row),s04.positions(row),traffic.name)
        for path,xml in ((sim,doc),(traffic,world)):
            xml.write(path,encoding='utf-8',xml_declaration=True)
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute('INSERT INTO scenes VALUES(?,?,?,?,?)',(n,name(row),site.name,str(sim),'sim'))
        scene = self.editor.capture(n)
        require(scene.digest==self.editor.capture(n,preview=True).digest,'S04 预览与重开文件不一致')
        s04.native_site(site,scene,row)
        draft = s04.inputs(row)['draft']
        if draft:
            with self.store.transaction() as db:
                write(db,n,0,bundle,draft)
        business = s04.freeze(self.store,n,site,row)
        binding = dict(self.config['modules'],**self.config['defaults_environment'],ego='Ego_001',
                       scene_id=n,revision=2,barriers=[])
        return site,scene,business,binding

    def snapshot(self,n,site,scene,business,task):
        snapshot = dict(self.config['simulation'],**site.snapshot_fields,**traffic_inputs(scene),
                        bundle_id=site.bundle.identity,map_sha256=site.bundle.map_sha256,
                        xodr_sha256=site.bundle.xodr_sha256,barriers=[],scene_digest=scene.digest,
                        step_ms=50,scene_id=n,scene_name=scene.name,**business)
        snapshot.update(task)
        return snapshot

    def exercise(self,n,row):
        site,scene,business,binding = self.create(n,row)
        report = dict(first=n,slots=list(range(n,n+3)),clause=row['clause'],cases=row['cases'],
                      condition=row['id'],cid=digest(row),course=s04.roads.variant(row),
                      native=scene.digest,bundle=site.bundle.identity,
                      business=business.get('business_sha256'),script=s04.definition(row),
                      blockers=s04.blockers(row))
        try:
            task = scene_task(scene,site,frozen_car())
        except ValueError as exc:
            require(report['course'] in ('borrow','opposite') and
                    '借道授权需核对独立执行通道' in str(exc),'S04 非预期地图拒绝 '+str(exc))
            return dict(report,file_check='地图审计阻断',reason=str(exc))
        snapshot = self.snapshot(n,site,scene,business,task)
        source = site.bundle.effective_path
        mapped,areas = project(source,self.root,business.get('business',{}).get('elements',{}))
        if row['clause']=='Q22.12':
            elements = business['business']['elements']
            ring = elements['A']['points']
            require(mapped!=source and dict(id='s_22',name='traffic',type=0,points=ring+ring[:1]) in areas
                    and dict(id='S_stop_stop',name='stop',points=elements['stop']['points']) in areas,
                    'S04 许可区域或停车点投影缺失')
            report.update(traffic_map=digest_file(mapped),projected=areas)
        else:
            require(mapped==source and areas is None,'S04 未声明的区域投影')
        positions = s04.positions(row)
        require(all(s04._pose(task[k+'_pose'],positions[k]['pose']) for k in ('start','goal'))
                and len(task['waypoints'])==int('via' in positions)
                and all(s04._pose(pt,positions['via']['pose']) for pt in task['waypoints']),
                'S04 实际重开点位')
        verify(scene,site,snapshot)
        sealed = self.editor.seal(scene,snapshot,binding)
        opened = self.editor.restore(sealed.digest)
        saved = opened.configuration
        require(digest(saved)==digest(dict(schema=2,snapshot=snapshot,binding=binding)),'S04 封存内容变化')
        s04.native_site(site,opened,row)
        verify(opened,site,saved['snapshot'])
        actual = dict(saved['snapshot'],native_scene_digest=scene.digest,scene_digest=sealed.digest)
        manifest = dict(snapshot=actual,binding=binding,record=True)
        path = materialize(opened,self.root/'load'/str(n),manifest)
        require(loaded_inputs(path)==manifest['loaded_inputs'],'S04 加载文件变化')
        try:
            info = s04.validate(actual,binding,row)
        except ValueError as exc:
            require(report['blockers'] and '接入未完成' in str(exc),'S04 专属验证失败 '+str(exc))
            state = '加载文件已核对，通道待核实'
        else:
            require(not report['blockers'] and info['s04']==report['script'],'S04 未接入条件获准')
            state = '加载文件及候选配置已核对'
        return dict(report,file_check=state,sealed=sealed.digest,loaded=digest(manifest['loaded_inputs']))


def check(*,traces=False):
    rows,config = sources()
    with TemporaryDirectory(prefix='s04-check-') as folder:
        workspace = Workspace(Path(folder),config)
        records = [workspace.exercise(n,row) for n,row in rows.items()]
        require(len(workspace.sites)==8 and len(records)==41 and
                len({v for r in records for v in r['slots']})==123,'S04 组数、场地或位置')
    if traces:
        from representative_s04_probe import inspect_scripts
        for record in records:
            record['offline'] = inspect_scripts(rows[record['first']])
    return dict(version='Q28-R1',plan=PLAN,selection=s04.SELECTION,preflight=PREFLIGHT,
                scope='临时场景文件与离线脚本。引擎与算法未加载，无正式调度、P1 接收回执或正式结果。',
                positions=123,formal_executed=0,
                files=Counter(x['file_check'] for x in records),records=records)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description='临时目录核验 S04 选样场景，不启动仿真服务')
    parser.add_argument('--traces',action='store_true',help='另用参考位姿逐帧复核动态脚本')
    args = parser.parse_args()
    print(json.dumps(check(traces=args.traces),ensure_ascii=False,allow_nan=False,indent=2))
