#include "routing_detail.hpp"

namespace p2::product::route_detail {
namespace {
std::size_t index(const std::vector<double>& stations, double s) {
    const auto it=std::lower_bound(stations.begin()+1,stations.end(),s);
    return std::min(static_cast<std::size_t>(it-stations.begin()),stations.size()-1);
}
void describe(Arc& a, const RoutingRequest& req, const Vehicle& vehicle, double curvature_limit) {
    const auto& e = *a.edge;
    const auto& t = a.traits;
    a.cap = std::min(e.speed_limit,vehicle.max_speed);
    a.limit_source = e.speed_limit <= vehicle.max_speed ? "road" : "vehicle";
    if (t.reverse && req.reverse_cap && *req.reverse_cap < a.cap) {
        a.cap = *req.reverse_cap;
        a.limit_source = "reverse_cap";
    }
    double left = t.reverse ? vehicle.right : vehicle.left;
    double right = t.reverse ? vehicle.left : vehicle.right;
    a.clearance = std::min(e.left-left,e.right-right);
    for (const auto& w : t.widths)
        a.clearance=std::min({a.clearance,w.left-left,w.right-right});
    const auto& points = e.center;
    a.stations.push_back(0.);
    for (std::size_t i=1; i<points.size(); ++i) {
        a.length += distance(points[i-1],points[i]);
        a.stations.push_back(a.length);
        a.headings.push_back(bearing(points[i-1],points[i],t.reverse));
        if (i<2) continue;
        const double angle=std::abs(wrap(a.headings[i-1]-a.headings[i-2]));
        if (angle > req.turn_rad || 2*angle > curvature_limit*(a.length-a.stations[i-2]))
            a.blocked="curve_infeasible";
    }
    a.splits.emplace(0.,e.from);
    a.splits.emplace(a.length,e.to);
    if (e.closed) a.blocked="road_closed";
    else if (req.forbidden.count(t.source_id) || req.forbidden.count(e.id)) a.blocked="access_denied";
    else if (t.chassis && t.chassis != req.chassis) a.blocked="chassis_incompatible";
    else if (t.reverse && !req.can_reverse) a.blocked="reverse_unsupported";
    else if (!req.controls.count(t.control)) a.blocked="control_unsupported";
    else if (t.planner == 3) a.blocked="pathfile_not_supported";
    else if (t.planner == 1 && req.input != RouteInput::FreePath) a.blocked="free_path_provider_required";
    else if (t.planner != 0 && t.planner != 1) a.blocked="unsupported_plan_type";
    else if (a.clearance < 0.) a.blocked="insufficient_width";
    else if (req.vehicle_filter) {
        const auto checked=req.vehicle_filter(e,t);
        if (!checked.ok) a.blocked="vehicle_filter:" + checked.reason;
    }
}
} // namespace

Pose Arc::at(double s) const {
    const auto i=index(stations,s);
    const auto& a=edge->center[i-1];
    const auto& b=edge->center[i];
    const double t=std::clamp((s-stations[i-1])/(stations[i]-stations[i-1]),0.,1.);
    // Interpolate heading across chord midpoints including the +/- pi seam.
    const auto tangent = [&](std::size_t j) {
        const auto n=headings.size();
        if (n==1) return headings[0];
        const auto next=std::clamp(j, std::size_t{1}, n-1);
        const double delta=wrap(headings[next]-headings[next-1]);
        const double h=delta*(stations[next]-stations[next-1])/(stations[next+1]-stations[next-1]);
        if (!j) return wrap(headings.front()-h);
        if (j==n) return wrap(headings.back()+(delta-h));
        return wrap(headings[next-1]+h);
    };
    const double yaw=tangent(i-1);
    return {a.x+t*(b.x-a.x),a.y+t*(b.y-a.y),wrap(yaw+t*wrap(tangent(i)-yaw))};
}

Projection Arc::project(const Pose& p) const {
    Projection result;
    const auto& points=edge->center;
    for (std::size_t i=1; i<points.size(); ++i) {
        const auto& a=points[i-1];
        const double dx=points[i].x-a.x,dy=points[i].y-a.y,len=stations[i]-stations[i-1];
        const double raw=((p.x-a.x)*dx+(p.y-a.y)*dy)/len;
        const double z=std::clamp(raw,0.,len);
        const double error=std::hypot(p.x-a.x-z*dx/len,p.y-a.y-z*dy/len);
        if (error>=result.error) continue;
        result={((p.y-a.y)*dx-(p.x-a.x)*dy)/len,stations[i-1]+z,error,
                (i==1 && raw < -eps) || (i+1==points.size() && raw > len+eps)};
    }
    return result;
}
std::string Arc::restriction(double a,double b) const {
    if (!blocked.empty()) return blocked;
    const double x=fraction(a),y=fraction(b);
    for (const auto& [start,end] : closures)
        if (std::min(x,y)<end && std::max(x,y)>start) return "confirmed_closure";
    return {};
}

MapGraph::MapGraph(const RoadNetwork& n,const RoutingRequest& r,const Vehicle& v,
                   const std::vector<RoadBlockage>& c)
    : net(n),req(r),vehicle(v),closures(c),curvature_limit(std::tan(v.steer_limit_rad)/v.wheelbase),
      budget(r.search_budget) {}
void MapGraph::consume() {
    require(budget>0,"search_budget_exhausted");
    --budget;
    if (req.cancelled && req.cancelled()) throw std::invalid_argument("cancelled");
}

Location MapGraph::locate(const Pose& p,const std::string& hint,double tolerance,bool committed_start) {
    if (!hint.empty() && !nodes.count(hint)) return {{},"unknown_node:" + hint};
    std::string selected;
    double nearest=std::numeric_limits<double>::infinity();
    for (const auto& [id,position] : nodes) {
        if (!hint.empty() && hint != id) continue;
        const double dist=distance(p,position);
        if (dist <= std::min(req.snap_m,tolerance) && dist < nearest) {
            selected=id;
            nearest=dist;
        }
    }
    // On a committed route, proximity alone must not teleport the axle
    // across a directed split. Prefer its measured interior projection when
    // that fits better. Targets retain their independent node tolerances.
    if (!selected.empty() && (!committed_start || nearest <= eps)) return {selected,{}};
    const Arc* matched=nullptr;
    Projection best;
    for (auto& [id,a] : arcs) {
        (void)id;
        if (!hint.empty() && a.edge->from != hint && a.edge->to != hint) continue;
        const auto proj=a.project(p);
        const auto w=a.width(proj.station);
        if (proj.beyond || proj.error>tolerance || proj.offset>w.left || proj.offset < -w.right) continue;
        if (proj.error<best.error || (proj.error==best.error && matched && !matched->blocked.empty() &&
                                    a.blocked.empty())) {
            best=proj;
            matched=&a;
        }
    }
    if (!selected.empty() && (!matched || best.error+eps >= nearest)) return {selected,{}};
    if (!matched) return {{},"outside_map"};
    const double fraction=matched->fraction(best.station);
    const auto& source=matched->traits.source_id;
    for (const auto& [s,node] : matched->splits)
        if (std::abs(s-best.station)<=eps) return {node,{}};
    selected="@gp-projection-" + std::to_string(nodes.size());
    while (nodes.count(selected)) selected+="-";
    nodes.emplace(selected,matched->at(best.station));
    for (auto& [id,a] : arcs) {
        (void)id;
        if (a.traits.source_id != source) continue;
        const double s=(a.traits.against ? 1.-fraction : fraction)*a.length;
        require(distance(a.at(s),nodes.at(selected))<=eps,"ambiguous_source_projection:" + source);
        a.splits.emplace(s,selected);
    }
    return {selected,{}};
}

void MapGraph::build() {
    for (const auto& node : net.graph.nodes) nodes.emplace(node.id,node.pose);
    std::map<std::string,std::vector<Arc*>> by_source;
    for (const auto& edge : net.graph.edges) {
        consume();
        auto& a=arcs[edge.id];
        a.edge=&edge;
        const auto it=net.traits.find(edge.id);
        if (it != net.traits.end()) a.traits=it->second;
        else {
            a.traits.source_id=edge.id;
            a.traits.road_id=edge.id;
            a.traits.base_width=edge.left+edge.right;
        }
        describe(a,req,vehicle,curvature_limit);
        by_source[a.traits.source_id].push_back(&a);
    }
    for (const auto& area : net.areas) {
        for (const auto& id : area.edges) {
            for (auto* a : by_source.at(id)) {
                if (area.unresolved) a->blocked="unverified_legacy_area:" + area.id;
                else if (area.kind=="forbidden") a->blocked="forbidden_area:" + area.id;
                else a->risk+=1.;
            }
        }
    }
    if (req.observation) {
        for (const auto& id : req.observation->affected) {
            require(by_source.count(id),"unknown_observed_edge:" + id);
            for (auto* a : by_source.at(id)) a->blocked="current_observation";
        }
    }
    std::set<std::string> confirmed;
    for (const auto& event : closures) {
        require(event.map == net.graph.map && by_source.count(event.edge), "closure_mapping_required:" + event.id);
        require(named(event.id) && named(event.reason) && named(event.evidence) &&
                confirmed.insert(event.id).second && event.begin >= 0. &&
                event.begin < event.end && event.end <= 1., "invalid_closure:" + event.id);
        for (auto* a : by_source.at(event.edge)) a->closures.emplace_back(event.begin,event.end);
    }
    const auto from=locate(req.measured_start,req.start,std::max(req.snap_m,.15),
                           req.input==RouteInput::Replan || req.input==RouteInput::Rejoin);
    require(from.error.empty(),"start:" + from.error);
    start=from.node;
    for (const auto& t : req.targets) goals.push_back(locate(t.pose,t.node,t.position_tolerance));
    for (auto& [id,a] : arcs) {
        for (auto it=a.splits.begin(); std::next(it)!=a.splits.end(); ++it) {
            const auto& [begin,u]=*it;
            const auto& [end,v]=*std::next(it);
            const auto blocked=a.restriction(begin,end);
            if (!blocked.empty()) excluded.push_back({id,blocked});
            else {
                next[u].push_back(pieces.size());
                pieces.push_back({&a,begin,end,u,v,{},{}});
            }
        }
    }
}
RouteCost MapGraph::cost(const Piece& step,const Piece* previous) const {
    const auto& a=*step.arc;
    const double turn = previous ?
        std::abs(wrap(previous->arc->at(previous->end).yaw - a.at(step.begin).yaw)) : 0.;
    return {step.span(),step.span()/a.cap,step.span()/(1.+a.clearance)+turn,
            step.span()*a.traits.weight,a.risk*step.span()};
}
std::string MapGraph::transition(const Piece* prev, const Piece& now) const {
    const auto& arc=*now.arc;
    const auto from=arc.at(now.begin);
    if (!prev) {
        if (req.chassis != 10 && std::abs(wrap(from.yaw-req.measured_start.yaw)) > req.start_turn_rad)
            return "initial_heading";
        return {};
    }
    const auto last=prev->arc->at(prev->end);
    if (distance(last,from)>1e-6) return "route_gap";
    const double angle=std::abs(wrap(last.yaw-from.yaw));
    if (angle > req.turn_rad) return "turn_limit";
    if (req.chassis != 10 && 2.*angle > curvature_limit*(prev->span()+now.span())) return "steering_limit";
    if (arc.traits.reverse != prev->arc->traits.reverse && angle>.14) return "shift_pose_discontinuity";
    return {};
}
} // namespace p2::product::route_detail
