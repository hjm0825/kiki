#include <p2/diagnostics.hpp>
#include <check.hpp>
using namespace p2;
using namespace p2::product;

int main() {
    Context c{"ego","order",1,2,3,4,5,6,7,8};
    Inbox bus;
    CHECK(bus.bind(c,{"map1","gp1","ld1","lp1","c11"}).ok);
    Message m;
    m.code="ready"; m.usable=true;
    for (auto p:{Port::Control,Port::Map,Port::GP,Port::LD,Port::LP}) {
        m.port=p;
        m.origin={c,port_name(p),std::string(port_name(p))+"1",1,0,1000};
        m.track=TrackType::Health;
        CHECK(bus.receive(m,0).status.ok && !bus.receive(m,0).status.ok);
        if (p==Port::LP) m.origin.deadline_ns=100;
        m.track=TrackType::Business;
        CHECK(bus.receive(m,0).status.ok);
    }
    CHECK(bus.ready(99).ok && bus.ready(100).reason=="lp_business");
    m.track=TrackType::Event; m.event="need-route"; m.origin.deadline_ns=500;
    CHECK(bus.receive(m,1).status.ok && bus.resolve(m,"wait").ok);
    CHECK(bus.receive(m,2).duplicate && bus.receive(m,2).disposition=="wait");
    CHECK(!bus.resolve(m,"approved").ok);
    auto bad=m; bad.code="unrelated";
    CHECK(!bus.receive(bad,3).status.ok);
    bad=m; bad.origin.context.ego="other";
    CHECK(!bus.receive(bad,3).status.ok);
    Retry resend{m,10,0,0,2,false};
    CHECK(resend.next(0).disposition=="send" && resend.next(9).disposition=="wait");
    CHECK(resend.next(10).duplicate && !resend.next(20).status.ok);
    Origin reply{c,"nav","x",1,15,100};
    CHECK(!resend.acknowledge(reply,20,"wrong",m.event,"lp1").ok);
    CHECK(resend.acknowledge(reply,20,"x",m.event,"lp1").ok);
    CHECK(resend.next(21).disposition=="acknowledged");
    Retry deferred{m,10,30,0,2,false};
    CHECK(deferred.next(29).disposition=="wait" && deferred.next(30).disposition=="send");
    CHECK(!deferred.acknowledge(reply,31,"x",m.event,"lp1").ok); // predates first send
    CHECK(!deferred.next(29).status.ok);
    reply.source_ns=30;
    CHECK(deferred.acknowledge(reply,31,"x",m.event,"lp1").ok);

    auto waiting=m; waiting.port=Port::LD;
    waiting.origin.source="ld"; waiting.origin.instance="ld1";
    CHECK(bus.receive(waiting,4).status.ok);
    auto forged=waiting; forged.origin.source="gp";
    CHECK(!bus.resolve(forged,"release").ok);
    CHECK(bus.resolve(waiting,"locked").ok);
    CHECK(bus.bind(c,{"map1","gp1","ld1","lp2","c11"}).ok);
    CHECK(!bus.receive(m,5).status.ok && !bus.ready(5).ok);
    CHECK(!bus.resolve(m,"wait").ok);
    CHECK(bus.receive(waiting,5).duplicate && bus.receive(waiting,5).disposition=="locked");
    CHECK(bus.accepted_events().size()==1 && bus.last(Port::LD,TrackType::Health));
    CHECK(!bus.bind(c,{"map1","gp1","ld2","lp1","c11"}).ok);
    CHECK(!bus.receive(m,5).status.ok && bus.receive(waiting,5).duplicate);
    auto next=c; ++next.segment;
    CHECK(bus.bind(next,{"map1","gp1","ld1","lp2","c11"}).ok);
    CHECK(!bus.bind(c,{"map1","gp1","ld1","lp2","c11"}).ok);
    CHECK(!bus.receive(waiting,5).status.ok);
    ++next.epoch;
    CHECK(bus.bind(next,{"map1","gp1","ld1","lp1","c11"}).ok);
    CHECK(!bus.receive(m,0).status.ok);
    m.origin.context=next;
    CHECK(bus.receive(m,0).status.ok);
    FailureWindow f;
    for (TimeNs start : {0,1000000000}) {
        CHECK(f.notice(c,"A",start).ok);
        CHECK(f.notice(c,"A",start).reason=="duplicate");
        CHECK(!f.reached(start+2999999999,5,3000000000));
        CHECK(f.notice(c,"B",start+3000000000).ok && f.reached(start+3000000000,5,3000000000));
        CHECK(!f.notice(c,"C",start).ok && f.events.size()==2);
        auto other=c; ++other.stage;
        CHECK(!f.notice(other,"X",start+4000000000).ok); f.clear();
    }
    StopProof stop{{c,"c1","test",1,1000,2000},10,"p1",true,true,true,0.02,400};
    CHECK(stop_verified(stop,c,1000,10,"p1",400,.02).ok);
    CHECK(!stop_verified(stop,c,1000,9,"p1",400,.02).ok);
    CHECK(!stop_verified(stop,c,1000,10,"p0",400,.02).ok);
    stop.measured=false;
    CHECK(!stop_verified(stop,c,1000,10,"p1",400,.02).ok);
    Interlocks safety;
    auto cause=[](const char* id,Risk r){return Incident{{"protect","head",id},r,
          "zone","stopped","observe","clear",1,false};};
    Incident z1=cause("old",Risk::Wait), z2=cause("new",Risk::Wait), e=cause("e",Risk::Emergency);
    CHECK(safety.raise(z1).ok && safety.raise(z2).ok && safety.raise(e).ok);
    Recovery proof{true,true,true,true,false,false,false,false};
    CHECK(!safety.release(z1.key,proof).ok);
    CHECK(safety.clear_cause(z1.key,2).ok && safety.release(z1.key,proof).ok && safety.inhibited());
    CHECK(!safety.raise(z1).ok && safety.open().count(z2.key));
    CHECK(safety.clear_cause(z2.key,2).ok && safety.release(z2.key,proof).ok);
    CHECK(safety.highest()==Risk::Emergency && safety.clear_cause(e.key,3).ok);
    CHECK(!safety.release(e.key,proof).ok);
    proof.confirmed=proof.rebuilt=true;
    CHECK(!safety.release(e.key,proof).ok);
    proof.reset=proof.reassessed=true;
    CHECK(safety.release(e.key,proof).ok && !safety.inhibited() && safety.history().size()==3);
}
