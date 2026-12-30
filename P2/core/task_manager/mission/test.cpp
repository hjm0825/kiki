#include <p2/mission.hpp>
#include "check.hpp"
#include <limits>

namespace {
using namespace p2;
RouteRequest stage(const std::string& task) {
    const Context c{"T100", task, 7,1,1,1,1,1,1,1};
    return {{c,"nav",task,1,0,1000},"A","B",{0,0,0},{10,0,0}};
}
}

int main() {
    using namespace p2;
    const auto a = stage("first");
    const auto b = stage("second");
    MissionQueue queue;
    CHECK(!queue.dispatch(0));
    CHECK(!queue.enqueue(a,1000).ok);
    auto broken = a;
    broken.destination.x = std::numeric_limits<double>::infinity();
    CHECK(!queue.enqueue(broken,0).ok);
    CHECK(queue.enqueue(a,0).ok && !queue.enqueue(a,0).ok);
    auto foreign = b;
    foreign.header.context.ego = "other_vehicle";
    CHECK(!queue.enqueue(foreign,0).ok);
    foreign = b;
    ++foreign.header.context.epoch;
    CHECK(!queue.enqueue(foreign,0).ok);
    CHECK(queue.enqueue(b,0).ok && queue.pending().size() == 2);
    CHECK(queue.dispatch(0)->header.context == a.header.context);
    CHECK(!queue.dispatch(1) && queue.active()->header.context == a.header.context);
    CHECK(!queue.enqueue(a,0).ok && !queue.enqueue(b,0).ok);
    Permission outcome{a.header.context,2,Phase::Arrived,false,"goal_stopped"};
    auto invalid = outcome;
    invalid.move = true;
    CHECK(!queue.settle(invalid).ok);
    invalid = outcome;
    invalid.phase = Phase::Stopping;
    CHECK(!queue.settle(invalid).ok);
    invalid = outcome;
    ++invalid.context.route;
    CHECK(!queue.settle(invalid).ok && queue.active() && queue.history().empty());
    CHECK(queue.settle(outcome).ok && queue.settle(outcome).ok && queue.history().size() == 1);
    CHECK(queue.dispatch(100)->header.context == b.header.context);
    CHECK(queue.settle(outcome).ok && queue.active()->header.context == b.header.context);
    CHECK(!queue.enqueue(a,100).ok);
    invalid = outcome;
    ++invalid.grant;
    CHECK(!queue.settle(invalid).ok);

    MissionQueue cancellation;
    CHECK(cancellation.enqueue(a,0).ok && cancellation.enqueue(b,0).ok && cancellation.dispatch(0));
    outcome.phase = Phase::Cancelled;
    outcome.reason = "cancel_stopped";
    CHECK(cancellation.settle(outcome).ok && !cancellation.dispatch(1));
    CHECK(!cancellation.resume_after_cancel(b.header.context).ok);
    CHECK(cancellation.resume_after_cancel(a.header.context).ok);
    CHECK(!cancellation.resume_after_cancel(a.header.context).ok);
    CHECK(cancellation.dispatch(2)->header.context == b.header.context);
    for (auto phase : {Phase::Fault,Phase::Rejected}) {
        MissionQueue locked;
        CHECK(locked.enqueue(a,0).ok && locked.enqueue(b,0).ok && locked.dispatch(0));
        outcome.phase = phase;
        outcome.reason = "unavailable";
        CHECK(locked.settle(outcome).ok);
        CHECK(!locked.resume_after_cancel(a.header.context).ok && !locked.dispatch(3));
        CHECK(!locked.enqueue(stage("third"),1).ok);
    }
    MissionQueue stale;
    CHECK(stale.enqueue(a,0).ok && !stale.dispatch(1000));
    CHECK(stale.pending().size() == 1 && !stale.active());
    MissionQueue bounded;
    for (int i=0; i<64; ++i) CHECK(bounded.enqueue(stage(std::to_string(i)),0).ok);
    CHECK(!bounded.enqueue(a,0).ok);
}
