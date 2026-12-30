#include "isolated_lp.hpp"
#include "lp_message.hpp"
#include <cerrno>
#include <csignal>
#include <fstream>
#include <poll.h>
#include <sys/timerfd.h>
#include <time.h>
#include <sstream>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

namespace p2::simulation {
namespace {
void require(bool ok,const char* code) {
    if (!ok) throw std::runtime_error(code);
}
void io(int fd,char* data,std::size_t n,bool send) {
    while (n) {
        auto used=send?::send(fd,data,n,MSG_NOSIGNAL) : ::recv(fd,data,n,0);
        if (used<0 && errno==EINTR) continue;
        require(used>0,"lp_channel_closed");
        data+=used; n-=static_cast<std::size_t>(used);
    }
}
std::size_t publish(int fd,Message& x) {
    std::size_t n=x.bytes.size();
    io(fd,reinterpret_cast<char*>(&n),sizeof(n),true);
    io(fd,x.bytes.data(),n,true);
    return n+sizeof(n);
}
Message read_message(int fd) {
    Message x(true); std::size_t n{};
    io(fd,reinterpret_cast<char*>(&n),sizeof(n),false);
    require(n && n<=Message::maximum,"lp_message_bounds");
    x.bytes.resize(n);
    io(fd,x.bytes.data(),n,false);
    return x;
}
std::uint64_t start_ticks() {
    std::ifstream stream("/proc/self/stat");
    std::string stat,field;
    std::getline(stream,stat);
    std::istringstream s(stat.substr(stat.rfind(')')+2));
    for (int i=3;i<=22;++i) require(bool(s>>field),"lp_process_identity");
    return std::stoull(field);
}
int collect(int pid) {
    int status{};
    pid_t done{};
    do done=::waitpid(pid,&status,0); while (done<0 && errno==EINTR);
    if (done!=pid || !WIFEXITED(status)) return -1;
    return WEXITSTATUS(status);
}

enum class Request: unsigned char { Sync, Plan, Exit, DelayPlan };

constexpr SceneTime billion=1000000000;
constexpr SceneTime worker_budget=16000000; // inner deadline, below 32 ms IPC and 50 ms world tick
constexpr SceneTime stall_delay=150000000;
constexpr unsigned solve_checkpoint=3;
constexpr std::size_t max_proof=8192;

SceneTime monotonic() {
    timespec ts{};
    require(::clock_gettime(CLOCK_MONOTONIC,&ts)==0,"lp_clock");
    return ts.tv_sec*billion+ts.tv_nsec;
}
timespec instant(SceneTime ns) {
    return {static_cast<time_t>(ns/billion),static_cast<long>(ns%billion)};
}

void send_proof(int fd,const Message& msg) {
    require(fd>=0 && !msg.bytes.empty() && msg.bytes.size()<=max_proof,"lp_proof_size");
    ssize_t n;
    do n=::send(fd,msg.bytes.data(),msg.bytes.size(),MSG_DONTWAIT|MSG_NOSIGNAL);
    while (n<0 && errno==EINTR);
    require(n==static_cast<ssize_t>(msg.bytes.size()),"lp_proof_send");
}

// Local to one isolated, single-threaded LP child. The first deadline probe
// is before search; the next ones are inside Motion::plan's solve path. Only
// a request that actually reaches that path can produce an entry receipt.
struct Stall {
    int channel;
    SolveStamp stamp;
    SceneTime resumed{};
};
thread_local Stall* active_stall=nullptr;
SceneTime trial_clock() {
    require(active_stall!=nullptr,"lp_missing_trial");
    auto& stall=*active_stall;
    auto& s=stall.stamp;
    if (s.checkpoint<solve_checkpoint && ++s.checkpoint==solve_checkpoint) {
        s.entered_ns=monotonic();
        require(s.entered_ns>=s.request_ns && s.entered_ns<s.deadline_ns,"lp_not_in_time");
        Message e;
        auto kind=ProofType::Entered;
        e.fields(kind,s);
        send_proof(stall.channel,e);
        const auto end=instant(s.entered_ns+stall_delay);
        int status;
        do status=::clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&end,nullptr);
        while (status==EINTR);
        stall.resumed=monotonic();
        require(!status && stall.resumed>=s.entered_ns+stall_delay,"lp_stall_interrupted");
    }
    // Never advance the clock artificially or substitute the deadline.
    return monotonic();
}
void delayed_solve(Motion& lp,const World& w,const Constraints& limits,Stall& stall,const SpeedPlugin* speed) {
    MotionSelection selection{};
    selection.speed=speed;
    selection.monotonic_ns=trial_clock;
    selection.deadline_ns=stall.stamp.deadline_ns;
    active_stall=&stall;
    auto outcome=lp.plan(w,limits,selection);
    active_stall=nullptr;
    auto returned=monotonic();
    Message result;
    auto kind=ProofType::Returned;
    auto count=outcome.trajectory.points.size();
    auto timed=outcome.timed.size();
    result.fields(kind,stall.stamp,stall.resumed,returned,outcome.result,outcome.reason,
                  outcome.accepted,count,timed,outcome.request_stop);
    send_proof(stall.channel,result);
}

bool moving(const World& w,const MotionResult& m) {
    return w.permission.phase==Phase::Running && w.permission.move && m.accepted &&
           m.result==PlanStatus::Success && m.trajectory.grant==w.permission.grant &&
           m.trajectory.header.context==w.permission.context &&
           m.trajectory.header.sequence==w.ego.header.sequence &&
           !m.trajectory.points.empty() && m.trajectory.points.front().speed>0.;
}

bool admissible(const World& w,const Constraints& limits,Revision seq,Revision previous,
                Revision prior_grant,Millis previous_expiry) {
    const auto& c=w.permission.context;
    const auto t=w.now_ns/scene_ms;
    const auto current=[&](const Header& h,const char* source) {
        return fresh(h,c,t) && h.instance==c.task && h.source==source && h.stamp_ms==t;
    };
    return previous && seq==previous+1 && w.permission.grant==prior_grant &&
           w.permission.move && w.permission.phase==Phase::Running && previous_expiry>t &&
           w.ego.measured && w.ego.speed>.05 && w.ego.speed<=w.vehicle.max_speed &&
           current(w.ego.header,"vehicle") && current(w.observations.header,"perception") &&
           w.observations.complete && fresh(w.route.header,c,t) && w.route.header.source=="gp" &&
           w.control && w.control->measured && !w.control->stopped && w.control->grant==prior_grant &&
           fresh(w.control->header,c,t) && w.control->header.instance==c.task &&
           w.control->header.source=="c1" && w.control->header.sequence==previous &&
           w.control->header.stamp_ms==t-50 &&
           !w.stop_requested && !w.localization_invalid && limits.valid && !limits.stop &&
           current(limits.header,"ld") && limits.header.sequence==seq && limits.stamp_ns==w.now_ns &&
           limits.observation_sequence==w.observations.header.sequence;
}
// Spawned exclusively by a single-threaded simulator process. The LP owns
// no chassis, ROS, planner stdin, planner stdout, or file-writer capability.
[[noreturn]] void serve(int fd,int parent,int channel) {
    ::close(STDIN_FILENO); ::close(STDOUT_FILENO);
    if (::prctl(PR_SET_NAME,"p2_lp",0,0,0)!=0 ||
        ::prctl(PR_SET_PDEATHSIG,SIGTERM)!=0 || ::getppid()!=parent) ::_exit(70);
    try {
        const MotionConfig config{};
        Motion lp(config);
        auto pid=::getpid();
        auto born=start_ticks();
        Revision epoch=0,commit=0,previous=0,prior_grant=0;
        Millis previous_expiry=0;
        bool used_delay=false;
        Context context;
        std::optional<Installation> installation;
        std::unique_ptr<SpeedPlugin> active_speed,prepared_speed;
        bool must_revalidate=false;
        std::string controller;
        Revision instance_id{},prepared{},trial_seq{},applied_grant{};
        std::vector<char> prepared_input;
        std::string live_speed;
        while (true) {
            auto msg=read_message(fd);
            Request op{};
            Revision generation{};
            msg.fields(op,generation);
            if (op==Request::Exit && generation==epoch) ::_exit(75);
            Message reply;
            if (op==Request::Sync) {
                require(!epoch && generation>0,"lp_repeated_reset");
                epoch=generation;
                std::string installed;
                msg.fields(context,commit,installed);
                msg.finish();
                require(valid(context) && commit>0,"lp_missing_commit");
                if (!installed.empty()) {
                    // Resolve this process's linked implementations, actual
                    // image and effective parameters before any solver call.
                    installation=install(nlohmann::json::parse(installed),context.task);
                    installed=describe(*installation).dump();
                }
                reply.fields(pid,parent,born,epoch,context,commit,installed);
            } else {
                const bool block=op==Request::DelayPlan;
                require((op==Request::Plan || block) && generation==epoch && epoch>0 &&
                        !used_delay && (!block || channel>=0),"lp_wrong_instance");
                World world;
                Constraints limits;
                msg.fields(world,limits);
                SceneTime request{},deadline{};
                WorkerCall call;
                if (block) msg.fields(request,deadline);
                else msg.field(call);
                msg.finish();
                auto seq=world.ego.header.sequence;
                require(seq>previous && world.permission.context==context &&
                        world.ego.header.context==context && limits.header.context==context,
                        "lp_wrong_input");
                if (block) {
                    require(epoch==1 && request>0 && deadline>request && deadline-request==worker_budget &&
                            admissible(world,limits,seq,previous,prior_grant,previous_expiry),"lp_delay_scope");
                    used_delay=true;
                    Stall stall{channel,{pid,parent,born,epoch,commit,seq,prior_grant,context,
                                world.now_ns/scene_ms,request,deadline}};
                    require(!installation || (instance_id && world.profile && world.body &&
                            (!active_speed || active_speed->supports(world,limits).ok)),
                            "lp_delay_without_active_plugin");
                    delayed_solve(lp,world,limits,stall,active_speed.get());
                    continue; // the normal results channel never sees a timed-out trajectory
                }
                MotionSelection selected;
                std::string activation_reason;
                std::unique_ptr<SpeedPlugin> candidate;
                if (installation && call.instance) {
                    const bool swap=instance_id && call.instance!=instance_id;
                    const auto& expected=(swap || instance_id>1) && installation->resume_speed ?
                        *installation->resume_speed : installation->selected;
                    require(epoch==1 && world.profile && world.body && world.permission.move &&
                            world.permission.phase==Phase::Running && call.deadline>monotonic() &&
                            call.speed==expected.id &&
                            (controller.empty() || controller==call.controller),"lp_deployment_scope");
                    confirm_controller(context.task,call.controller);
                    controller=call.controller;
                    selected.monotonic_ns=monotonic;
                    selected.deadline_ns=call.deadline;
                    if (swap) {
                        // This worker owns no authorization. Reject any attempt
                        // to use a second solver outside the one stationary
                        // boundary already checked by NAV and the parent.
                        require(installation->resume_speed && channel<0 && instance_id==1 &&
                                call.instance==2 && applied_grant>0 &&
                                world.permission.grant==applied_grant+2 &&
                                world.permission.reason=="resumed" && !world.control &&
                                world.ego.measured && world.ego.speed<=.005 &&
                                seq>previous+1 && limits.valid && !limits.stop && !world.stop_requested &&
                                call.speed!=live_speed,"lp_resume_not_authorized");
                    } else if (instance_id) {
                        require(call.speed==live_speed,"lp_silent_speed_change");
                    } else {
                        require(call.instance==1,"lp_wrong_first_instance");
                    }
                    if (call.trial) {
                        require(seq>trial_seq && !must_revalidate,"lp_trial_replay");
                        prepared_speed.reset();
                        trial_seq=seq;
                        prepared=0;
                        prepared_input.clear();
                    } else if (!instance_id || swap) {
                        Message input;
                        input.fields(world,limits);
                        require(prepared==call.instance && seq==trial_seq &&
                                prepared_input==input.bytes,"lp_unprepared_instance");
                        prepared=0;
                        prepared_input.clear();
                        if (swap) {
                            require(bool(prepared_speed),"lp_missing_execution_plugin");
                            active_speed=std::move(prepared_speed);
                        }
                    } else {
                        require(prepared!=2 || instance_id==2,"lp_retired_instance");
                        if (must_revalidate) {
                            Message input;
                            input.fields(world,limits);
                            require(seq==trial_seq && prepared_input==input.bytes,
                                    "lp_wrong_fallback_cycle");
                            must_revalidate=false;
                            prepared_input.clear();
                        }
                    }
                    auto& plugin=call.trial ? candidate : active_speed;
                    if (call.speed!=installation->native.speed.id && !plugin) {
                        plugin=make_capped_speed(expected);
                        require(plugin && plugin->initialize(world,limits).ok,"lp_plugin_init");
                    }
                    if (plugin) {
                        const auto actual=plugin->resolved();
                        require(plugin->supports(world,limits).ok && plugin->identity()==call.speed &&
                                actual.id==call.speed &&
                                actual.parameters_sha256==expected.parameters_sha256 &&
                                actual.build_sha256==expected.build_sha256,
                                "lp_plugin_changed");
                        selected.speed=plugin.get();
                    }
                } else {
                    // The restarted process can only rebuild a fresh stationary
                    // plan as health evidence. It has no movement authority.
                    require(!call.instance && !call.trial && (!installation ||
                        (epoch>1 && !world.permission.move && world.permission.phase==Phase::Held)),
                        "lp_missing_binding");
                }
                MotionResult plan;
                if (call.trial) {
                    // An independent, disposable trial. The active solver's
                    // mutable state is never the candidate's working state.
                    auto preview=call.instance!=instance_id ? Motion(config) : lp;
                    plan=preview.plan(world,limits,selected);
                    if (plan.accepted && !plan.request_stop && plan.result==PlanStatus::Success &&
                        plan.path_algorithm=="offset.v1" && plan.speed_algorithm==call.speed) {
                        Message input;
                        input.fields(world,limits);
                        prepared_input=std::move(input.bytes);
                        prepared=call.instance;
                        if (instance_id && instance_id!=call.instance) {
                            require(installation && installation->resume_speed,"lp_missing_resume");
                            prepared_speed=make_capped_speed(*installation->resume_speed);
                            require(bool(prepared_speed),"lp_missing_execution_plugin");
                            auto status=initialize_speed(*prepared_speed,world,limits,installation->minimum_m);
                            if (!status.ok) {
                                require(status.reason=="capped_initialization_distance",
                                        "lp_execution_init_failed");
                                activation_reason=status.reason;
                                prepared=0;
                                prepared_speed.reset();
                                must_revalidate=true;
                            }
                        }
                    }
                } else {
                    previous=seq;
                    plan=lp.plan(world,limits,selected);
                    if (call.instance && plan.accepted) {
                        instance_id=call.instance;
                        live_speed=call.speed;
                        applied_grant=world.permission.grant;
                    }
                }
                if (!call.trial && channel>=0) {
                    prior_grant=world.permission.grant;
                    previous_expiry=moving(world,plan) ? plan.trajectory.header.expires_ms : 0;
                }
                reply.fields(pid,born,epoch,seq,call,plan,activation_reason);
            }
            publish(fd,reply);
        }
    } catch (...) { ::_exit(74); }
}
} // namespace


