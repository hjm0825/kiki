"""Require actual native descendants and effective ROS values before goal dispatch."""
import json
import os
import time

from .process_evidence import evidence

PLANNERS = ('route_map_server/route_map_server', 'route_planner/route_planner_node',
            'move_base/move_base', 'local_decision/local_decision_node',
            'local_path_planner/local_path_planner')


def check_processes(root, role, member, registration):
    name = member['identity']['registration']
    if registration['registration'] != name:
        raise ValueError(f'{role} 进程注册名不匹配')
    prefix = (root/'runs/tad-sim/modules'/name/'install').resolve()
    expected = PLANNERS if role == 'planning' else (name.lower()+'/tracker',)
    records = evidence(registration['pid'], prefix)
    if sorted(r['entry'] for r in records) != sorted(str(prefix/'lib'/n) for n in expected):
        raise ValueError(f'{role} 进程数量或实际入口与固定版本不同')
    if role == 'planning' and any(r['entry'] != r['executable'] for r in records):
        raise ValueError('实际规划程序路径异常')
    if role == 'control' and not any(
            p.startswith(str(prefix)+'/') and 'typesupport' in p for p in records[0]['libraries']):
        raise ValueError('控制进程未加载所选版本的消息库')
    return records


def differences(expected, actual):
    return {k: dict(expected=expected.get(k), actual=actual.get(k))
            for k in sorted(actual.keys() | expected.keys())
            if k not in actual or k not in expected or type(expected[k]) is not type(actual[k])
            or expected[k] != actual[k]}


def readback(runtime):
    from rcl_interfaces.srv import GetParameters, ListParameters
    from rclpy.parameter import parameter_value_to_python

    run = runtime.run_dir
    tracker = runtime.binding['control']['identity']['launch_package']
    expected = {'route_map_server/map_file': str(runtime.map_file),
                'route_planner_node/route_planner.glog_dir': str(run/'glog'),
                'route_planner_node/diagnostics.scene_epoch': runtime.epoch,
                tracker+'/task_id': run.name, tracker+'/scene_epoch': runtime.epoch}
    for role in ('planning', 'control'):
        member = runtime.binding[role]
        registration = json.loads((run/(role+'-registration.json')).read_bytes())
        processes = check_processes(runtime.root, role, member, registration)
        if role=='planning' and runtime.binding.get('weather',{}).get('effects',{}).get('algorithm'):
            from .launch_parameters import WEATHER_REMAP, WEATHER_TOPIC
            remapped = [p['entry'] for p in processes if WEATHER_REMAP in p['argv']]
            readers = runtime.node.get_subscriptions_info_by_topic(WEATHER_TOPIC)
            writers = runtime.node.get_publishers_info_by_topic(WEATHER_TOPIC)
            if (len(remapped)!=1 or not remapped[0].endswith('/local_decision_node')
                    or [r.node_name for r in readers]!=['local_decision_node']
                    or [w.node_name for w in writers]!=['tad_t100_runtime']
                    or any(r.node_name=='local_decision_node' for r in
                           runtime.node.get_subscriptions_info_by_topic('/environment/context'))):
                raise ValueError('LD 天气输入未隔离或发布来源冲突')
        (run/(role+'-processes.json')).write_text(json.dumps(processes, ensure_ascii=False))
        if member['values'].keys() & expected.keys():
            raise ValueError('模块覆盖了任务注入参数或其他模块的参数')
        expected.update(member['values'])

    deadline = time.monotonic()+15

    def call(target, path, service, **args):
        name = '/'+target+'/'+path if target else '/'+path
        client = runtime.node.create_client(service, name)
        try:
            if not client.wait_for_service(timeout_sec=max(0., deadline-time.monotonic())):
                raise RuntimeError('未发现参数服务 '+name)
            future = client.call_async(service.Request(**args))
            runtime.executor.spin_until_future_complete(future, timeout_sec=max(0., deadline-time.monotonic()))
            if not future.done():
                raise RuntimeError('参数回读超时 '+name)
            return future.result()
        finally:
            runtime.node.destroy_client(client)

    actual, qos = {}, {}
    for node in [n.split('/')[1] for n in PLANNERS]+[tracker]:
        names = sorted(call(node, 'list_parameters', ListParameters).result.names)
        values = call(node, 'get_parameters', GetParameters, names=names).values
        if len(names) != len(values) or not names:
            raise ValueError(f'{node} 参数回读缺失')
        for k, v in zip(names, values):
            table = qos if k.startswith('qos_overrides.') else actual
            table[node+'/'+k] = parameter_value_to_python(v)
    diff = differences(expected, actual)
    if runtime.business_id or runtime.traffic_map is not None:
        from route_map_srvs.srv import GetRouteMap
        from site_map import SiteMap, graph_diff, planner_graph
        from .traffic_map import compare
        # GP uses this service with an empty request, not the periodic topic.
        msg = call('', 'callroutemap', GetRouteMap).routemap
        graph = planner_graph(msg)
        discrepancies = {}
        if runtime.business_id:
            site = SiteMap.load(runtime.root/'runs/tad-sim', runtime.business_id)
            discrepancies = graph_diff(site.source, graph)
        compare(msg, runtime.traffic_map, graph, discrepancies)
        (run/'route-map-service.json').write_text(json.dumps(dict(graph=graph, differences=discrepancies)))
        if discrepancies:
            raise ValueError('规划地图服务回读不一致 '+', '.join(discrepancies))
    report = dict(token=run.name, epoch=runtime.epoch, sdk_ms=runtime.sim_ms, parameters=actual,
                  qos=qos, differences=diff)
    path = run/'module-readback.json'
    pending = path.with_suffix('.tmp')
    pending.write_text(json.dumps(report, allow_nan=False))
    os.replace(pending, path)
    if diff:
        raise ValueError('发车参数与实际加载不同 '+', '.join(diff))
