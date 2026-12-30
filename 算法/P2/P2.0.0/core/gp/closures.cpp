#include <p2/closures.hpp>
#include "routing_detail.hpp"

namespace p2::product {
namespace {
using route_detail::named;
using route_detail::eps;
using route_detail::require;

// Project an oriented observed box onto directed original road fractions. Compare the footprint
// to each local section, including asymmetric road widths. Never infer the edge from the ego.
std::optional<std::pair<double,double>> extent(const Edge& edge,const RoadTraits& traits,
                                              const Object& o) {
    const auto& line=edge.center;
    double total=0.;
    for (std::size_t i=1;i<line.size();++i) total+=distance(line[i-1],line[i]);
    require(std::isfinite(total) && total>eps,"degenerate_projection_edge");
    double first=total,last=0.,s=0.;
    for (std::size_t i=1;i<line.size();++i) {
        const auto& a=line[i-1];
        const auto& b=line[i];
        const auto ds=distance(a,b);
        require(ds>eps,"degenerate_projection_interval");
        const double ux=(b.x-a.x)/ds,uy=(b.y-a.y)/ds;
        const double dot=(o.pose.x-a.x)*ux+(o.pose.y-a.y)*uy;
        const double lateral=(o.pose.y-a.y)*ux-(o.pose.x-a.x)*uy;
        const double angle=o.pose.yaw-std::atan2(uy,ux);
        const double c=std::abs(std::cos(angle)),t=std::abs(std::sin(angle));
        const double length=(c*o.length+t*o.width)*.5,width=(t*o.length+c*o.width)*.5;
        const double lo=std::max(0.,dot-length),hi=std::min(ds,dot+length);
        if (hi>lo+eps) {
            const auto limits=road_width(edge,traits,(s+std::clamp(dot,lo,hi))/total);
            if (lateral-width<limits.left && lateral+width>-limits.right) {
                first=std::min(first,s+lo);
                last=std::max(last,s+hi);
            }
        }
        s+=ds;
    }
    if (last<=first+eps) return {};
    first=std::clamp(first/total,0.,1.);
    last=std::clamp(last/total,0.,1.);
    if (traits.against) return std::pair<double,double>{1.-last,1.-first};
    return std::pair<double,double>{first,last};
}

bool near_id(const std::string& label,const std::string& id) {
    return label==id || (label.size()>id.size() && label[label.size()-id.size()-1]==':' &&
                         label.compare(label.size()-id.size(),id.size(),id)==0);
}
} // namespace

BlockProjection ClosureSession::project(const RoadNetwork& net,const RouteDelivery& route,
                                        const Observations& snapshot,const std::string& block,
                                        std::int64_t now) const {
    const auto& c=route.summary.context;
    try {
        require(!ended_ && now>=0 && named(block),"no_local_block_confirmation");
        require(c.map==net.graph.map && c.scene==net.graph.scene && snapshot.complete &&
                fresh(snapshot.header,c,now/1000000) && snapshot.header.source=="perception",
                "observation_context_or_time");
        require(!route.spans.empty() && !snapshot.objects.empty(),"missing_block_observation");
        std::set<std::string> ids;
        bool matched=false;
        for (const auto& o:snapshot.objects) {
            require(valid(o) && ids.insert(o.id).second,"invalid_or_duplicate_block_object");
            matched|=near_id(block,o.id);
        }
        std::optional<BlockProjection> seen;
        for (const auto& o:snapshot.objects) {
            if ((matched && !near_id(block,o.id)) || std::hypot(o.vx,o.vy)>.05) continue;
            for (const auto& edge:net.graph.edges) {
                auto source=original_edge(net,edge.id);
                if (std::none_of(route.spans.begin(),route.spans.end(),
                    [&](const auto& span) {return span.source==source;})) continue;
                const auto found=net.traits.find(edge.id);
                const auto hit=extent(edge,found==net.traits.end()?RoadTraits{}:found->second,o);
                if (!hit) continue;
                bool on_route=false;
                for (const auto& span:route.spans) {
                    if (span.source!=source) continue;
                    const auto range=std::minmax(span.begin_fraction,span.end_fraction);
                    if (hit->first<range.second && hit->second>range.first) on_route=true;
                }
                if (!on_route) continue;
                if (seen) {
                    require(seen->edge==source && seen->object==o.id,"ambiguous_block_projection");
                    seen->begin=std::min(seen->begin,hit->first);
                    seen->end=std::max(seen->end,hit->second);
                } else seen=BlockProjection{{true,"projected"},source,o.id,hit->first,hit->second};
            }
        }
        require(seen.has_value(),"no_stationary_block_on_route");
        return *seen;
    } catch (const std::exception& e) {
        return {{false,e.what()},{},{},0.,0.};
    }
}

Check ClosureSession::confirm(const RoadNetwork& n,const RoadBlockage& b,std::int64_t now) {
    if (!book_.log().empty() && now<book_.log().back().stamp_ns) return {false,"clock_regression"};
    for (const auto& x:active()) {
        if (x.id!=b.id) continue;
        const bool same=x.edge==b.edge && x.reason==b.reason && x.evidence==b.evidence &&
            x.map==n.graph.map && x.map==b.map && x.detected_ns==b.detected_ns &&
            x.begin==b.begin && x.end==b.end;
        return {same,same?"already_confirmed":"conflicting_confirmation"};
    }
    return book_.confirm(n,b,now);
}

Check ClosureSession::shutdown(std::int64_t now) {
    auto s=book_.shutdown(now);
    if (s.ok) ended_=true;
    return s;
}

RoutingResult ClosureSession::alternate(const RoadNetwork& net,RoutingRequest r,
                                        const Vehicle& v,std::int64_t now) const {
    RoutingResult failed;
    if (ended_ || (!log().empty() && now<log().back().stamp_ns)) {
        failed.status={false,"closure_session_not_current"};
        return failed;
    }
    auto closures=active();
    if (closures.empty()) {
        failed.status={false,"no_active_blockage"};
        return failed;
    }
    r.start.clear();
    r.input=RouteInput::Replan;
    return plan(net,r,v,closures,now);
}
} // namespace p2::product