struct IsolatedLP::Trial {
    enum class State { Ready, Armed, Pending, Discarded, Invalid };
    State state{State::Ready};
    int fd{-1},child{-1},timer{-1};
    Revision prior_grant{};
    Millis previous_expiry{};
    SolveStamp expected{};
    SceneTime sent{},entry_read{},expired{},resumed{},returned{},discarded{};
    std::uint64_t expirations{};
    std::size_t entry_bytes{},late_bytes{};
    std::string reason,late_code;
    bool late_accepted{};
    std::size_t late_points{};

    Trial() {
        int ends[2]{};
        require(::socketpair(AF_UNIX,SOCK_SEQPACKET|SOCK_NONBLOCK|SOCK_CLOEXEC,0,ends)==0,
                "lp_proof_pair");
        fd=ends[0]; child=ends[1];
        expected.at_ms=-1;
    }
    Trial(const Trial&)=delete;
    Trial& operator=(const Trial&)=delete;
    ~Trial() {
        if (timer>=0) ::close(timer);
        if (fd>=0) ::close(fd);
        if (child>=0) ::close(child);
    }
    const char* name() const {
        switch (state) {
        case State::Ready: return "ready";
        case State::Armed: return "armed";
        case State::Pending: return "pending";
        case State::Discarded: return "discarded";
        case State::Invalid: return "invalid";
        }
        return "invalid";
    }
    void identity(const SolveStamp& x) const {
        const auto& y=expected;
        require(x.pid==y.pid && x.parent==y.parent && x.start_ticks==y.start_ticks &&
                x.generation==y.generation && x.commit==y.commit && x.seq==y.seq &&
                x.grant==y.grant && x.context==y.context && x.at_ms==y.at_ms &&
                x.request_ns==y.request_ns && x.deadline_ns==y.deadline_ns &&
                x.checkpoint==solve_checkpoint && x.request_ns<=x.entered_ns &&
                x.entered_ns<x.deadline_ns,"lp_wrong_trial");
    }
    // The socket retains packet boundaries. Never wait for fragments or
    // accept a truncated proof as a complete receipt.
    bool receive(Message& packet) const {
        packet.bytes.resize(max_proof);
        const auto n=::recv(fd,packet.bytes.data(),max_proof,MSG_DONTWAIT|MSG_TRUNC);
        if (n<0 && (errno==EAGAIN || errno==EWOULDBLOCK || errno==EINTR)) return false;
        require(n>0 && static_cast<std::size_t>(n)<=max_proof,"lp_proof_read");
        packet.bytes.resize(static_cast<std::size_t>(n));
        return true;
    }
    void arm_and_send(int normal,Message& request) {
        timer=::timerfd_create(CLOCK_MONOTONIC,TFD_CLOEXEC|TFD_NONBLOCK);
        require(timer>=0,"lp_timer_create");
        auto& s=expected;
        s.request_ns=monotonic();
        s.deadline_ns=s.request_ns+worker_budget;
        request.fields(s.request_ns,s.deadline_ns);
        itimerspec times{};
        times.it_value=instant(s.deadline_ns);
        require(::timerfd_settime(timer,TFD_TIMER_ABSTIME,&times,nullptr)==0,"lp_timer_arm");

        // The admitted local straight-road request fits in the private
        // socket's send window. A short send is an IPC failure, not a timeout.
        auto n=request.bytes.size();
        iovec spans[2]{{&n,sizeof(n)},{request.bytes.data(),n}};
        msghdr msg{};
        msg.msg_iov=spans; msg.msg_iovlen=2;
        const auto written=::sendmsg(normal,&msg,MSG_NOSIGNAL|MSG_DONTWAIT);
        sent=monotonic();
        require(written==static_cast<ssize_t>(sizeof(n)+n),"lp_delay_send");
    }
    void wait_for_cutoff() {
        pollfd fds[2]{{timer,POLLIN,0},{fd,POLLIN,0}};
        for (;;) {
            const auto n=::poll(fds,2,-1);
            if (n<0 && errno==EINTR) continue;
            require(n>0 && !(fds[0].revents&(POLLERR|POLLHUP|POLLNVAL)),"lp_timer_wait");
            // An entry read after the deadline cannot establish that the
            // worker was already inside the solver at the cutoff.
            if (fds[0].revents&POLLIN) {
                auto got=::read(timer,&expirations,sizeof(expirations));
                if (got<0 && errno==EINTR) continue;
                expired=monotonic();
                require(got==static_cast<ssize_t>(sizeof(expirations)) && expirations==1 &&
                        expired>=expected.deadline_ns,"lp_timer_missing");
                if (entry_read && entry_read<expected.deadline_ns) {
                    state=State::Pending;
                } else {
                    reason="lp_entry_not_proven";
                }
                return;
            }
            require(!(fds[1].revents&(POLLERR|POLLHUP|POLLNVAL)),"lp_proof_link");
            if (!(fds[1].revents&POLLIN)) continue;
            Message packet(true);
            if (!receive(packet)) continue;
            const auto at=monotonic();
            SolveStamp actual;
            ProofType kind{};
            packet.fields(kind,actual); packet.finish();
            identity(actual);
            require(kind==ProofType::Entered && !entry_read && actual.entered_ns<=at,
                    "lp_invalid_entry");
            expected=actual;
            entry_read=at;
            entry_bytes=packet.bytes.size();
        }
    }
    MotionResult inject(IsolatedLP& port,const World& w,const Constraints& c) {
        state=State::Invalid; // fail closed, even if validation or IPC throws
        require(admissible(w,c,w.ego.header.sequence,port.last_seq_,prior_grant,previous_expiry),
                "lp_delay_precondition");
        expected={port.pid_,::getpid(),port.born_,port.generation_,port.commit_,
                  w.ego.header.sequence,w.permission.grant,w.permission.context,port.tick_};
        Request op=Request::DelayPlan;
        Message request;
        World current=w;
        Constraints limits=c;
        request.fields(op,port.generation_,current,limits);
        arm_and_send(port.fd_,request);
        port.sent_=request.bytes.size()+sizeof(std::size_t);
        wait_for_cutoff();
        ::close(timer); timer=-1;
        // The supervisor reports its own deadline, not a worker result.
        // No trajectory, motion grant, or acknowledgement is carried forward.
        MotionResult out;
        out.accepted=false;
        out.result=PlanStatus::Timeout;
        out.reason=out.block=out.trajectory.reason="lp_worker_timeout";
        out.state=MotionState::Stopping;
        out.safety=MotionSafety::EmergencyStop;
        out.request_stop=true;
        out.trajectory.behavior=Behavior::Invalid;
        out.source_ns=w.now_ns;
        out.expires_ns=w.now_ns;
        out.observation_sequence=w.observations.header.sequence;
        out.previous_success=port.last_seq_;
        return out;
    }
    void collect_late() {
        if (state!=State::Pending && state!=State::Discarded) return;
        const auto prior=state;
        state=State::Invalid;
        Message packet(true);
        if (!receive(packet)) {state=prior; return;}
        const auto seen=monotonic();
        require(prior==State::Pending,"lp_duplicate_return");
        SolveStamp actual;
        ProofType kind{};
        PlanStatus result{};
        bool accepted{},stop{};
        std::size_t points{},timed{};
        std::string code;
        SceneTime wake{},done{};
        packet.fields(kind,actual,wake,done,result,code,accepted,points,timed,stop);
        packet.finish();
        identity(actual);
        require(kind==ProofType::Returned && actual.entered_ns==expected.entered_ns &&
                wake>=expected.entered_ns+stall_delay && wake>expired && done>=wake && seen>=done &&
                result==PlanStatus::Timeout && code=="solver_timeout" && stop &&
                !accepted && !points && !timed,"lp_invalid_late_return");
        resumed=wake; returned=done; discarded=seen;
        late_code=code; late_accepted=accepted; late_points=points;
        late_bytes=packet.bytes.size();
        state=State::Discarded;
    }
    nlohmann::json trace() const {
        const auto& x=expected;
        nlohmann::json out{
            {"state",name()},{"reason",reason},{"clock","CLOCK_MONOTONIC"},
            {"pid",x.pid},{"parent",x.parent},{"start_ticks",x.start_ticks},
            {"generation",x.generation},{"commit",x.commit},{"task",x.context.task},
            {"seq",x.seq},{"grant",x.grant},{"at_ms",x.at_ms},{"previous_expiry_ms",previous_expiry},
            {"budget_ns",worker_budget},{"delay_ns",stall_delay},
            {"request_ns",x.request_ns},{"sent_ns",sent},{"entered_ns",x.entered_ns},
            {"checkpoint",x.checkpoint},{"entry_read_ns",entry_read},{"deadline_ns",x.deadline_ns},
            {"expired_ns",expired},{"expirations",expirations},{"resumed_ns",resumed},
            {"returned_ns",returned},{"discarded_ns",discarded},{"entry_bytes",entry_bytes},
            {"late_bytes",late_bytes},{"late_result",nullptr},{"late_accepted",nullptr},
            {"late_points",nullptr}
        };
        if (state==State::Discarded) {
            out["late_result"]=late_code;
            out["late_accepted"]=late_accepted;
            out["late_points"]=late_points;
        }
        return out;
    }
};

