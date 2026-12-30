#include "routing_detail.hpp"

namespace p2::product::route_detail {
namespace {
constexpr std::int64_t ns_per_ms=1000000;
bool split(const RoutingRequest& req,const Piece& a,const Piece& b) {
    if (a.arc->traits.reverse!=b.arc->traits.reverse || a.arc->traits.control!=b.arc->traits.control)
        return true;
    if (std::abs(wrap(a.arc->at(a.end).yaw-b.arc->at(b.begin).yaw))>req.split_rad) return true;
    for (auto target : a.reached)
        if (req.targets[target].action!=TargetAction::Pass) return true;
    return false;
}
std::vector<double> stations(const Piece& p,const RoutingRequest& req,const RoadNetwork& net) {
    const auto& a=*p.arc;
    std::vector<double> s{p.begin,p.end};
    if (!p.external) {
        const double count=std::ceil(p.span()/req.spacing_m);
        require(count>=1. && count<=max_points,"sample_budget");
        for (std::size_t i=1; i<static_cast<std::size_t>(count); ++i)
            s.push_back(p.begin+(i/count)*p.span());
        for (const auto v : a.stations) if (v>p.begin && v<p.end) s.push_back(v);
    }
    for (const auto& w : a.traits.widths) {
        const double v=w.fraction*a.length;
        if (v>p.begin && v<p.end) s.push_back(v);
    }
    for (const auto& rule : net.rules) {
        if (rule.edge!=a.traits.source_id) continue;
        const double v=(a.traits.against ? 1.-rule.fraction : rule.fraction)*a.length;
        if (v>p.begin && v<p.end) s.push_back(v);
    }
    std::sort(s.begin(),s.end());
    std::vector<double> distinct;
    for (const double v : s) {
        if (!distinct.empty() && v-distinct.back()<=eps) continue;
        distinct.push_back(v);
    }
    require(distinct.size()>=2,"degenerate_subsegment");
    distinct.back()=p.end;
    return distinct;
}
RoutePoint sample(const Piece& p,double s,const StructuredPath* external,std::size_t span) {
    const auto& a=*p.arc;
    const auto w=a.width(s);
    RoutePoint point{a.at(s),0.,0.,a.cap,w.left,w.right,a.traits.reverse,a.traits.control,span,a.limit_source};
    if (!p.external) return point;
    const auto i=*p.external;
    const auto& start=external->poses[i];
    const auto& end=external->poses[i+1];
    const double t=(s-p.begin)/p.span();
    point.pose={start.x+t*(end.x-start.x),start.y+t*(end.y-start.y),wrap(start.yaw+t*wrap(end.yaw-start.yaw))};
    point.speed_limit=(1.-t)*external->speeds[i]+t*external->speeds[i+1];
    point.curvature=(1.-t)*external->curvatures[i]+t*external->curvatures[i+1];
    const double offset=a.project(point.pose).offset;
    point.left-=offset;
    point.right+=offset;
    point.limit_source="structured";
    return point;
}
void update_curve(std::vector<RoutePoint>& points,double curvature_limit) {
    for (std::size_t i=0; i<points.size(); ++i) {
        const auto& a=points[i?i-1:i];
        const auto& b=points[i+1<points.size()?i+1:i];
        require(b.s>a.s,"invalid_station_order");
        const double k=wrap(b.pose.yaw-a.pose.yaw)/(b.s-a.s);
        require(std::isfinite(k) && std::abs(k)<=curvature_limit+1e-8,"sampled_curvature_exceeds_steering");
        points[i].curvature=k;
    }
}

// Interpolate chord headings through a join, as distinct from changing the route
// geometry or using a segment boundary to hide a positional gap.
void join_headings(std::vector<RoutePoint>& points,const std::vector<EdgeSpan>& spans,
                   Revision segment,double curvature_limit) {
    for (const auto& span : spans) {
        if (span.segment!=segment || span.first==0) continue;
        const auto k=span.first;
        const auto& a=points[k-1];
        const auto& b=points[k];
        const auto& c=points[k+1];
        const double prior=bearing(a.pose,b.pose,b.reverse), after=bearing(b.pose,c.pose,b.reverse);
        const double angle=wrap(after-prior);
        if (std::abs(angle)<.01) continue;
        double extent=std::abs(angle)/curvature_limit;
        const double room=std::min(points[k].s-points.front().s,points.back().s-points[k].s);
        require(extent<=room,"insufficient_turn_approach");
        for (auto& q : points) {
            const double along=q.s-points[k].s;
            if (std::abs(along)>extent) continue;
            const double f=(along+extent)/(2*extent);
            q.pose.yaw=wrap(prior+f*angle);
        }
    }
}
} // namespace

RouteDelivery deliver(const MapGraph& graph,const Path& path,const StructuredPath* external) {
    const auto& req=graph.req;
    RouteDelivery d;
    auto& summary=d.summary;
    summary.context=req.context;
    summary.request_id=req.request_id;
    summary.stamp_ns=req.stamp_ns;
    summary.expires_ns=req.expires_ns;
    d.policy=req.policy;
    d.method=req.method;
    d.cost=path.cost;
    d.total=path.total;
    d.weights=score(req.policy,d.cost,req.custom_weights).weights;
    d.skipped=path.skipped;
    d.excluded=graph.excluded;
    std::map<std::string,std::size_t> occurrences,visits;
    std::set<std::tuple<std::string,std::size_t,std::string>> anchored;
    const Piece* prev=nullptr;
    std::size_t total_points=0;
    double along=0.;
    for (const auto& p : path.pieces) {
        const auto& arc=*p.arc;
        const auto& edge=*arc.edge;
        const auto& traits=arc.traits;
        const auto& src=traits.source_id;
        const bool continued=prev && prev->arc==p.arc && std::abs(prev->end-p.begin)<=eps;
        if (!continued) ++occurrences[src];
        const bool new_segment=!prev || split(req,*prev,p);
        if (new_segment) {
            const Revision id=req.context.segment+summary.segments.size();
            require(id>=req.context.segment,"segment_id_overflow");
            SegmentSummary seg;
            seg.id=id;
            seg.begin_s=along;
            seg.reverse=traits.reverse;
            seg.control=traits.control;
            summary.segments.push_back(seg);
            auto& view=d.segments.emplace_back();
            Context ctx=req.context;
            ctx.segment=id;
            const auto ms=req.stamp_ns/ns_per_ms+(req.stamp_ns%ns_per_ms!=0);
            view.header={ctx,"gp",ctx.task,ctx.route,ms,req.expires_ns/ns_per_ms};
            d.points.emplace_back();
        }
        auto& seg=summary.segments.back();
        auto& view=d.segments.back();
        auto& points=d.points.back();
        if (view.edges.empty() || view.edges.back()!=edge.id) view.edges.push_back(edge.id);
        const auto pos=stations(p,req,graph.net);
        const std::size_t first=points.empty() ? 0 : points.size()-1;
        const double origin=along;
        for (std::size_t i=0; i<pos.size(); ++i) {
            auto q=sample(p,pos[i],external,d.spans.size());
            if (!points.empty()) {
                const auto delta=distance(points.back().pose,q.pose);
                if (i==0) {
                    require(delta<=1e-6,"discontinuous_route:" + edge.id);
                    // The common vertex immediately uses the next edge's attributes.
                    points.pop_back();
                    view.samples.pop_back();
                } else {
                    require(positive(delta) && delta>eps,"degenerate_output");
                    along+=delta;
                    require(std::isfinite(along),"station_overflow");
                }
            }
            require(++total_points<=max_points,"sample_budget");
            q.s=along;
            points.push_back(q);
            view.samples.push_back({q.pose,along-seg.begin_s,q.left,q.right,q.speed_limit,
                                    edge.borrow_left,edge.borrow_right,edge.id});
        }
        d.spans.push_back({src,edge.id,occurrences[src],seg.id,first,points.size()-1,origin,along,
                           arc.fraction(p.begin),arc.fraction(p.end)});
        for (const auto& r : graph.net.rules) {
            if (r.edge!=src || (r.direction!=0 && r.direction!=(traits.against ? -1:1))) continue;
            const double station=(traits.against ? 1.-r.fraction:r.fraction)*arc.length;
            if (station<p.begin-eps || station>p.end+eps ||
                !anchored.emplace(src,occurrences[src],r.id).second) continue;
            const auto it=std::min_element(pos.begin(),pos.end(),[&](double a,double b) {
                return std::abs(a-station)<std::abs(b-station);
            });
            const auto index=first+static_cast<std::size_t>(it-pos.begin());
            d.events.push_back({r,seg.id,index,++visits[r.id],points[index].s});
            ++seg.event_count;
        }
        seg.end_s=along;
        seg.goal=view.goal=points.back().pose;
        for (auto key : p.reached) {
            const auto& t=req.targets.at(key);
            require(distance(seg.goal,t.pose)<=t.position_tolerance+eps,"target_position_mismatch:" + t.id);
            if (t.require_yaw)
                require(std::abs(wrap(seg.goal.yaw-t.pose.yaw))<=t.yaw_tolerance+eps,"target_yaw_mismatch:" + t.id);
            d.targets.push_back(t);
            d.visits.push_back({t.id,seg.id,points.size()-1,along});
            seg.target=t.id;
            seg.action=t.action;
        }
        if (p.reached.empty()) {
            seg.target.clear();
            seg.action=TargetAction::Pass;
        }
        prev=&p;
    }
    require(!d.points.empty() && !summary.segments.back().target.empty(),"missing_target");
    for (std::size_t i=0; i<d.points.size(); ++i) {
        auto& points=d.points[i];
        auto& seg=summary.segments[i];
        if (seg.target.empty()) seg.target="@segment-"+std::to_string(seg.id);
        if (!external) {
            join_headings(points,d.spans,seg.id,graph.curvature_limit);
            update_curve(points,graph.curvature_limit);
            for (std::size_t j=0; j<points.size(); ++j) d.segments[i].samples[j].pose=points[j].pose;
        }
    }
    std::sort(d.events.begin(),d.events.end(),[](const auto& a,const auto& b){
        return std::tie(a.s,a.rule.id,a.visit)<std::tie(b.s,b.rule.id,b.visit);
    });
    summary.distance_m=along;
    summary.duration_s=d.cost.time; // lower bound from effective road caps, excludes external waits
    summary.digest=digest(d);
    return d;
}
} // namespace p2::product::route_detail
