#include <p2/actions.hpp>
#include <check.hpp>
using namespace p2;
using namespace p2::product;
int main() {
    Context c{"ego","job",1,1,1,1,1,1,1,1};
    Vehicle shape{2,1,.8,.7,1.1,.45,3,1};
    VehicleProfile p; p.model="tractor"; p.chassis=Chassis::Tractor; p.drive=Drive::Ackermann;
    p.revision=1; p.parts={{"cab",shape,{},0,45}};
    StopProof stop{{c,"c1","controller",1,1000,2000},7,"stop",true,true,true,0,400};
    ActionRequest r{c,"J9","hitch",Mechanism::Couple,1000,1800,false,7,"stop",350,0.01};
    Actions book;
    CHECK(!book.start(r,stop,p,true,true,1000).issue_once);
    p.coupling=true;
    CHECK(!book.start(r,stop,p,true,false,1000).issue_once);
    CHECK(book.start(r,stop,p,true,true,1000).issue_once);
    CHECK(!book.interrupt(c,"J9").ok);
    CHECK(book.start(r,stop,p,true,true,1100).query_only);
    auto bad=r; bad.operation=Mechanism::ParkBrake;
    CHECK(!book.start(bad,stop,p,true,true,1100).status.ok);
    Equipment e; e.origin={c,"device","hitch",1,1100,3000}; e.action_id=r.action_id;
    e.interlock=true;
    CHECK(book.receive(e,1100).ok && book.get("J9")->state==ActionState::InProgress);
    CHECK(!book.receive(e,1101).ok);
    e.origin.sequence++; e.origin.source_ns=1200;
    e.complete=e.controlled=true;
    e.connected=e.latch=true; e.resulting_profile=2;
    CHECK(book.receive(e,1200).ok && book.get("J9")->state==ActionState::Applied);
    CHECK(book.start(r,stop,p,true,true,1201).query_only);
    CHECK(!book.handoff(c,"J9",p,{},true,true,1200).ok);
    auto train=p; train.chassis=Chassis::Train; train.revision=2;
    train.parts.push_back({"a",shape,{1,2,.5,.5},12,14});
    BodyState state; state.context=c; state.context.vehicle=2;
    state.source_ns=1201; state.expires_ns=3000; state.measured=true;
    state.observed={{"cab",{},shape,0},{"a",{-3,0,0},shape,0}};
    state.locked={true}; state.payload_kg={0,12};
    CHECK(!book.handoff(state.context,"J9",train,state,false,true,1201).ok);
    CHECK(book.handoff(state.context,"J9",train,state,true,true,1201).ok);
    r.action_id=e.action_id="park"; r.operation=Mechanism::ParkBrake; r.interruptible=true;
    CHECK(book.start(r,stop,p,true,true,1300).issue_once);
    CHECK(book.interrupt(c,"park").ok);
    book.advance(1800);
    CHECK(book.get("park")->state==ActionState::Unknown && !book.receive(e,1801).ok);
    e.origin.source_ns=1900; e.complete=false; e.interrupted=true;
    CHECK(!book.reconcile(e,1900,false).ok && book.reconcile(e,1900,true).ok);
    CHECK(book.get("park")->state==ActionState::Interrupted);
    for (int branch=0;branch<4;++branch) {
        Actions second;
        p.chassis=Chassis::Forklift; p.lift=true; r.operation=Mechanism::Fork;
        CHECK(second.start(r,stop,p,true,true,1000).issue_once);
        e.origin.source_ns=1200; e.rejected=branch==1; e.interrupted=branch==2;
        e.fork_position=e.lifted=true; e.load=branch!=3; e.complete=branch==0||branch==3;
        CHECK(second.receive(e,1200).ok==(branch!=3));
        CHECK(second.get("park")->state==(branch==0?ActionState::Applied:branch==1?
              ActionState::Rejected:branch==2?ActionState::Interrupted:ActionState::Unknown));
    }
}
