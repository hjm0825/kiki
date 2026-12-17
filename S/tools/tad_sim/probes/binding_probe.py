"""Exercise a manually edited scene against both pinned SDK members."""
import json
import uuid

from timing import wait_until


def probe(control):
    previous = control.selected_pair()
    args = dict(scene_id=2, ego='Ego_001', defaults_revision=0)
    control.scene_config(dict(args, action='create', request_id='new', revision=0))
    base = 'c1_control/lookahead_base'
    gp = 'route_planner_node/route_planner.d_line'
    control.scene_config(dict(args, action='save', request_id='edit', revision=1,
                              changes=dict(control=dict(values={base: .6}), planning=dict(values={gp: 3.2}))))
    token = uuid.uuid4().hex
    request = dict(mode='manual', request_id=token, scene_id=2, revision=2)
    prepared = control.prepare_v2(request)
    assert control.prepare_v2(request) == prepared
    job = control.sessions[token]
    control.start(dict(token=token))
    try:
        wait_until(control, job, 5000)
    finally:
        control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    folder = control.runs/token
    native = json.loads((folder/'sdk-members.json').read_bytes())
    live = json.loads((folder/'module-readback.json').read_bytes())
    check = live['parameters']
    assert not live['differences'] and check[base] == .6 and check[gp] == 3.2
    assert control.selected_pair() == previous
    assert live['token'] == token and all(row['token'] == token for row in native.values())
    dispatch = next(row['sdk_ms'] for row in map(json.loads, (folder/'navigation-stages.jsonl').read_text().splitlines())
                    if row['event'] == 'dispatched')
    assert dispatch > live['sdk_ms']
    return dict(token=token, roles={k: v['identity']['version'] for k, v in native.items()},
                checked=len(check), qos=len(live['qos']), differences=live['differences'],
                overrides={gp: check[gp], base: check[base]}, verified_ms=live['sdk_ms'],
                dispatched_ms=dispatch, restored=True)
