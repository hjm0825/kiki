"""Passive P1 map context observation on the existing straight calibration fixture."""
import json
from pathlib import Path
import subprocess
import time


def probe(control,app):
    from straight import fixture
    from roads_probe import probe as drive
    from business_map import BusinessMap
    out=control.root.parent
    model=BusinessMap.read(fixture(out))
    command=['bash','-ec','''
        source /opt/ros/humble/setup.bash
        prefix="$PWD/runs/tad-sim/modules/P1_Planning/install"
        COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
        exec /usr/bin/python3 -B tools/tad_sim/probes/permission_probe.py
    ''']
    with (out/'observer.log').open('wb') as log:
        proc=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT)
        try:
            result=drive(control,app,calibration=model)
        finally:
            (out/'observer.stop').touch()
            proc.wait(timeout=10)
    if proc.returncode:
        raise RuntimeError('检查 observer.log')
    received=json.loads((out/'context.json').read_bytes())
    assert received['widths'] and received['rules']
    return dict(result=result,observed=received,source=model.edges['straight']['properties'])


if __name__=='__main__':
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from ld_local_decision_output_msgs.msg import RoadWidthContextMsg,MapElementContextMsg
    rclpy.init()
    node=rclpy.create_node('observe_map_context')
    widths,rules=[],[]
    def width(msg):
        if msg.road_width_valid:
            widths.append((msg.left_available_width,msg.right_available_width,msg.matched_road_width))
    def rule(msg):
        if msg.map_element_valid:
            for lane in msg.lane_boundaries:
                rules.append((lane.lane_id,lane.lane_width,lane.lane_change_left_allowed,lane.lane_change_right_allowed))
    topics=['/map/road_width_context','/map/map_element_context']
    node.create_subscription(RoadWidthContextMsg,topics[0],width,qos_profile_sensor_data)
    node.create_subscription(MapElementContextMsg,topics[1],rule,qos_profile_sensor_data)
    out=Path.cwd().parent
    end=time.monotonic()+130
    publishers={k:set() for k in topics}
    while not (out/'observer.stop').exists() and time.monotonic()<end:
        rclpy.spin_once(node,timeout_sec=.2)
        for k in topics:
            publishers[k].update(x.node_name for x in node.get_publishers_info_by_topic(k))
    (out/'context.json').write_text(json.dumps(dict(widths=sorted(set(widths)),rules=sorted(set(rules)),
        count=[len(widths),len(rules)],publishers={k:sorted(v) for k,v in publishers.items()})))
    node.destroy_node()
    rclpy.shutdown()
