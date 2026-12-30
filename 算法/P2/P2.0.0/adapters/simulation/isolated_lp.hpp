#pragma once
#include "deployment.hpp"
#include <nlohmann/json.hpp>
#include <memory>

// Private, same-image Linux endpoint for the S fault-recovery exercise.
// The business layer owns all decisions; the adapter owns processes and IPC.
namespace p2::simulation {
struct WorkerCall;
class IsolatedLP final: public product::MotionPort, public product::MotionEndpoint {
public:
    IsolatedLP();
    IsolatedLP(const IsolatedLP&)=delete;
    IsolatedLP& operator=(const IsolatedLP&)=delete;
    ~IsolatedLP() override;
    // Exclusive simulation modes. Only a deadline trial can request the
    // one-shot stall. Never delay a real controller or a production core.
    void initialize(const Context&, Revision commit, bool restart, bool timeout_trial=false,
                    const Installation* installation=nullptr);
    product::MotionEndpoint* endpoint() override {return installation_ ? this : nullptr;}
    product::MotionResult compute(const product::World&,const product::Constraints&,
                                  const RunningComposition&,ComputeBudget,bool trial) override;
    void prepare(Millis ms, bool exit_request, bool block_request=false);
    product::MotionResult evaluate(const product::World&,const product::Constraints&) override;
    // This is process availability only. After a deadline the same process
    // is retained for evidence, but no further execution request is accepted.
    bool available() const override {return fd_>=0;}
    Revision generation() const override {return generation_;}
    bool quarantined() const override;
    nlohmann::json trace() const;
private:
    struct Trial;
    std::unique_ptr<Trial> trial_;
    void launch();
    product::MotionResult exchange(const World&,const Constraints&,WorkerCall);
    std::optional<Installation> installation_;
    std::string worker_instance_;
    Revision last_trial_{},last_instance_{},trial_instance_{};
    std::string last_trial_speed_,activation_reason_;
    double trial_peak_{};
    int fd_{-1},pid_{-1},old_{-1},code_{-1};
    Context context_;
    Revision generation_{},commit_{},plans_{},last_seq_{};
    Millis offline_{-1}, restarted_{-1}, tick_{-50};
    bool restart_{};
    std::uint64_t born_{},old_born_{};
    std::size_t sent_{},received_{};
};
} // namespace p2::simulation
