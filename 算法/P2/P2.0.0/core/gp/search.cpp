#include "routing_detail.hpp"

#include <queue>

namespace p2::product {
using namespace route_detail;

PolicyScore score(RoutePolicy policy, const RouteCost& cost, const RouteCost& custom) {
    RouteCost w;
    switch (policy) {
    case RoutePolicy::Distance: w.distance=1.; break;
    case RoutePolicy::Time: w.time=1.; break;
    case RoutePolicy::Passage: w.passage=1.; break;
    case RoutePolicy::Combined: w={1.,1.,1.,1.,1.}; break;
    case RoutePolicy::Custom: w=custom; break;
    default: return {{false,"unknown_policy"},{},{}};
    }
    double total=0.;
    bool active=false;
    for (const auto& [weight,value] : {
            std::pair<double,double>{w.distance,cost.distance},{w.time,cost.time},
            {w.passage,cost.passage},{w.road,cost.road},{w.scene,cost.scene}}) {
        if (!finite_nonnegative(weight)) return {{false,"invalid_weight"},{},w};
        if (weight==0.) continue;
        active=true;
        if (!finite_nonnegative(value)) return {{false,"cost_unavailable"},{},w};
        total+=weight*value;
    }
    if (!active || !std::isfinite(total)) return {{false,"invalid_total"},{},w};
    return {{true,"scored"},total,w};
}

namespace route_detail {
std::optional<Path> MapGraph::search(const std::string& from, const Piece* incoming, std::size_t target) {
    const auto& goal=goals[target];
    const auto& t=req.targets[target];
    if (!goal.error.empty()) return {};
    if (from==goal.node) {
        if (!incoming || (t.require_yaw &&
            std::abs(wrap(t.pose.yaw-incoming->arc->at(incoming->end).yaw)) > t.yaw_tolerance)) return {};
        return Path{};
    }
    const std::size_t root=pieces.size();
    std::vector<double> best(root+1,std::numeric_limits<double>::infinity());
    std::vector<std::size_t> predecessor(root+1,root);
    using State=std::tuple<double,double,std::size_t>;
    std::priority_queue<State,std::vector<State>,std::greater<State>> open;
    best[root]=0.;
    open.emplace(0.,0.,root);
    const auto weights=score(req.policy,{},req.custom_weights).weights;
    const auto heuristic=[&](const std::string& node) {
        if (req.method != SearchMethod::AStar) return 0.;
        // Nonnegative omitted terms and a vehicle maximum speed give a lower bound.
        return distance(nodes.at(node),nodes.at(goal.node))*(weights.distance+weights.time/vehicle.max_speed);
    };
    while (!open.empty()) {
        consume();
        const auto [priority,so_far,current]=open.top();
        (void)priority;
        open.pop();
        if (so_far > best[current]) continue;
        const auto* previous=current==root ? incoming : &pieces[current];
        const auto& node=current==root ? from : previous->to;
        if (node==goal.node) {
            const auto pose=previous->arc->at(previous->end);
            if (t.require_yaw && std::abs(wrap(t.pose.yaw-pose.yaw)) > t.yaw_tolerance) {
                excluded.push_back({previous->arc->edge->id,"target_heading:" + t.id});
                continue;
            }
            Path result;
            for (auto at=current; at!=root; at=predecessor[at]) result.pieces.push_back(pieces[at]);
            std::reverse(result.pieces.begin(),result.pieces.end());
            previous=incoming;
            for (const auto& piece : result.pieces) {
                result.cost=result.cost+cost(piece,previous);
                previous=&piece;
            }
            result.total=so_far;
            return result;
        }
        const auto outgoing=next.find(node);
        if (outgoing==next.end()) continue;
        for (const auto index : outgoing->second) {
            consume();
            const auto& piece=pieces[index];
            const auto reason=transition(previous,piece);
            if (!reason.empty()) {
                if (excluded.size()<4096) excluded.push_back({piece.arc->edge->id,reason});
                continue;
            }
            const auto value=score(req.policy,cost(piece,previous),req.custom_weights);
            require(value.status.ok,value.status.reason);
            const double total=so_far+value.total;
            require(std::isfinite(total),"route_cost_overflow");
            if (total>=best[index]) continue;
            best[index]=total;
            predecessor[index]=current;
            open.emplace(total+heuristic(piece.to),total,index);
        }
    }
    return {};
}

// Only opt-in slots are permuted. A fixed endpoint or task operation never silently
// moves just because the shorter path visits another business point first.
Path MapGraph::ordered() {
    const auto n=req.targets.size();
    std::vector<bool> used(n,false);
    std::set<std::string> arrived;
    std::optional<Path> solution;
    std::string first_failure;
    Path partial;
    auto visit = [&](auto&& self, std::size_t slot, const std::string& from) -> void {
        consume();
        if (solution && (partial.skipped.size()>solution->skipped.size() ||
            (partial.skipped.size()==solution->skipped.size() && partial.total>=solution->total))) return;
        if (slot==n) {
            if (!partial.pieces.empty()) solution=partial;
            return;
        }
        const bool permute=req.optimize_order && req.targets[slot].reorderable;
        for (std::size_t i=0; i<n; ++i) {
            const auto& t=req.targets[i];
            if (used[i] || (permute ? !t.reorderable : i!=slot)) continue;
            const bool ready=std::all_of(t.prerequisites.begin(),t.prerequisites.end(),
                [&](const std::string& key){return arrived.count(key);});
            const auto* previous=partial.pieces.empty()? nullptr : &partial.pieces.back();
            const auto saved_cost=partial.cost;
            const auto saved_total=partial.total;
            const auto saved_size=partial.pieces.size();
            auto leg=ready ? search(from,previous,i) : std::optional<Path>{};
            used[i]=true;
            if (leg) {
                partial.pieces.insert(partial.pieces.end(),leg->pieces.begin(),leg->pieces.end());
                partial.pieces.back().reached.push_back(i);
                partial.cost=partial.cost+leg->cost;
                partial.total+=leg->total;
                arrived.insert(t.id);
                self(self,slot+1,goals[i].node);
                arrived.erase(t.id);
                partial.pieces.back().reached.pop_back();
                partial.pieces.resize(saved_size);
                partial.cost=saved_cost;
                partial.total=saved_total;
            }
            const std::string issue=!ready ? "unsatisfied_prerequisite" :
                !goals[i].error.empty() ? goals[i].error :
                from==goals[i].node ? "no_topology" : "unreachable";
            if (!leg && t.mandatory && first_failure.empty()) first_failure=issue+":"+t.id;
            if (!t.mandatory) {
                partial.skipped.push_back({t,leg ? "prevents_complete_route" : issue});
                self(self,slot+1,from);
                partial.skipped.pop_back();
            }
            used[i]=false;
            if (!permute) break;
        }
    };
    visit(visit,0,start);
    require(solution.has_value(),first_failure.empty() ? "no_feasible_order" : first_failure);
    return std::move(*solution);
}

namespace {
void verify_point(const Arc& a,const Pose& p,const Projection& q,const Vehicle& v,
                  std::size_t index) {
    const auto w=a.width(q.station);
    const double left=a.traits.reverse ? v.right : v.left;
    const double right=a.traits.reverse ? v.left : v.right;
    const auto prefix="structured:"+std::to_string(index)+":";
    require(!q.beyond && q.offset+left<=w.left && right-q.offset<=w.right &&
            q.error<=std::max(w.left,w.right),prefix+"outside_road");
    require(std::abs(wrap(p.yaw-a.at(q.station).yaw))<=.3,prefix+"direction");
}
} // namespace

Path MapGraph::structured(const StructuredPath& in) {
    const auto n=in.poses.size();
    require(n>=2 && n<=max_points && in.speeds.size()==n && in.curvatures.size()==n &&
            in.traversals.size()==n-1,"structured_array_mismatch");
    require(!req.optimize_order,"structured_reordering_forbidden");
    require(distance(in.poses.front(),req.measured_start)<=.15 &&
            std::abs(wrap(in.poses.front().yaw-req.measured_start.yaw))<=req.start_turn_rad,
            "structured_start_mismatch");
    Path out;
    std::size_t target=0;
    std::set<std::string> done;
    for (std::size_t i=0; i<n; ++i) {
        consume();
        const auto& p=in.poses[i];
        const auto prefix="structured:"+std::to_string(i)+":";
        require(valid(p) && finite_nonnegative(in.speeds[i]) && std::isfinite(in.curvatures[i]) &&
                std::abs(in.curvatures[i])<=curvature_limit,prefix+"invalid_point");
        if (i==0) continue;
        const auto& prior=in.poses[i-1];
        const auto& id=in.traversals[i-1];
        const auto arc=arcs.find(id);
        require(arc!=arcs.end(),prefix+"unknown_road:"+id);
        const auto& a=arc->second;
        const auto x=a.project(prior), y=a.project(p);
        const auto denial=a.restriction(x.station,y.station);
        require(denial.empty(),prefix+denial+":"+id);
        require(y.station>x.station+eps,prefix+"wrong_order");
        verify_point(a,prior,x,vehicle,i-1);
        verify_point(a,p,y,vehicle,i);
        const double ds=distance(prior,p);
        const double yaw=bearing(prior,p,a.traits.reverse);
        require(ds>eps && std::abs(wrap(p.yaw-prior.yaw))<=curvature_limit*ds+1e-9 &&
                std::abs(wrap(yaw-prior.yaw))<=.3 && std::abs(wrap(yaw-p.yaw))<=.3,
                prefix+"infeasible_motion");
        require(in.speeds[i-1]<=a.cap && in.speeds[i]<=a.cap,prefix+"exceeds_speed");
        // Do not let a sparse chord jump over a bend, narrowed station or forbidden edge.
        const double intervals=std::ceil(ds/.05);
        require(intervals<=max_points,prefix+"projection_budget");
        for (std::size_t j=1; j<static_cast<std::size_t>(intervals); ++j) {
            consume();
            const double f=j/intervals;
            const Pose mid{prior.x+f*(p.x-prior.x),prior.y+f*(p.y-prior.y),yaw};
            const auto q=a.project(mid);
            require(q.station>=x.station-eps && q.station<=y.station+eps,prefix+"ambiguous_projection");
            verify_point(a,mid,q,vehicle,i-1);
        }
        const Piece* previous=out.pieces.empty()?nullptr:&out.pieces.back();
        if (previous && previous->arc != &a) {
            require(previous->arc->edge->to==a.edge->from && x.station<=eps &&
                    previous->arc->length-previous->end<=eps,prefix+"broken_connection");
            if (a.traits.reverse!=previous->arc->traits.reverse)
                require(in.speeds[i-1]==0.,prefix+"shift_without_stop");
        }
        Piece step{&a,x.station,y.station,{},{},i-1,{}};
        const auto reason=transition(previous,step);
        require(reason.empty(),prefix+reason);
        auto values=cost(step,previous);
        values.distance=ds;
        values.time=ds/a.cap;
        out.cost=out.cost+values;
        while (target<req.targets.size()) {
            const auto& t=req.targets[target];
            if (distance(p,t.pose)>t.position_tolerance ||
                (t.require_yaw && std::abs(wrap(p.yaw-t.pose.yaw))>t.yaw_tolerance)) break;
            require(t.node.empty() || (a.edge->to==t.node && a.length-y.station<=t.position_tolerance),
                    prefix+"wrong_target_reference");
            for (const auto& key : t.prerequisites)
                require(done.count(key),prefix+"unsatisfied_prerequisite:"+t.id);
            if (t.action!=TargetAction::Pass) require(in.speeds[i]==0.,prefix+"target_stop_required");
            step.reached.push_back(target++);
            done.insert(t.id);
        }
        out.pieces.push_back(std::move(step));
    }
    if (target!=req.targets.size()) throw std::invalid_argument("structured_target_missing:"+req.targets[target].id);
    require(!out.pieces.back().reached.empty(),"structured_beyond_target");
    const auto total=score(req.policy,out.cost,req.custom_weights);
    require(total.status.ok,total.status.reason);
    out.total=total.total;
    return out;
}
} // namespace route_detail
} // namespace p2::product
