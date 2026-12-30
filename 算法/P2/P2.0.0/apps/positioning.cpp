#include <p2/positioning.hpp>
#include <algorithm>
#include <cmath>
namespace p2::product {
PositionTrace Positioning::state() const {return {gate_.pending(),active_,mode_,result_,verified_};}
Check Positioning::before(World& w,const std::optional<PositionFix>& fix,const std::optional<ModeResult>& reply) {
    const auto& c=w.ego.header.context;
    const auto now=w.now_ns;
    const auto reject=[&](const std::string& why) {
        verified_=false; result_=why; w.localization_invalid=true;
        return Check{false,why};
    };
    verified_=false;
    if (std::any_of(w.signals.begin(),w.signals.end(),[](const auto& e){
            return e.header.source=="localization" || e.header.source=="localization_current";
        })) return reject("unverified_localization_grant");
    const auto local=[](const auto& z){return z.kind==RuleKind::Localization;};
    if (!fix && !reply && !active_ && !gate_.pending() && std::none_of(w.zones.begin(),w.zones.end(),local))
        return {true,{}};
    if (!fix || !fresh(fix->header,c,now/1000000) || fix->header.source!="localization" ||
        fix->header.instance!=c.task || fix->header.stamp_ms!=w.ego.header.stamp_ms ||
        fix->header.sequence!=w.ego.header.sequence || fix->mode.empty() || !fix->quality ||
        !valid(fix->measured) || distance(fix->measured,w.ego.pose)>.12 ||
        std::abs(wrap(fix->measured.yaw-w.ego.pose.yaw))>.14) return reject("localization_unverified");
    if (gate_.pending() && now>=gate_.pending()->deadline_ns) return reject("localization_timeout");
    // A stationary mode change has two separate observations: the stop
    // before the switch and C1's actual hold during the confirmation tick.
    const auto stationary=[&] {
        if (!w.control || !w.control->measured || !w.control->stopped ||
            w.control->grant!=w.permission.grant || !w.control->grant ||
            !std::isfinite(w.ego.speed) || std::abs(w.ego.speed)>.005) return false;
        const auto& h=w.control->header;
        return fresh(h,c,now/1000000) && h.source=="c1" && h.instance==c.task &&
               h.stamp_ms<w.ego.header.stamp_ms;
    };
    if (confirmation_hold_) {
        if (!stationary() || w.control->header.stamp_ms!=*confirmation_hold_ ||
            w.control->grant!=hold_grant_) return reject("localization_hold_unverified");
        confirmation_hold_.reset();
    }
    if (reply) {
        if (!gate_.pending() || reply->origin.instance!=c.task ||
            reply->origin.source_ns!=now || reply->origin.sequence!=fix->header.sequence)
            return reject("unknown_localization_response");
        if (auto ok=gate_.accept(*reply,now); !ok.ok) return reject(ok.reason);
        if (!reply->acknowledged || !reply->confirmed || !gate_.usable() ||
            reply->actual_mode!=fix->mode || reply->jump || !reply->quality)
            return reject("localization_not_confirmed");
        if (!reply->request.rolling) {
            if (!stationary()) return reject("localization_stop_lost");
            w.stop_requested=true;
            confirmation_hold_=w.ego.header.stamp_ms;
            hold_grant_=w.control->grant;
        }
        active_=reply->request; result_="verified_switch";
    } else if (!mode_.empty() && mode_!=fix->mode) return reject("unexpected_localization_mode");
    mode_=fix->mode;
    // A continuous original fix is evidence for this tick only. It cannot
    // authorize the destination mode or impersonate a completed handover.
    for (const auto& z:w.zones) {
        if (z.kind!=RuleKind::Localization || !z.moving_switch ||
            (active_ && active_->region==z.id)) continue;
        const auto& pending=gate_.pending();
        if (pending && pending->region!=z.id) continue;
        auto origin=fix->header;
        origin.source="localization_current";
        w.signals.push_back({origin,z.id,pending?pending->request:"",fix->mode,
                             pending?pending->visit:0,false,true,true});
    }
    if (active_) {
        const auto& sw=*active_;
        if (sw.mode!=mode_ || sw.context!=c || !gate_.usable()) return reject("localization_binding_lost");
        // Revalidate the current actual fix every tick. One ACK never grants a
        // different region or another visit to this region.
        w.signals.push_back({fix->header,sw.region,sw.request,sw.mode,sw.visit,true,true,true});
        verified_=true;
    }
    return {true,{}};
}
Check Positioning::after(const World& w,const Constraints& limits) {
    bool keep=false;
    for (const auto& v:limits.visits) {
        const auto z=std::find_if(w.zones.begin(),w.zones.end(),[&](const auto& zone){
            return zone.id==v.zone && zone.kind==RuleKind::Localization;
        });
        if (z==w.zones.end() || !v.inside) continue;
        if (active_ && active_->region==v.zone && active_->visit==v.visit && active_->request==v.request) {
            if (!v.granted || !verified_) return {false,"localization_grant_missing"};
            keep=true; continue;
        }
        if (gate_.pending() && gate_.pending()->request!=v.request) return {false,"overlapping_localization_requests"};
        if (gate_.pending()) continue;
        const bool stopped=v.complete && w.control && w.control->measured && w.control->stopped &&
                           w.control->grant==w.permission.grant && w.ego.speed<=.005;
        if (!z->moving_switch && !stopped) {result_="waiting_for_measured_stop";continue;}
        SwitchRecord req{v.zone,v.request,z->target_mode,v.visit,w.direction,z->moving_switch,
                         w.permission.context,w.now_ns,w.now_ns+2000000000};
        if (auto ok=gate_.request(req,stopped,w.now_ns); !ok.ok) return ok;
        result_="awaiting_localization"; verified_=false;
    }
    if (!keep) {active_.reset(); verified_=false;}
    return {true,{}};
}
} // namespace p2::product
