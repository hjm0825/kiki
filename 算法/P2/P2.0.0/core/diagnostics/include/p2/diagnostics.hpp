#pragma once
#include <p2/vehicle.hpp>
#include <array>
#include <map>
#include <optional>
#include <set>
#include <tuple>
#include <vector>

namespace p2::product {
struct Origin {
    Context context;
    std::string source, instance;
    Revision sequence{};
    TimeNs source_ns{}, deadline_ns{};
    unsigned major{2}, minor{};
};
Check authentic(const Origin&, const Context&, TimeNs now_ns, const std::string& source);
struct StopProof {
    Origin origin;
    Revision grant{};
    std::string stop_id;
    bool measured{}, stationary{}, ack{};
    double abs_speed{};
    TimeNs stable_ns{};
};
Check stop_verified(const StopProof&,const Context&,TimeNs now,Revision grant,
                    const std::string& id,TimeNs min_duration,double max_speed);

enum class Port { Map, GP, LD, LP, Control };
enum class TrackType { Health, Business, Event };
enum class Risk { Wait=1, Recoverable, Serious, Emergency };
const char* port_name(Port);
struct Message {
    Port port{};
    TrackType track{};
    Origin origin;
    std::string code, event, cause, reference;
    bool usable{};
    TimeNs latency_ns{};
};
struct Delivery {
    Check status;
    bool duplicate{};
    std::string disposition;
};

class Inbox {
public:
    Check bind(Context context, const std::array<std::string,5>& instances);
    Delivery receive(const Message&,TimeNs now);
    Check resolve(const Message&,std::string result);
    Check ready(TimeNs now) const;
    Check ready(TrackType,TimeNs now) const;
    const Message* last(Port, TrackType) const;
    const std::vector<Message>& accepted_events() const { return events_; }
private:
    std::array<std::string,5> instances_{};
    Context context_;
    // Retire a producer per port. Rebinding any other port must not reopen
    // a completed event or reset the sequence window on a live producer.
    std::array<std::set<std::string>,5> retired_;
    std::vector<Context> previous_;
    std::map<std::pair<Port,TrackType>,Message> latest_;
    std::vector<Message> events_;
    std::map<std::tuple<Port,std::string,std::string>,std::pair<Message,std::string>> seen_;
    TimeNs last_time_{-1};
};

struct Retry {
    Message pending;
    TimeNs interval_ns{}, next_ns{};
    unsigned attempts{}, max_attempts{};
    bool acknowledged{};
    TimeNs first_sent_ns{-1}, last_poll_ns{-1};
    Delivery next(TimeNs now);
    Check acknowledge(const Origin& receiver,TimeNs now,const std::string& expected_receiver,
                      const std::string& event_id,const std::string& sender_instance);
};
struct FailureWindow {
    Context scope;
    std::optional<TimeNs> first, last;
    std::set<std::string> events;
    Check notice(const Context&,const std::string& event,TimeNs now);
    TimeNs duration(TimeNs now) const;
    bool reached(TimeNs now,std::size_t count,TimeNs interval) const;
    void clear();
};

struct StopKey {
    std::string source, section, event;
    bool operator<(const StopKey& b) const {
        return std::tie(source,section,event)<std::tie(b.source,b.section,b.event);
    }
};
struct Incident {
    StopKey key;
    Risk risk{Risk::Serious};
    std::string why, impact, remedy, clear_when;
    TimeNs since_ns{};
    bool cleared{};
};
struct Recovery {
    bool real_stop{}, input_valid{}, new_plan{}, control_valid{}, rebuilt{}, confirmed{}, reset{}, reassessed{};
};
class Interlocks {
public:
    Check raise(Incident);
    Check clear_cause(const StopKey&,TimeNs now);
    Check release(const StopKey&,const Recovery&);
    bool inhibited() const { return !open_.empty(); }
    Risk highest() const;
    const std::map<StopKey,Incident>& open() const { return open_; }
    const std::vector<Incident>& history() const { return history_; }
private:
    std::map<StopKey,Incident> open_;
    std::vector<Incident> history_;
};
} // namespace p2::product
