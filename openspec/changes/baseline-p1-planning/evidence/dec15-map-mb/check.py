"""核对留档样本完整性。异常也按原始现象断言，不能视为产品行为正确。"""
from pathlib import Path
import json

root = Path(__file__).resolve().parent


def data(name):
    return json.loads((root / (name+'.json')).read_text())


def cases(rows, name):
    matches = [r for r in rows if r['case'] == name]
    assert matches, name
    return matches


for cold in ('empty','missing_features','invalid_json'):
    answer, graph = data('cold-'+cold)
    assert answer['fault']==3001 and not answer['edges']
    assert graph['topic_equals_service'] and graph['counts']==[0,0,0] and graph['mb_loads']==1
    assert ['FAULT',['MAP_LOAD_FAILED']] in graph['diagnostics']

gp = data('map-gp')
g = {r['case']:r for r in gp}
maps = [r for r in gp if 'sha256' in r]
assert len(maps)==15 and all(r['topic_equals_service'] and r['mb_loads']==1 for r in maps)
for old, new in [('initial','broken'), ('recreated','empty'), ('recreated','missing_features')]:
    assert g[new]['sha256']==g[old]['sha256'] and g[new+'_10']['fault']==0
    assert g[new]['active']
assert g['deleted']['counts']==[0,0,0] and g['deleted_10']['fault']==3001
assert g['repaired']['counts']==[3,2,1] and g['missing_endpoint_10']['fault']==3005
assert g['same_node']['frame']=='same_mode' and not g['same_node']['edges']
assert [g[k]['fault'] for k in ('off_start','off_goal','reverse_10')]==[4001,4002,6004]
assert [c[:2] for c in g['reverse_facing_back']['edges']]==[['AB',2],['BC',2]]
assert [c[0] for c in g['parallel_10']['edges']]==['AB2','BC']
assert g['bezier_10']['fault']==0
assert [g['snap_'+x]['edges'][0][2] for x in ('0.099999','0.100000','0.100001')]==[0,0,.100001]
assert [g['yaw_'+x]['fault'] for x in ('0.999999','1.000000','1.000001')]==[0,0,6004]
for x,err in [('1.569999',0),('1.570000',0),('1.570001',6003)]:
    assert [g['turn_'+x+'_'+k]['fault'] for k in ('end','first','via')]==[err,err,0]
assert [r['fault'] for r in gp[:8]]==[2010,0,1002,5006,5006,5006,0,0]
assert g['next']['edges'][0][0]=='BC'
assert len(cases(gp,'multi_park'))==6 and all(r['edges'][-1][3] in (10.,20.) for r in cases(gp,'multi_park'))
for name, ids, xs in [('tsp_all',['B','C'],[10,20]),('tsp_filtered',['B'],[20])]:
    subset = cases(gp,name)
    assert len(subset)==5 and all(r['ids']==ids and r['coordinates']==xs for r in subset)
core = (root/'core.txt').read_text()
for evidence in ('GP2009', 'one_park mode=12 remember=AB result=AB/3','obstacle_x=5 AB 10->1e+13',
                 'obstacle_x=15 BC 10->1e+13','missing_rule mode=10 remember=ABC result=GP7002',
                 'history_after_failure mode=11 remember=ABC result=AB/3 BC/3',
                 'via_D mode=10 remember=ABC result=AD/3 DC/3', 'arc_ccw mode=10 remember=AB result=AB/3',
                 'arc_cw mode=10 remember=AB result=AB/3'):
    assert evidence in core
print('2.1–2.4 地图、GP、TSP 与规则记录齐全，禁区过滤后 5/5 ID 错位')

