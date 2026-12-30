#include "routing_detail.hpp"

#include <cstring>
#include <type_traits>

namespace p2::product::route_detail {
namespace {
// A deterministic, length-delimited fingerprint for matching immutable business
// records. NAV separately validates the one-shot approval and execution authority.
class Fingerprint {
public:
    void put(const std::string& s) {
        put(s.size());
        for (unsigned char c : s) byte(c);
    }
    template<class T, std::enable_if_t<std::is_integral_v<T> || std::is_enum_v<T>,int> = 0>
    void put(T n) {
        auto u=static_cast<std::uint64_t>(n);
        for (int i=0; i<8; ++i) {
            byte(static_cast<unsigned char>(u & 255));
            u >>= 8;
        }
    }
    void put(double v) {
        std::uint64_t bits{};
        static_assert(sizeof(bits)==sizeof(v) && std::numeric_limits<double>::is_iec559,"IEEE-754 required");
        std::memcpy(&bits,&v,sizeof(bits));
        put(bits);
    }
    void put(const std::optional<double>& value) {
        put(bool(value));
        if (value) put(*value);
    }
    template<class... T> void bind(const T&... v) { (put(v), ...); }
    void put(const Pose& p) {bind(p.x,p.y,p.yaw);}
    void put(const Context& c) {
        bind(c.ego,c.task,c.epoch,c.stage,c.map,c.scene,c.vehicle,c.route,c.segment,c.composition);
    }
    void put(const RouteCost& c) {bind(c.distance,c.time,c.passage,c.road,c.scene);}
    void put(const RouteTarget& t) {
        bind(t.id,t.node,t.pose,t.mandatory,t.reorderable,t.require_yaw,t.action,
             t.position_tolerance,t.yaw_tolerance,t.prerequisites.size());
        for (const auto& id : t.prerequisites) put(id);
    }
    void put(const RoadRule& r) {
        bind(r.id,r.edge,r.type,r.fraction,r.wait_ns,r.direction,r.vehicle,r.task,r.mode,r.speed_limit);
    }
    std::string result() const {
        std::string out;
        for (const auto n : {a,b}) for (int i=60; i>=0; i-=4)
            out.push_back("0123456789abcdef"[(n>>i)&15]);
        return out;
    }
private:
    std::uint64_t a{14695981039346656037ULL}, b{7809847782465536322ULL};
    void byte(unsigned char c) {
        a=(a^c)*1099511628211ULL;
        b=(b+c)*14029467366897019727ULL;
        b=(b<<29)|(b>>35);
    }
};
void bind_summary(Fingerprint& f,const RouteSummary& s) {
    f.bind(s.context,s.request_id,s.distance_m,s.duration_s,s.stamp_ns,s.expires_ns,s.segments.size());
    for (const auto& g : s.segments)
        f.bind(g.id,g.target,g.goal,g.begin_s,g.end_s,g.reverse,g.control,g.action,g.event_count);
}
} // namespace

std::string digest(const RouteDelivery& r) {
    Fingerprint f;
    f.put(std::string("p2.delivery.1"));
    bind_summary(f,r.summary);
    f.bind(r.cost,r.weights,r.total,r.policy,r.method,r.segments.size());
    for (const auto& v : r.segments) {
        const auto& h=v.header;
        f.bind(h.context,h.source,h.instance,h.sequence,h.stamp_ms,h.expires_ms,h.version,v.goal,v.edges.size());
        for (const auto& id : v.edges) f.put(id);
        f.put(v.samples.size());
        for (const auto& p : v.samples)
            f.bind(p.pose,p.s,p.left,p.right,p.speed_limit,p.borrow_left,p.borrow_right,p.edge);
    }
    f.put(r.points.size());
    for (const auto& segment : r.points) {
        f.put(segment.size());
        for (const auto& p : segment)
            f.bind(p.pose,p.s,p.curvature,p.speed_limit,p.left,p.right,p.reverse,p.control,p.span,p.limit_source);
    }
    f.put(r.spans.size());
    for (const auto& x : r.spans)
        f.bind(x.source,x.traversal,x.occurrence,x.segment,x.first,x.last,
               x.begin_s,x.end_s,x.begin_fraction,x.end_fraction);
    f.put(r.events.size());
    for (const auto& e : r.events) f.bind(e.rule,e.segment,e.point,e.visit,e.s);
    f.put(r.targets.size());
    for (const auto& t : r.targets) f.put(t);
    f.put(r.visits.size());
    for (const auto& v : r.visits) f.bind(v.id,v.segment,v.point,v.s);
    f.put(r.skipped.size());
    for (const auto& s : r.skipped) f.bind(s.target,s.reason);
    f.put(r.excluded.size());
    for (const auto& e : r.excluded) f.bind(e.edge,e.reason);
    return f.result();
}
bool same_summary(const RouteSummary& a,const RouteSummary& b) {
    if (a.context!=b.context || a.request_id!=b.request_id || a.digest!=b.digest || a.digest.empty()) return false;
    Fingerprint f,g;
    bind_summary(f,a);
    bind_summary(g,b);
    return f.result()==g.result();
}
} // namespace p2::product::route_detail

