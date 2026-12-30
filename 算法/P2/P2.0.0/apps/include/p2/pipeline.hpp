#pragma once
#include <p2/gp.hpp>
#include <p2/ld.hpp>
#include <p2/lp.hpp>
#include <p2/mission.hpp>
#include <p2/navigation.hpp>

namespace p2 {
struct Snapshot {
    Millis now_ms{};
    Ego ego;
    Observations observations;
    std::vector<Event> events;
    std::optional<Receipt> receipt;
};

struct MissionState {
    bool active{};
    std::size_t pending{}, completed{};
    std::string reason;
};
struct Decision {
    MissionState mission;
    Permission permission;
    std::optional<SceneConstraints> constraints;
    std::optional<Trajectory> trajectory;
    std::vector<Check> event_results;
    std::vector<std::string> pauses;
    Check validation;
    bool settled{};
};

// Timing is sampled outside the core. It cannot alter the simulated time.
enum class Stage { Map, GP, Navigation, LD, LP, Validation };
struct Trace {
    virtual void begin(Stage) = 0;
    virtual void end(Stage) = 0;
    virtual ~Trace() = default;
};

class Pipeline {
public:
    explicit Pipeline(Trace* observer = nullptr) : trace_(observer) {}
    Check prepare(const MapSnapshot&, const RouteRequest&, const Vehicle&, Millis now);
    Decision step(const Snapshot&);
    const std::optional<RoutePlan>& route() const { return route_; }
    const Permission& permission() const { return nav_.permission(); }
private:
    Trace* trace_;
    MissionQueue mission_;
    Navigation nav_;
    std::optional<RoutePlan> route_;
    Context context_;
    Vehicle vehicle_;
    LD ld_;
    LP lp_;
    bool started_{}, settled_{}, attempted_{}, goal_hold_{};
    Millis last_ms_{-1};
    Revision last_seq_{};
};
}
