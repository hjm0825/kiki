#pragma once
#include <p2/execution.hpp>
#include <nlohmann/json.hpp>

namespace p2::simulation {
using namespace p2::product;
struct Installation {
    Composition native;
    PluginIdentity selected;
    std::string process;
    std::optional<PluginIdentity> resume_speed;
    double minimum_m{};
};
// Simulator-only activation calibration. It does not change the native
// speed solver or the public vehicle/control contract.
Check initialize_speed(SpeedPlugin&,const World&,const Constraints&,double minimum_m);
class Installed final : public ExecutionBinding {
public:
    explicit Installed(const Installation& x)
        :ExecutionBinding(x.native,x.selected,x.process,{},x.resume_speed),
         candidate_(x.resume_speed),minimum_(x.minimum_m) {}
    std::unique_ptr<SpeedPlugin> open_speed(const std::string& id) const override {
        if (candidate_ && id==candidate_->id) return make_capped_speed(*candidate_);
        if (id!=selection().speed.id) return {};
        return make_capped_speed(selection().speed);
    }
    Check initialize_execution(SpeedPlugin& plugin,const World& w,const Constraints& ld) const override {
        return initialize_speed(plugin,w,ld,minimum_);
    }
private:
    std::optional<PluginIdentity> candidate_;
    double minimum_;
};
std::string executable_sha256();
std::string instance(const std::string& token,int pid,std::uint64_t ticks);
void confirm_controller(const std::string& task,const std::string& identity);
Installation install(const nlohmann::json& request,const std::string& token);
nlohmann::json registration(const Installation&);
nlohmann::json describe(const Installation&);
void report(nlohmann::json&,const Outcome&,const ExecutionBinding*);
} // namespace p2::simulation
