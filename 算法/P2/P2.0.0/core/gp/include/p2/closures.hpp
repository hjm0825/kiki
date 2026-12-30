#pragma once
#include <p2/routing.hpp>

namespace p2::product {
struct BlockProjection {
    Check status;
    std::string edge, object;
    double begin{}, end{};
};

// Per boot, shared across mission transitions by the host. This component never authorizes
// route changes and does not synthesize a closure from a standing vehicle.
class ClosureSession {
public:
    BlockProjection project(const RoadNetwork&,const RouteDelivery&,const Observations&,
                            const std::string& block,std::int64_t now_ns) const;
    Check confirm(const RoadNetwork&,const RoadBlockage&,std::int64_t now_ns);
    Check hint(const std::string& id,std::int64_t now_ns) {return book_.hint(id,now_ns);}
    Check clear(const std::string& id,const std::string& actor,std::int64_t now_ns) {
        return book_.clear(id,actor,now_ns);
    }
    Check shutdown(std::int64_t now_ns);
    std::vector<RoadBlockage> active() const {return book_.active();}
    const std::vector<BlockRecord>& log() const {return book_.log();}
    RoutingResult alternate(const RoadNetwork&,RoutingRequest,const Vehicle&,std::int64_t now_ns) const;
private:
    BlockageBook book_;
    bool ended_{};
};
} // namespace p2::product