IsolatedLP::IsolatedLP()=default;

void IsolatedLP::launch() {
    require(fd_<0 && pid_<0,"lp_duplicate");
    int sockets[2]{};
    require(::socketpair(AF_UNIX,SOCK_STREAM | SOCK_CLOEXEC,0,sockets)==0,"lp_socketpair");
    int parent=::getpid();
    auto child=::fork();
    if (child<0) {
        ::close(sockets[0]); ::close(sockets[1]);
        throw std::runtime_error("lp_fork");
    }
    if (child==0) {
        ::close(sockets[0]);
        if (trial_) ::close(trial_->fd);
        serve(sockets[1],parent,trial_?trial_->child:-1);
    }
    if (trial_) { ::close(trial_->child); trial_->child=-1; }
    ::close(sockets[1]); fd_=sockets[0]; pid_=child;
    struct timeval timeout{0,32000};
    require(::setsockopt(fd_,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout))==0 &&
            ::setsockopt(fd_,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof(timeout))==0,"lp_bound");
    Message begin;
    Request sync=Request::Sync;
    ++generation_;
    std::string installed=installation_ ? registration(*installation_).dump() : std::string{};
    begin.fields(sync,generation_,context_,commit_,installed);
    publish(fd_,begin);
    auto answer=read_message(fd_);
    Revision id{},commit{};
    int server{},origin{};
    Context actual;
    answer.fields(server,origin,born_,id,actual,commit,installed); answer.finish();
    if (installation_) {
        auto wanted=describe(*installation_);
        worker_instance_=instance(context_.task,pid_,born_);
        wanted["planner_instance"]=worker_instance_;
        require(installed==wanted.dump(),"lp_installation_changed");
    } else require(installed.empty(),"lp_unrequested_installation");
    require(id==generation_ && server==pid_ && server!=old_ && origin==parent &&
            actual==context_ && commit_==commit && born_>0 && born_>=old_born_,"lp_identity_mismatch");
    plans_=0; last_seq_=last_trial_=last_instance_=trial_instance_=0;
    trial_peak_=0.; last_trial_speed_.clear(); activation_reason_.clear();
}
void IsolatedLP::initialize(const Context& c,Revision commit,bool restart,bool timeout_trial,
                            const Installation* installation) {
    require(!generation_ && valid(c) && commit && !(restart && timeout_trial),"invalid_lp_reset");
    if (installation) {
        require(!installation->resume_speed || (!restart && !timeout_trial),"lp_incompatible_resume");
        installation_=*installation;
    }
    if (timeout_trial) trial_=std::make_unique<Trial>();
    restart_=restart; context_=c; commit_=commit;
    launch();
    if (trial_) trial_->expected={pid_,::getpid(),born_,generation_,commit_,0,0,context_,-1};
}
IsolatedLP::~IsolatedLP() {
    if (fd_>=0) ::close(fd_);
    if (pid_>0) (void)collect(pid_);
}
bool IsolatedLP::quarantined() const {
    return trial_ && trial_->state==Trial::State::Discarded;
}
void IsolatedLP::prepare(Millis ms,bool exit_request,bool block_request) {
    require(ms==tick_+50,"lp_unordered_tick");
    require(!exit_request || (!trial_ && !block_request),"lp_incompatible_exit");
    if (block_request) {
        require(trial_ && trial_->state==Trial::State::Ready && generation_==1 &&
                available() && plans_ && trial_->previous_expiry>ms,"lp_delay_scope");
        trial_->state=Trial::State::Armed;
    } else if (trial_) {
        require(trial_->state!=Trial::State::Armed && trial_->state!=Trial::State::Invalid,
                "lp_trial_unconfirmed");
        trial_->collect_late();
    }
    tick_=ms; sent_=received_=0;
    if (exit_request) {
        require(available() && generation_==1 && plans_ && offline_<0,"lp_exit_scope");
        Message request; Request fail=Request::Exit;
        request.fields(fail,generation_);
        publish(fd_,request);
        code_=collect(pid_);
        old_=pid_; old_born_=born_; offline_=ms;
        ::close(fd_); fd_=pid_=-1; born_=0;
        require(code_==75,"lp_abnormal_exit_not_observed");
    } else if (offline_>=0 && restart_ && ms-offline_==1000) {
        launch(); restarted_=ms;
    }
}
MotionResult IsolatedLP::evaluate(const World& w,const Constraints& c) {
    return exchange(w,c,{});
}
MotionResult IsolatedLP::compute(const World& w,const Constraints& c,const RunningComposition& b,
                                 ComputeBudget budget,bool trial) {
    require(bool(installation_),"lp_unverified_deployment");
    const auto& expected=b.instance==2 && installation_->resume_speed ?
        *installation_->resume_speed : installation_->selected;
    require(b.planner_instance==installation_->process && b.context==context_ &&
            (b.instance==1 || (b.instance==2 && installation_->resume_speed)) &&
            b.instance>=last_instance_ && b.actual.speed.id==expected.id &&
            b.actual.speed.api==expected.api && b.actual.speed.version==expected.version &&
            b.actual.speed.parameters==expected.parameters &&
            b.actual.speed.parameters_sha256==expected.parameters_sha256 &&
            b.actual.speed.build_sha256==expected.build_sha256 &&
            budget.monotonic_ns && budget.monotonic_ns()<budget.deadline_ns,
            "lp_unverified_deployment");
    return exchange(w,c,{b.instance,budget.deadline_ns,b.controller_instance,b.actual.speed.id,trial});
}
MotionResult IsolatedLP::exchange(const World& w,const Constraints& c,WorkerCall call) {
    require(available() && w.permission.context==context_ && w.now_ns==tick_*1000000 &&
            w.ego.header.sequence>last_seq_,"lp_unavailable_or_stale");
    if (trial_) {
        if (trial_->state==Trial::State::Armed) {
            require(!call.trial && (!installation_ || (last_instance_ && last_instance_==call.instance)),
                    "lp_trial_cannot_arm_watchdog");
            return trial_->inject(*this,w,c);
        }
        require(trial_->state==Trial::State::Ready,"lp_after_timeout");
    }
    Message request;
    Request op=Request::Plan;
    World current=w; Constraints limits=c;
    request.fields(op,generation_,current,limits,call);
    sent_=publish(fd_,request);
    auto answer=read_message(fd_);
    received_=answer.bytes.size()+sizeof(std::size_t);
    int server{}; Revision generation{},seq{}; std::uint64_t born{};
    MotionResult result;
    WorkerCall actual;
    std::string activation;
    answer.fields(server,born,generation,seq,actual,result,activation); answer.finish();
    require(activation.empty() || (installation_ && installation_->resume_speed && call.trial &&
            call.instance==2 && activation=="capped_initialization_distance" &&
            result.accepted && !result.request_stop && installation_->minimum_m>0. &&
            !w.route.samples.empty() && w.route.samples.back().s-c.station<installation_->minimum_m),
            "lp_unverified_init_failure");
    require(actual.trial==call.trial && actual.instance==call.instance &&
            actual.controller==call.controller && actual.speed==call.speed &&
            actual.deadline==call.deadline,"lp_wrong_composition");
    require(seq==w.ego.header.sequence && server==pid_ && born==born_ && generation==generation_,
            "lp_wrong_reply");
    if (call.trial) {
        require(seq>last_trial_,"lp_trial_replay");
        last_trial_=seq;
        trial_instance_=actual.instance;
        activation_reason_=activation;
        last_trial_speed_=actual.speed;
        trial_peak_=0.;
        for (const auto& p:result.timed) if (p.speed>trial_peak_) trial_peak_=p.speed;
        return result;
    }
    if (call.instance && result.accepted) last_instance_=call.instance;
    if (trial_) {
        trial_->prior_grant=w.permission.grant;
        trial_->previous_expiry=moving(w,result) ? result.trajectory.header.expires_ms : 0;
    }
    last_seq_=seq; ++plans_;
    return result;
}
nlohmann::json IsolatedLP::trace() const {
    nlohmann::json result{{"pid",pid_},{"parent",::getpid()},{"start_ticks",born_},{"generation",generation_},
            {"commit",commit_},{"stage",context_.stage},{"task",context_.task},{"route",context_.route},
            {"slot_clock_ms",tick_},{"online",available()},{"old_pid",old_},{"old_start_ticks",old_born_},
            {"exit_status",code_},{"exit_ms",offline_},{"restart_ms",restarted_},{"plans",plans_},
            {"input_bytes",sent_},{"output_bytes",received_},{"reply_seq",last_seq_},
            {"parameters","P2::MotionConfig/defaults"},{"protocol",trial_?"local-lp-deadline-v1":"local-lp-v1"}};
    if (installation_) {
        result["worker_instance"]=worker_instance_;
        result["planner_sha256"]=installation_->native.planner.build_sha256;
        const auto& selected=last_instance_==2 && installation_->resume_speed ?
            *installation_->resume_speed : installation_->selected;
        result["speed"]=selected.id;
        result["speed_parameters_sha256"]=selected.parameters_sha256;
        result["last_trial_instance"]=trial_instance_;
        result["last_trial_speed"]=last_trial_speed_;
        result["last_trial_peak_mps"]=trial_peak_;
        result["last_trial_activation_failure"]=activation_reason_;
        result["last_active_instance"]=last_instance_;
        result["last_trial_seq"]=last_trial_;
    }
    if (trial_) result["timeout"]=trial_->trace();
    return result;
}
} // namespace p2::simulation
