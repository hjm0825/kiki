"""Small read-only extracts from the already subscribed P1/C1 outputs."""
import math


def decision(msg, origin):
    b, scene = msg.behavior_decision, msg.scene_recognition
    route, roads = msg.local_route_context, msg.map_element_context
    path = msg.global_path_summary
    junction, narrow = scene.intersection_info, scene.narrow_passage_info
    env, risk = msg.environment_context, scene.environment_risk_info
    limits = []
    if route.path_match_valid and roads.map_element_valid:
        for item in roads.speed_limits:
            if item.start_s_on_global_path <= route.matched_s <= item.end_s_on_global_path:
                limits.append(dict(name=item.speed_limit_id, value=item.speed_limit))
    return dict(sdk_ms=round(msg.header.timestamp*1000)-origin, seq=msg.header.seq,
                valid=b.decision_valid, reason=b.decision_reason, behavior=b.behavior_type,
                yields=[dict(object=d.obstacle_id,safe_distance=d.safe_distance)
                        for d in msg.obstacle_decision_list.decisions if d.need_yield and not d.ignore],
                target=b.target_speed, object=b.target_obstacle_id, stop=b.need_stop,
                stop_distance=b.stop_distance, maximum=msg.planner_constraint.max_speed,
                # move_base sets remaining_length to the full path length.
                remaining=(path.total_length-route.matched_s
                           if path.path_valid and route.path_match_valid and path.global_path_id
                           and route.global_path_id==path.global_path_id and 0<=route.matched_s<=path.total_length
                           else None),
                matched_s=route.matched_s if route.path_match_valid else None, roads=limits,
                road_valid=route.path_match_valid and roads.map_element_valid,
                road_error=roads.map_element_failure_reason if not roads.map_element_valid else '',
                intersection=junction.junction_id if junction.is_intersection_scene and junction.need_stop else None,
                line_distance=junction.distance_to_stop_line, narrow=narrow.is_narrow_passage and narrow.need_stop,
                conflict=narrow.dynamic_conflict_object_id, pedestrian=narrow.pedestrian_conflict,
                weather_valid=env.environment_valid, weather_risk=risk.has_environment_risk,
                weather_ratio=risk.speed_limit_ratio if risk.has_environment_risk and env.environment_valid else None,
                weather='severe_weather' if env.severe_weather else
                        'slippery' if env.slippery_road or env.weather_type in (2,3,6) else
                        'low_visibility' if env.low_visibility or env.weather_type==4 else None)


def clean(data):
    if isinstance(data, dict):
        return {key:clean(v) for key,v in data.items()}
    if isinstance(data, list):
        return [clean(v) for v in data]
    return None if isinstance(data,float) and not math.isfinite(data) else data


class Outputs:
    def __init__(self, origin):
        self.origin = origin
        self.ld = None
        self.statuses = {}

    def receive(self, msg):
        value = decision(msg,self.origin)
        if not self.ld or value['sdk_ms'] >= self.ld['sdk_ms']:
            self.ld = clean(value)

    def tracker(self, sample):
        key = (sample.get('scene_epoch'),sample.get('task_id'),sample.get('sequence'))
        self.statuses[key] = clean(sample)
        if len(self.statuses)>64:
            del self.statuses[next(iter(self.statuses))]

    def sample(self, runtime, cmd, steer):
        key = (runtime.epoch,runtime.task,cmd.source_sequence)
        tracker = self.statuses.get(key) if cmd.accepted else None
        at = runtime.attempt_ms
        ld = self.ld if self.ld and at is not None and at <= self.ld['sdk_ms'] <= runtime.sim_ms else None
        recent = runtime.tracker
        if (recent.get('scene_epoch')!=runtime.epoch or recent.get('task_id')!=runtime.task or
                not isinstance(recent.get('sim_time'),(float,int)) or
                not 0 <= runtime.sim_ms+self.origin-round(recent['sim_time']*1000) <= 500):
            recent = None
        return dict(ld=ld, tracker=tracker, recent_tracker=clean(recent), steer_deg=steer, attempt_sdk_ms=at,
                    stage_received=runtime.stage_received, clock_origin_ms=self.origin)
