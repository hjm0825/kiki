#include "routing_detail.hpp"

namespace p2::product {
namespace {
using namespace route_detail;
void check_request(const RoadNetwork& net,const RoutingRequest& r,const Vehicle& v,std::int64_t now) {
    const auto map=validate_network(net);
    require(map.ok,map.reason);
    require(valid(r.context) && named(r.request_id) && valid(r.measured_start),"invalid_request");
    require(r.stamp_ns>=0 && r.stamp_ns<=now && now<r.expires_ns,"request_expired");
    require(r.context.map==net.graph.map && r.context.scene==net.graph.scene,"map_or_scene_changed");
    require(valid(v) && positive(std::tan(v.steer_limit_rad)/v.wheelbase),"invalid_vehicle");
    require(r.chassis==10 || r.chassis==20,"unknown_chassis");
    require(!r.controls.empty() && (!r.requires_vehicle_filter || r.vehicle_filter),"vehicle_check_required");
    require(!r.reverse_cap || positive(*r.reverse_cap),"invalid_reverse_cap");
    require(r.method==SearchMethod::Dijkstra || r.method==SearchMethod::AStar,"unsupported_search");
    require(r.input>=RouteInput::Network && r.input<=RouteInput::Replan,"unsupported_request_type");
    const auto weights=score(r.policy,{},r.custom_weights);
    require(weights.status.ok,weights.status.reason);
    require(finite_nonnegative(r.snap_m) && r.snap_m<=.15 && positive(r.start_turn_rad) &&
            r.start_turn_rad<=pi && positive(r.turn_rad) && r.turn_rad<=pi &&
            positive(r.split_rad) && r.split_rad<=pi && positive(r.spacing_m) && r.spacing_m<=.25,
            "invalid_routing_parameters");
    require(!r.targets.empty() && r.targets.size()<=256,"missing_or_excessive_targets");
    require(r.targets.back().mandatory && !r.targets.back().reorderable,"endpoint_must_be_fixed");
    std::set<std::string> ids;
    for (const auto& t : r.targets) {
        require(named(t.id) && ids.insert(t.id).second,"duplicate_or_missing_target:"+t.id);
        require(valid(t.pose) && finite_nonnegative(t.position_tolerance) &&
                finite_nonnegative(t.yaw_tolerance) && t.yaw_tolerance<=pi &&
                t.action>=TargetAction::Pass && t.action<=TargetAction::Finish,
                "invalid_target:"+t.id);
        require(t.action!=TargetAction::Finish || &t==&r.targets.back(),"premature_finish:"+t.id);
    }
    for (const auto& t : r.targets)
        for (const auto& dependency : t.prerequisites)
            require(dependency!=t.id && ids.count(dependency),"unknown_dependency:"+t.id);
    if (r.observation) {
        const auto& x=*r.observation;
        require(x.map==net.graph.map && x.stamp_ns>=0 && x.stamp_ns<=now && now<x.expires_ns &&
                x.transform_valid && x.transform_ns==x.stamp_ns,"stale_or_unaligned_observation");
    }
}
void check_history(const RoutingRequest& r) {
    if (r.input==RouteInput::Rejoin || r.input==RouteInput::Replan)
        require(r.history.has_value(),"committed_history_required");
    if (!r.history) {
        require(!r.committed_delivery,"uncommitted_history");
        return;
    }
    const auto& h=*r.history;
    const auto& s=h.summary;
    auto expected=r.context;
    expected.route=s.context.route;
    expected.segment=s.context.segment;
    require(valid(s.context) && expected==s.context && h.commit && named(s.request_id) &&
            named(s.digest) && s.context.route!=r.context.route && s.request_id!=r.request_id,
            "committed_context_mismatch");
    const auto segment=std::find_if(s.segments.begin(),s.segments.end(),
        [&](const auto& v){return h.segment==v.id;});
    require(segment!=s.segments.end() && h.progress_s>=segment->begin_s && h.progress_s<=segment->end_s,
            "invalid_committed_progress");
    if (r.input!=RouteInput::Rejoin) return;
    require(r.committed_delivery && verify_delivery(*r.committed_delivery,s).ok,"unverified_rejoin");
    const auto& d=*r.committed_delivery;
    const auto i=static_cast<std::size_t>(segment-s.segments.begin());
    const auto& points=d.points.at(i);
    require(!points.empty(),"empty_rejoin");
    const auto nearest=std::min_element(points.begin(),points.end(),[&](const auto& a,const auto& b) {
        return std::abs(a.s-h.progress_s)<std::abs(b.s-h.progress_s);
    });
    require(distance(nearest->pose,r.measured_start)<=.15 &&
            std::abs(wrap(nearest->pose.yaw-r.measured_start.yaw))<=.14,"rejoin_pose_mismatch");
    std::size_t k=0;
    for (std::size_t j=0; j<d.visits.size(); ++j) {
        if (d.visits[j].s<h.progress_s) continue;
        const auto& old=d.targets[j];
        require(k<r.targets.size() && old.id==r.targets[k].id && old.action==r.targets[k].action &&
                distance(old.pose,r.targets[k].pose)<=eps &&
                std::abs(wrap(old.pose.yaw-r.targets[k].pose.yaw))<=eps,"rejoin_targets_mismatch");
        ++k;
    }
    require(k==r.targets.size(),"rejoin_targets_mismatch");
}
} // namespace

RoutingResult plan(const RoadNetwork& net,const RoutingRequest& r,const Vehicle& v,
                   const std::vector<RoadBlockage>& closures,std::int64_t now) {
    RoutingResult result;
    result.summary.context=r.context;
    result.summary.request_id=r.request_id;
    result.summary.stamp_ns=r.stamp_ns;
    result.summary.expires_ns=r.expires_ns;
    try {
        check_request(net,r,v,now);
        check_history(r);
        for (const auto& b : closures)
            require(b.detected_ns>=0 && b.detected_ns<=now,"invalid_closure_time");
        MapGraph graph(net,r,v,closures);
        graph.build();
        result.excluded=graph.excluded;
        if (r.targets.size()==1 && graph.goals.front().node==graph.start) {
            result.residual_m=distance(r.measured_start,r.targets.front().pose);
            result.residual_rad=wrap(r.targets.front().pose.yaw-r.measured_start.yaw);
            result.status={false,"no_topology:"+r.targets.front().id};
            return result;
        }
        StructuredPath plugin;
        const StructuredPath* structured=nullptr;
        if (r.input==RouteInput::FreePath) {
            require(bool(r.free_path),"free_path_provider_missing");
            const auto provided=r.free_path(plugin);
            require(provided.ok,"free_path_failed:"+provided.reason);
            require(!plugin.poses.empty(),"free_path_empty");
            structured=&plugin;
        } else if (r.input==RouteInput::Structured) structured=&r.path;
        const auto path=structured ? graph.structured(*structured) : graph.ordered();
        graph.consume();
        auto delivery=deliver(graph,path,structured);
        graph.consume();
        result.summary=delivery.summary;
        result.excluded=delivery.excluded;
        result.delivery=std::make_shared<const RouteDelivery>(std::move(delivery));
        result.status={true,"candidate_ready"};
    } catch (const std::invalid_argument& e) { result.status={false,e.what()}; }
      catch (const std::exception& e) { result.status={false,std::string("planning_error:")+e.what()}; }
    return result;
}
} // namespace p2::product
