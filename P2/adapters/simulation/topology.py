"""M03 从完整业务图验证单向边内部两点之间无有向通路，不依赖 GP 裁剪子图。"""

from collections import defaultdict, deque
from business_map import BusinessMap, canonical, sha


def disconnected(site, start_key, goal_key):
    """两点须位于各自正向边内部。返回可复算证据，连通或证据不全则拒绝。"""
    if (not isinstance(start_key, str) or not isinstance(goal_key, str)
            or not start_key or not goal_key or start_key == goal_key):
        raise ValueError('需要两个不同的单向路段')
    try:
        manifest, audit, source = site.manifest, site.audit, site.source
        bundle_id = site.bundle.identity
        # 从登记原件重新构造，不允许传入漏边子图、混用不同场地图或方向审计。
        model = BusinessMap(source.raw, source.supplement)
        if (bundle_id != manifest['bundle_id']
                or bundle_id != sha(canonical({k: v for k, v in manifest.items() if k != 'bundle_id'}))
                or model.identity != manifest['source_id']
                or model.source_sha256 != manifest['map_sha256']
                or model.supplement_sha256 != manifest['config_sha256']
                or model.nodes != source.nodes or model.references != source.references
                or sha(canonical(audit)) != manifest['audit_sha256']):
            raise ValueError('业务图、场地或导出审计身份不一致')
        refs, mapping = model.references, audit['mapping']
        if set(mapping) != set(refs) or start_key not in refs or goal_key not in refs:
            raise ValueError('路网审计未覆盖全部道路或指定端点')
        outgoing, incoming = defaultdict(list), defaultdict(list)
        topology = []
        for key, ref in sorted(refs.items()):
            u, v = ref['start'], ref['end']
            grant = ref['permissions']
            if (u not in model.nodes or v not in model.nodes or u == v
                    or model.nodes[u] != ref['points'][0] or model.nodes[v] != ref['points'][-1]):
                raise ValueError('路段端点缺失或不一致：' + key)
            if (ref['direction'] != 108 or mapping[key]['direction'] != 108
                    or grant['forward']['code'] != 3 or grant['reverse']['code'] != 0):
                raise ValueError('无法证明单向通行：' + key)
            outgoing[u].append(key)
            incoming[v].append(key)
            topology.append([key, u, v, ref['direction']])
        # 即使有宽度或借道告警，也保留所有边。不能因限制而错误判定拓扑不通。
        for key, ref in refs.items():
            if (sorted(mapping[key]['predecessor']) != incoming[ref['start']]
                    or sorted(mapping[key]['successor']) != outgoing[ref['end']]):
                raise ValueError('原生审计与业务图转接关系不符：' + key)
    except (AttributeError, KeyError, TypeError, IndexError) as exc:
        raise ValueError('缺少完整场地、道路方向或连接证据') from exc

    start_exit = refs[start_key]['end']
    goal_entry = refs[goal_key]['start']
    visited = {start_exit}
    queue = deque([start_exit])
    while queue:
        u = queue.popleft()
        if u == goal_entry:
            raise ValueError(f'完整业务图存在有向通路：{start_key} → {goal_key}')
        for key in outgoing[u]:
            v = refs[key]['end']
            if v not in visited:
                visited.add(v)
                queue.append(v)
    return dict(method='full_forward_graph_bfs_v1', bundle_id=bundle_id, source_id=model.identity,
                audit_sha256=manifest['audit_sha256'], topology_sha256=sha(canonical(topology)),
                node_count=len(model.nodes), edge_count=len(refs), start_key=start_key,
                goal_key=goal_key, start_exit=start_exit, goal_entry=goal_entry,
                goal_predecessors=incoming[goal_entry], reachable=False,
                reachable_count=len(visited), reachable_nodes=sorted(visited))
