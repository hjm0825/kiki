"""Q22.14 的车辆类型、停因与局部决策输入边界。"""
import base64
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import zlib

from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from probes.formal_wall_gap_check import runtime,wire
from probes.isolated import ROOT
from release_store import digest_file
from view_messages import decode

PREFIX = ROOT/'runs/tad-sim/modules/P1_Planning'
SRC = PREFIX/'source/src/local_decision'
ADAPTER = SRC/'src/dynamic_decision_ros_adapter.cpp'
HEADER = SRC/'include/local_decision/dynamic_decision_interface.hpp'
TOPIC = '/perception/prediction/objects'


def build(folder):
    for path in (ADAPTER,HEADER):
        require(path.read_bytes()==(ROOT.parent/'算法/P1/src/local_decision'/path.relative_to(SRC)).read_bytes(),
                '随包与工程 LD 不同')
    src = ADAPTER.read_text()
    i = src.index('std::uint64_t SourceStampNs(')
    (folder/'stamp.inc').write_text(src[i:src.index('\n}',i)+2])
    j = src.index('void DynamicDecisionRosAdapter::OnDynamicPerception(')
    k = src.index('DynamicDecisionPerceptionInput converted;',j)
    l = src.index('std::lock_guard',k)
    require(src.count('void DynamicDecisionRosAdapter::OnDynamicPerception(')==1 and
            'cached_.perception = std::move(converted);' in src[l:l+150],'LD 转换入口变化')
    (folder/'convert.inc').write_text(src[k:l])
    ros = Path('/opt/ros/humble')
    exe = folder/'vehicle'
    args = ['g++','-std=c++17','-O0','-I',folder,'-I',SRC/'include']
    for root in (PREFIX/'install',ros):
        args.extend('-I'+str(p) for p in sorted((root/'include').iterdir()) if p.is_dir())
    subprocess.run([*args,Path(__file__).with_name('formal_ld_vehicle.cpp'),'-L',PREFIX/'install/lib','-L',ros/'lib',
                    '-lperception_fuse_msgs__rosidl_typesupport_cpp','-lrclcpp','-lrcutils',
                    '-lrmw','-o',exe],check=True,timeout=120)
    return exe


def capture(obj,shape,path):
    from adapter.tad_ros_runtime import TadRosRuntime
    node = runtime(shape)
    frames = {t:[] for t in (TOPIC,'/occupancy_grid','/segmented_cloud_pure')}
    node.pub = {t:NS(publish=v.append) for t,v in frames.items()}
    node.sim_ms,node.state = 22000,NS(x=180.,y=400.,yaw=0.,speed=0.)
    TadRosRuntime._traffic(node,None,[obj])
    obs = node.observation
    require(not node.collision and all(len(v)==1 for v in frames.values()),'消息数或接触')
    hashes = {k:wire(k,22000,obs['cdr_zlib'][k],v[0])[0] for k,v in frames.items()}
    path.write_bytes(zlib.decompress(base64.b64decode(obs['cdr_zlib'][TOPIC],validate=True)))
    item, = decode(obs,{},22000)['objects']
    require(item['id']==obj['id'] and item['kind']=='vehicle' and len(item['prediction'])==101,
            '车辆类别、编号或预测数量')
    return item,hashes


def parsed(line,item,*,ms=22000):
    fields = line.split()
    require(len(fields)==209 and fields[:3]==[str((ms+1000)*1000000),'map',str(item['id'])],'LD 时钟、编号或预测数')
    values = [float(x) for x in fields[3:]]
    require(values[:4]==[item[k] for k in ('x','y','length','width')] and
            values[4:]==sum(item['prediction'],[]),'LD 目标转换')
    return dict(id=fields[2],stamp_ns=int(fields[0]),frame=fields[1],geometry=values[:4],
                predictions=101,first=values[4:6],last=values[-2:],digest=digest(fields))


def check(closed,source):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    data = json.loads(source.read_bytes())
    require(data['source']==closed.name and data['plan']==PLAN and data['formal_executed']==0,'邻道参考来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    shape = frozen_car()['envelope_m']
    records = []
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        exe = build(d)
        for i,row in enumerate(rows):
            if row['clause']!='Q22.14':
                continue
            ref, = [v for v in data['records'] if v['cid']==digest(row)]
            obj = ref['lead']
            require(obj['speed']==0 and obj['source_ms']==22000 and obj['kind']=='vehicle'
                    and row['params']['world_failure'] and 'world_failure' not in obj,'故障车参考')
            # 只对照目标字段，不声称邻车或故障输入已被正式投放。
            inputs = [obj,dict(obj,world_failure=True),dict(obj,speed=1.)]
            captures = [capture(o,shape,d/str(j)) for j,o in enumerate(inputs)]
            output = subprocess.run([exe,d/'0',d/'1',d/'2'],check=True,capture_output=True,text=True)
            received = [parsed(line,v[0]) for line,v in zip(output.stdout.splitlines(),captures,strict=True)]
            a,b,c = [v[1] for v in captures]
            require(a==b and a[TOPIC]!=c[TOPIC] and received[0]==received[1] and
                    received[0]['first']==received[0]['last']==received[2]['first'] and
                    abs(received[2]['last'][0]-received[2]['first'][0]-10.)<1e-8,'车辆标记或恢复速度对照')
            records.append(dict(cid=digest(row),positions=ref['positions'],messages=[a,b,c],converted=received))
    require(len(records)==4,'故障车范围')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,reference=digest(data),
                adapter=digest_file(ADAPTER),header=digest_file(HEADER),
                scope='只给传感器单辆前车，分别原样、附加评价标记、速度改为 1 m/s。无节点，无故障注入。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2])),ensure_ascii=False,indent=2))