namespace p2::product {
Check verify_delivery(const RouteDelivery& d,const RouteSummary& expected) {
    if (!valid(expected.context) || expected.segments.empty() || d.segments.size()!=expected.segments.size() ||
        d.points.size()!=d.segments.size() || d.targets.empty() || d.visits.size()!=d.targets.size() ||
        d.spans.empty() || !route_detail::same_summary(d.summary,expected))
        return {false,"candidate_summary_mismatch"};
    if (route_detail::digest(d)!=expected.digest) return {false,"candidate_content_mismatch"};
    return {true,"candidate_verified"};
}
std::vector<EdgeSpan> lookup(const RouteDelivery& d,const std::string& source,std::size_t occurrence) {
    std::vector<EdgeSpan> result;
    for (const auto& span : d.spans)
        if (span.source==source && span.occurrence==occurrence) result.push_back(span);
    return result;
}
std::vector<EdgeSpan> lookup(const RouteDelivery& d,Revision segment,std::size_t point) {
    std::vector<EdgeSpan> result;
    for (const auto& span : d.spans)
        if (span.segment==segment && span.first<=point && span.last>=point) result.push_back(span);
    return result;
}
void CandidateStore::expire(std::int64_t now) {
    records_.erase(std::remove_if(records_.begin(),records_.end(),
        [&](const auto& d){return d->summary.expires_ns<=now;}),records_.end());
}
Check CandidateStore::put(const RoutingResult& candidate,std::int64_t now) {
    if (!candidate.status.ok || !candidate.delivery) return {false,"candidate_unavailable"};
    const auto& s=candidate.summary;
    if (now<s.stamp_ns || now>=s.expires_ns) return {false,"candidate_not_current"};
    const auto status=verify_delivery(*candidate.delivery,s);
    if (!status.ok) return status;
    expire(now);
    for (const auto& d : records_) {
        const auto& c=d->summary.context;
        if (route_detail::same_summary(d->summary,s)) return {true,"already_available"};
        if (c.ego==s.context.ego && c.epoch==s.context.epoch && c.task==s.context.task &&
            c.stage==s.context.stage && (c.route==s.context.route || d->summary.request_id==s.request_id))
            return {false,"candidate_identity_reused"};
    }
    if (records_.size()>=capacity_) return {false,"candidate_store_full"};
    records_.push_back(std::make_shared<const RouteDelivery>(*candidate.delivery));
    return {true,"available_for_readiness"};
}
std::shared_ptr<const RouteDelivery> CandidateStore::fetch(const RouteSummary& expected,std::int64_t now) const {
    if (expected.stamp_ns<=now && now<expected.expires_ns)
        for (const auto& d : records_) if (route_detail::same_summary(d->summary,expected)) return d;
    return {};
}
} // namespace p2::product