for case, lengths in dict(join=[402],split=[201,201],back=[201,201],short=[4,201],stop=[198,203],
                         wait=[198,203],locate=[160,81,159],cross=[160,241]).items():
    action, sections, trace = data('segments-'+case)
    assert action['status']==4 and action['finsh']
    assert [s['points'] for s in sections['data']]==lengths
    lines=trace['lines']
    assert lines[2].split()[1:]==lines[3].split()[1:]
    for line in lines[:4]:
        for seg in line.split()[1:]:
            assert len(set(seg.split(',')[:7]))==1
    assert int(lines[4].split()[1])==sum(int(c.split(',')[0]) for c in lines[1].split()[1:])
    assert [int(r.split()[3]) for r in lines if r.startswith('input') and r.split()[5]=='1']==list(range(len(lengths)))
    if case in ('wait','stop','locate','cross'):
        assert all('released_by' in s for s in sections['data'][:-1])
    if case=='wait':
        assert sections['data'][0]['to_next_ms']>=2900
    if case=='back':
        assert sections['data'][1]['direct']==2
print('3.1 八组分段、四份路径、逐点长度、首帧与放行已核对')

bridge = data('bridge')
b = {r['case']:r for r in bridge}
assert b['unreachable']['feedback']==[2,21] and not b['unreachable']['finsh']
assert b['cancel']['status']==5 and not b['cancel']['finsh']
for key in ('same_mode','near_goal','success_after_cancel','timeout_retry','new_path'):
    assert b[key]['status']==4 and b[key]['finsh']
assert [b[k]['has_curve'] for k in ('failed_replan_next','success_replan_next','normal_replacement',
                                    'after_timeout','after_cancel')]==[False,True,False,True,True]
assert b['missing']['nav']==9 and not b['missing']['decider'] and b['missing']['latency_ms']>=470
assert b['late']['nav']==0 and b['late']['decider']==1
trace = (root/'bridge.trace').read_text().splitlines()
assert 'keep 0 0' in trace and 'timeout 9' in trace
assert [row.split()[3:] for row in trace if row.startswith(('goal ','consume '))][:4]==[
    ['0','1001','0','8'],['1','1000','1','0'],['1','1003','0','0'],['0','1004','0','8']]
events=(root/'events.log.txt').read_text()
for marker in ('same_mode,','goal is close','replan failed, keep','replan failed, will','obs wait over'):
    assert marker in events
print('3.2、3.3 Action、两种跨锁混帧、丢帧、取消和重规划已核对')

city=data('city')
assert city[0]['double_zero']==city[0]['edges']==20824
assert city[1]['fault']==0 and city[3]['lanes']==[[0],[0]] and city[3]['count']>0
assert not city[2]['width'][0] and not city[2]['elements'][0]
assert b['status']['width']==[True,7.,''] and b['status']['elements'][0]
assert (root/'width.txt').read_text().count('PASS')==9
assert b['grid_missing']['ld_input']==[] and not b['grid_missing']['valid']
assert b['grid_base_link']['ld_input']==[[-.5,2.5],[-.5,3.5],[-.5,4.5]]
assert all(b[k]['lp'].endswith('0 0 0 0 255') for k in ('grid_base_link','grid_missing'))
assert [r['bridge'][0] for r in cases(bridge,'status')]==[0,0,0,0,1,1,2,2,2,2]
for r in bridge:
    if r.get('error') in (3,4,14,18):
        assert r['nav']==r['error'] and r['bridge'][1:]==[0,False]
assert b['empty_route']['ld'][:3]==[False,0,True] and b['recovered']['ld'][:3]==[True,0,False]
assert b['new_path_stale']['speed']==.125 and b['new_path_stale']['narrow']
assert b['error3_terminal']['feedback'][-1]==22 and b['obstacle_replan']['has_curve']
print('3.4、3.6 城区、栅格、失配、旧窄道帧和错误码已核对')

health = data('health')
snapshots = cases(health,'health')
beats = cases(health,'heartbeat')
assert len({r['pid'] for r in snapshots+beats})==1
assert len(cases(health,'missing'))==5 and all(r['nav']==9 and r['decider']==0 for r in cases(health,'missing'))
active = [h['mono_ns'] for h in snapshots if h['result']=='DEPENDENCY_TIMEOUT'
          and any(i[:3]==['MB','9',True] for i in h['issues'])]
assert any(min(active)<=h['received_ns']<=max(active) for h in beats)
assert snapshots[-1]['health']=='OK'
print('S25 同进程心跳与活跃 MB/9 重叠，恢复到 OK')
