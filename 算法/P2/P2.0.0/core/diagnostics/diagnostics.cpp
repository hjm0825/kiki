#include <p2/diagnostics.hpp>
#include <algorithm>
#include <cmath>
#include <limits>
namespace p2::product {
namespace {
Check rejected(const char* reason) { return {false,reason}; }
bool same(const Message& a,const Message& b) {
    return a.port==b.port && a.track==b.track && a.origin.context==b.origin.context &&
        a.origin.source==b.origin.source && a.origin.instance==b.origin.instance &&
        a.origin.sequence==b.origin.sequence &&
        a.origin.source_ns==b.origin.source_ns && a.origin.deadline_ns==b.origin.deadline_ns &&
        a.origin.major==b.origin.major && a.origin.minor==b.origin.minor &&
        a.code==b.code && a.cause==b.cause && a.reference==b.reference &&
        a.usable==b.usable && a.event==b.event && a.latency_ns==b.latency_ns;
}
}
Check authentic(const Origin& o,const Context& c,TimeNs now,const std::string& source) {
    if (!valid(c) || o.context!=c || o.major!=2 || o.source!=source || source.empty() ||
        o.instance.empty() || !o.sequence) return rejected("identity_mismatch");
    if (o.source_ns<0 || now<o.source_ns || now>=o.deadline_ns) return rejected("outside_validity");
    return {true,{}};
}
Check stop_verified(const StopProof& p,const Context& c,TimeNs now,Revision grant,
                    const std::string& id,TimeNs duration,double speed) {
    auto check=authentic(p.origin,c,now,"c1");
    if (!check.ok) return check;
    if (!grant || grant!=p.grant || id.empty() || p.stop_id!=id || !p.ack || !p.measured ||
        !p.stationary || !std::isfinite(p.abs_speed) || p.abs_speed<0 || !std::isfinite(speed) ||
        speed<0 || p.abs_speed>speed || duration<=0 || p.stable_ns<duration || p.stable_ns>p.origin.source_ns)
        return rejected("stop_unconfirmed");
    return {true,{}};
}
const char* port_name(Port p) {
    switch(p) {
    case Port::Map: return "map";
    case Port::GP: return "gp";
    case Port::LD: return "ld";
    case Port::LP: return "lp";
    case Port::Control: return "c1";
    }
    return "";
}
Check Inbox::bind(Context c,const std::array<std::string,5>& instances) {
    if (!valid(c) || std::any_of(instances.begin(),instances.end(),[](auto& v){return v.empty();}))
        return rejected("missing_identity");
    if (valid(context_) && (c.ego!=context_.ego || c.epoch<context_.epoch ||
        (c==context_ && instances==instances_))) return rejected("duplicate_or_older_binding");
    if (c.epoch!=context_.epoch) {
        last_time_=-1;
        previous_.clear();
        for (auto& retired:retired_) retired.clear();
    } else {
        if ((c.task==context_.task && c.composition<context_.composition) ||
            std::find(previous_.begin(),previous_.end(),c)!=previous_.end())
            return rejected("retired_context");
        if (c!=context_ && previous_.size()>=4096) return rejected("archive_required");
        for (std::size_t i=0;i<instances.size();++i) {
            if (retired_[i].count(instances[i])) return rejected("retired_instance");
            if (instances[i]!=instances_[i] && retired_[i].size()>=4096)
                return rejected("archive_required");
        }
        if (c!=context_) previous_.push_back(context_);
        for (std::size_t i=0;i<instances.size();++i)
            if (instances[i]!=instances_[i]) retired_[i].insert(instances_[i]);
    }
    if (c!=context_) {
        latest_.clear(); seen_.clear(); events_.clear();
    } else {
        const auto changed=[&](Port port) {
            const auto i=static_cast<std::size_t>(port);
            return instances[i]!=instances_[i];
        };
        for (auto it=latest_.begin();it!=latest_.end();)
            if (changed(it->first.first)) it=latest_.erase(it); else ++it;
        for (auto it=seen_.begin();it!=seen_.end();)
            if (changed(std::get<0>(it->first))) it=seen_.erase(it); else ++it;
        events_.erase(std::remove_if(events_.begin(),events_.end(),
            [&](const Message& m){return changed(m.port);}),events_.end());
    }
    context_=std::move(c);
    instances_=instances;
    return {true,{}};
}
Delivery Inbox::receive(const Message& m,TimeNs now) {
    const auto i=static_cast<std::size_t>(m.port);
    if (i>=instances_.size() || instances_[i]!=m.origin.instance || m.latency_ns<0 ||
        m.code.empty() || (m.track!=TrackType::Event && m.track!=TrackType::Business && m.track!=TrackType::Health))
        return {rejected("wrong_instance_or_track"),false,{}};
    auto check=authentic(m.origin,context_,now,port_name(m.port));
    if (!check.ok) return {check,false,{}};
    if (now<last_time_) return {rejected("epoch_required"),false,{}};
    last_time_=now;
    auto key=std::make_tuple(m.port,m.origin.instance,m.event);
    if (m.track==TrackType::Event) {
        if (m.event.empty()) return {rejected("event_id_required"),false,{}};
        auto prior=seen_.find(key);
        if (prior!=seen_.end()) {
            if (!same(prior->second.first,m)) return {rejected("conflicting_event"),false,{}};
            return {{true,{}},true,prior->second.second};
        }
        if (seen_.size()>=4096) return {rejected("event_capacity"),false,{}};
    }
    auto prior=last(m.port,m.track);
    if (prior && (m.origin.sequence<=prior->origin.sequence || m.origin.source_ns<prior->origin.source_ns))
        return {rejected("late_or_replayed"),false,{}};
    latest_[{m.port,m.track}]=m;
    if (m.track==TrackType::Event) {
        seen_[key]={m,"received"}; events_.push_back(m);
    }
    return {{true,{}},false,"received"};
}
Check Inbox::resolve(const Message& m,std::string result) {
    auto it=seen_.find({m.port,m.origin.instance,m.event});
    if (it==seen_.end() || result.empty() || result=="received" || !same(it->second.first,m))
        return rejected("not_received");
    if (it->second.second!="received" && it->second.second!=result) return rejected("terminal_conflict");
    it->second.second=std::move(result);
    return {true,{}};
}
const Message* Inbox::last(Port p,TrackType t) const {
    auto it=latest_.find({p,t});
    return it==latest_.end()?nullptr:&it->second;
}
Check Inbox::ready(TimeNs now) const {
    auto health=ready(TrackType::Health,now);
    return health.ok ? ready(TrackType::Business,now) : health;
}
Check Inbox::ready(TrackType t,TimeNs now) const {
    if (t!=TrackType::Health && t!=TrackType::Business) return rejected("invalid_track");
    if (now<last_time_) return rejected("epoch_required");
    for (Port p : {Port::Map,Port::GP,Port::LD,Port::LP,Port::Control}) {
        auto m=last(p,t);
        if (!m || !authentic(m->origin,context_,now,port_name(p)).ok || !m->usable)
            return {false,std::string(port_name(p))+(t==TrackType::Health?"_health":"_business")};
    }
    return {true,{}};
}
Delivery Retry::next(TimeNs now) {
    if (now<last_poll_ns) return {rejected("epoch_required"),false,{}};
    last_poll_ns=now;
    if (acknowledged) return {{true,{}},true,"acknowledged"};
    if (pending.track!=TrackType::Event || pending.event.empty() || interval_ns<=0 ||
        !authentic(pending.origin,pending.origin.context,now,port_name(pending.port)).ok)
        return {rejected("invalid_or_expired_event"),false,{}};
    if (now<next_ns) return {{true,{}},false,"wait"};
    if (attempts>=max_attempts) return {rejected("ack_timeout"),false,{}};
    if (!attempts) first_sent_ns=now;
    ++attempts;
    next_ns=interval_ns>pending.origin.deadline_ns-now ? pending.origin.deadline_ns : now+interval_ns;
    return {{true,{}},attempts>1,"send"};
}
Check Retry::acknowledge(const Origin& o,TimeNs now,const std::string& instance,
                         const std::string& id,const std::string& sender) {
    if (!attempts || first_sent_ns<0 || o.source_ns<first_sent_ns || now<last_poll_ns ||
        now>=pending.origin.deadline_ns || !authentic(o,pending.origin.context,now,"nav").ok ||
        o.instance!=instance || o.source_ns<pending.origin.source_ns ||
        sender!=pending.origin.instance || id!=pending.event) return rejected("ack_mismatch");
    last_poll_ns=now;
    acknowledged=true;
    return {true,{}};
}
Check FailureWindow::notice(const Context& c,const std::string& event,TimeNs now) {
    if (!valid(c) || event.empty() || now<0 || (last && now<*last)) return rejected("invalid_event_clock");
    if (first && (c.task!=scope.task || c.stage!=scope.stage || c.epoch!=scope.epoch || c.ego!=scope.ego))
        return rejected("new_scope_required");
    if (events.count(event)) return {true,"duplicate"};
    if (events.size()>=4096) return rejected("event_capacity");
    if (!first) { first=now; scope=c; }
    events.insert(event); last=now;
    return {true,{}};
}
TimeNs FailureWindow::duration(TimeNs now) const { return first && now>*first ? now-*first : 0; }
bool FailureWindow::reached(TimeNs now,std::size_t count,TimeNs interval) const {
    return last && now>=*last && count>0 && interval>=0 &&
        (events.size()>=count || duration(now)>=interval);
}
void FailureWindow::clear() { *this={}; }
Check Interlocks::raise(Incident item) {
    auto& k=item.key;
    if (k.source.empty() || k.section.empty() || k.event.empty() || item.why.empty() ||
        item.impact.empty() || item.remedy.empty() || item.clear_when.empty() || item.cleared ||
        item.since_ns<0 || item.risk<Risk::Wait || item.risk>Risk::Emergency)
        return rejected("invalid_incident");
    auto it=open_.find(k);
    if (it!=open_.end()) {
        const auto& old=it->second;
        if (item.why!=old.why || old.risk!=item.risk || item.since_ns!=old.since_ns)
            return rejected("incident_collision");
        return {true,"duplicate"};
    }
    for (const auto& old:history_)
        if (!(old.key<k) && !(k<old.key)) return rejected("released_event_reused");
    if (open_.size()>=4096) return rejected("incident_capacity");
    open_.emplace(k,item);
    return {true,{}};
}
Check Interlocks::clear_cause(const StopKey& k,TimeNs now) {
    auto it=open_.find(k);
    if (it==open_.end() || now<it->second.since_ns) return rejected("stale_clear");
    it->second.cleared=true;
    return {true,{}};
}
Check Interlocks::release(const StopKey& k,const Recovery& r) {
    auto it=open_.find(k);
    if (it==open_.end() || !it->second.cleared) return rejected("cause_active_or_unknown");
    const auto& i=it->second;
    if (!r.real_stop || !r.input_valid || !r.new_plan || !r.control_valid) return rejected("revalidation_required");
    if (i.risk>=Risk::Serious && (!r.rebuilt || !r.confirmed)) return rejected("manual_confirmation_required");
    if (i.risk==Risk::Emergency && (!r.reset || !r.reassessed)) return rejected("emergency_reset_required");
    if (history_.size()>=4096) return rejected("archive_required");
    history_.push_back(i); open_.erase(it);
    return {true,{}};
}
Risk Interlocks::highest() const {
    Risk r=Risk::Wait;
    for (auto& e:open_) r=std::max(r,e.second.risk);
    return r;
}
} // namespace p2::product
