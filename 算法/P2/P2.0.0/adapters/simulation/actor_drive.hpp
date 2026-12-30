#pragma once
// Private S simulator input. No fault configuration or physical-vehicle channel.
#include <p2/rules.hpp>
#include <nlohmann/json.hpp>
#include <cmath>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>

namespace p2::simulation {
class ActorDrive {
    using Json=nlohmann::json;
    using Track=product::Track;
    using Reason=product::HaltReason;
    struct Reading {
        std::uint64_t id{},created{};
        Millis stamp{-1};
        double x{},y{},yaw{},length{},width{};
        bool open{};
    };
    Reading last_{};
    Json context_{};
    std::uint64_t actor_{},created_{};
    Millis latest_{-1};
    bool enabled_{};

    static bool natural(const Json& v) { return v.is_number_unsigned(); }
    static bool finite(const Json& v) { return v.is_number() && std::isfinite(v.get<double>()); }
    static bool equal_time(const Json& v,Millis t) {
        return t>=0 && natural(v) && v.get<std::uint64_t>()==static_cast<std::uint64_t>(t);
    }
    static bool fresh(const Json& h,const Json& ctx,Millis t) {
        return h.is_object() && h.at("context")==ctx && h.at("instance")==ctx.at("task") &&
            h.at("source")=="perception" && equal_time(h.at("stamp_ms"),t) &&
            equal_time(h.at("sequence"),t/50+1) && natural(h.at("expires_ms")) &&
            h.at("expires_ms").get<std::uint64_t>()>static_cast<std::uint64_t>(t) &&
            h.at("expires_ms").get<std::uint64_t>()<=static_cast<std::uint64_t>(t+100) &&
            equal_time(h.at("version"),1);
    }

    static Track* associate(const Json& obs,product::World& world,Reading& r,double speed) {
        const std::string id=std::to_string(r.id);
        Track* selected=nullptr;
        for (auto& target:world.tracks) {
            if (target.id!=id) continue;
            if (selected || target.kind!=product::TrackKind::Vehicle ||
                    target.occluded || target.visible_fragment || target.halt!=Reason::Unknown)
                return nullptr;
            selected=&target;
        }
        if (!selected || !obs.at("objects").is_array()) return nullptr;
        bool found=false;
        for (const auto& o:obs.at("objects")) {
            if (o.at("id")!=id) continue;
            const auto& pose=o.at("pose");
            if (found || o.at("kind")!="vehicle" || o.at("dynamic")!=true ||
                !finite(o.at("length")) || !finite(o.at("width")) ||
                !finite(o.at("vx")) || !finite(o.at("vy")) ||
                !finite(pose.at("x")) || !finite(pose.at("y")) || !finite(pose.at("yaw"))) return nullptr;
            const double vx=o.at("vx"),vy=o.at("vy");
            if ((r.open && (vx!=0. || vy!=0.)) || std::abs(std::hypot(vx,vy)-speed)>1.e-8) return nullptr;
            r.x=pose.at("x"); r.y=pose.at("y"); r.yaw=pose.at("yaw");
            r.length=o.at("length"); r.width=o.at("width");
            if (!(r.length>0. && r.width>0.)) return nullptr;
            found=true;
        }
        return found ? selected : nullptr;
    }

    static bool stable(const Reading& a,const Reading& b) {
        // S reconstructs a measured polygon in the current ego frame.
        // Use only the rounding allowance of that geometry reconstruction.
        return a.open && b.open && a.stamp+50==b.stamp && a.id==b.id && a.created==b.created &&
               std::hypot(a.x-b.x,a.y-b.y)<=1.e-8 && std::abs(a.yaw-b.yaw)<=1.e-8 &&
               std::abs(a.length-b.length)<=1.e-8 && std::abs(a.width-b.width)<=1.e-8;
    }
public:
    static constexpr const char* protocol="S.actor.drive/1";
    void start(const Json& request) {
        if (!request.contains("actor_drive")) return;
        if (enabled_ || request.at("actor_drive")!=protocol || request.contains("private_lp") ||
                request.contains("static_centres")) throw std::invalid_argument("drive_input_not_available");
        enabled_=true;
    }
    bool enabled() const { return enabled_; }

    Json observe(const Json& scene,const Json& obs,const Json& ctx,Millis t,product::World& world) {
        if (!enabled_) {
            if (scene.contains("actor_drive")) throw std::invalid_argument("unexpected_drive_input");
            return nullptr;
        }
        // A fresh World is constructed on each step. Never carry a halt reason
        // across a packet loss, rejection, invisible target or moving observation.
        const auto previous=last_;
        last_=Reading{};
        Json ack={{"at_ms",t},{"state","rejected"},{"source",nullptr},{"target",nullptr},
                  {"mapped",false},{"previous_ms",nullptr}};
        if (t<0 || t%50 || t<=latest_ || t>std::numeric_limits<Millis>::max()-100) return ack;
        latest_=t;
        if (!scene.contains("actor_drive") || scene.at("actor_drive").is_null()) {
            ack["state"]="absent";
            return ack;
        }
        try {
            const auto& v=scene.at("actor_drive");
            if (!v.is_object() || v.size()!=11 || v.at("source")!=protocol ||
                v.at("token")!=ctx.at("task") || !v.at("token").is_string() ||
                !natural(v.at("epoch")) || v.at("epoch")!=ctx.at("epoch") ||
                !equal_time(v.at("source_ms"),t) || !equal_time(v.at("expires_ms"),t+50) ||
                !equal_time(v.at("sequence"),t/50+1) || !natural(v.at("actor_id")) ||
                !equal_time(v.at("created_ms"),0) || !v.at("connected").is_boolean() ||
                !finite(v.at("speed_mps")) || !finite(v.at("displacement_m")) ||
                obs.at("complete")!=true || !fresh(obs.at("header"),ctx,t)) return ack;
            const double speed=v.at("speed_mps"),delta=v.at("displacement_m");
            Reading now;
            now.id=v.at("actor_id"); now.created=v.at("created_ms"); now.stamp=t;
            now.open=!v.at("connected").get<bool>();
            constexpr std::uint64_t base=0xc0000000ULL;
            if (now.id<=base || now.id>=base+(1ULL<<29) || speed<0. || delta<0. ||
                (now.open && (speed!=0. || delta!=0.)) ||
                (actor_ && (actor_!=now.id || created_!=now.created || context_!=ctx))) return ack;
            auto* accepted=associate(obs,world,now,speed);
            if (!accepted) return ack;
            // Bind this source to its first measured healthy vehicle, never to
            // an open-contact label arriving without earlier live evidence.
            if (!actor_) {
                if (now.open || speed<=0.) return ack;
                context_=ctx;
                actor_=now.id;
                created_=now.created;
            }
            if (now.open && previous.open && previous.stamp+50==t && !stable(previous,now)) return ack;
            last_=now;
            ack["source"]=v;
            ack["target"]=accepted->id;
            ack["state"]=now.open ? "pending" : "connected";
            if (stable(previous,now)) {
                accepted->halt=Reason::Disabled;
                ack["mapped"]=true;
                ack["previous_ms"]=previous.stamp;
                ack["state"]="open";
            }
            return ack;
        } catch (const Json::exception&) {
            return ack;
        }
    }
};
} // namespace p2::simulation
