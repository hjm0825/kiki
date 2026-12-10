#ifndef COMMUNICATION_MSGS_HEART_BEAT_PUBLISHER_H
#define COMMUNICATION_MSGS_HEART_BEAT_PUBLISHER_H

#include <rclcpp/rclcpp.hpp>
#include "communication_msgs/msg/heart_beat.hpp"
#include <string>
#include <mutex>
#include <memory>
#include <chrono>
#include <fstream>
#include <sstream>
#include <cstdint>
#include <algorithm>
#include <unistd.h>
#include <sys/resource.h>
#include <sys/sysinfo.h>

namespace communication_msgs
{
    enum class NodeType : uint32_t
    {
        UNKNOWN = 0, SENSOR = 1, LOCALIZATION = 2, PERCEPTION = 3,
        PLANNING = 4, CONTROL = 5, COMMUNICATION = 6, MONITOR = 7,
        TOOL = 8, CORE = 9
    };

    enum class NodeStatus : uint32_t
    {
        UNINITIALIZED = 0, INITIALIZING = 1, RUNNING = 2, STANDBY = 3,
        WARNING = 4, ERROR = 5, SHUTTING_DOWN = 6, SHUTDOWN = 7
    };

    inline std::string nodeTypeToString(NodeType type)
    {
        switch (type)
        {
        case NodeType::SENSOR: return "SENSOR";
        case NodeType::LOCALIZATION: return "LOCALIZATION";
        case NodeType::PERCEPTION: return "PERCEPTION";
        case NodeType::PLANNING: return "PLANNING";
        case NodeType::CONTROL: return "CONTROL";
        case NodeType::COMMUNICATION: return "COMMUNICATION";
        case NodeType::MONITOR: return "MONITOR";
        case NodeType::TOOL: return "TOOL";
        case NodeType::CORE: return "CORE";
        default: return "UNKNOWN";
        }
    }

    inline std::string nodeStatusToString(NodeStatus status)
    {
        switch (status)
        {
        case NodeStatus::INITIALIZING: return "INITIALIZING";
        case NodeStatus::RUNNING: return "RUNNING";
        case NodeStatus::STANDBY: return "STANDBY";
        case NodeStatus::WARNING: return "WARNING";
        case NodeStatus::ERROR: return "ERROR";
        case NodeStatus::SHUTTING_DOWN: return "SHUTTING_DOWN";
        case NodeStatus::SHUTDOWN: return "SHUTDOWN";
        default: return "UNINITIALIZED";
        }
    }

    class SystemResourceMonitor
    {
    public:
        SystemResourceMonitor() = delete;
        ~SystemResourceMonitor() = delete;
        SystemResourceMonitor(const SystemResourceMonitor &) = delete;
        SystemResourceMonitor &operator=(const SystemResourceMonitor &) = delete;

        static uint64_t getCurrentProcessMemoryRSS()
        {
            std::ifstream stat_file("/proc/self/statm");
            if (stat_file.is_open())
            {
                uint64_t pages = 0;
                stat_file >> pages >> pages;
                stat_file.close();
                long page_size = sysconf(_SC_PAGESIZE);
                if (page_size > 0)
                    return (pages * page_size) / 1024;
            }
            struct rusage usage;
            if (getrusage(RUSAGE_SELF, &usage) == 0)
                return usage.ru_maxrss;
            return 0;
        }

        static float getCurrentProcessCPUUsage()
        {
            static std::chrono::steady_clock::time_point last_time;
            static std::chrono::nanoseconds last_cpu_time{0};
            static std::mutex cpu_mutex;
            std::lock_guard<std::mutex> lock(cpu_mutex);

            auto now = std::chrono::steady_clock::now();
            auto current_cpu_time = getCurrentProcessCPUTime();

            if (last_cpu_time.count() == 0)
            {
                last_time = now;
                last_cpu_time = current_cpu_time;
                return 0.0f;
            }

            auto time_diff = std::chrono::duration_cast<std::chrono::nanoseconds>(now - last_time);
            auto cpu_diff = current_cpu_time - last_cpu_time;
            last_time = now;
            last_cpu_time = current_cpu_time;

            if (time_diff.count() <= 0)
                return 0.0f;
            float usage = (static_cast<float>(cpu_diff.count()) / time_diff.count()) * 100.0f;
            return std::clamp(usage, 0.0f, 100.0f);
        }

    private:
        static std::chrono::nanoseconds getCurrentProcessCPUTime()
        {
            std::ifstream stat_file("/proc/self/stat");
            if (!stat_file.is_open())
                return std::chrono::nanoseconds(0);

            std::string line, discard;
            std::getline(stat_file, line);
            std::istringstream iss(line);
            for (int i = 0; i < 13 && iss >> discard; ++i)
                ;

            uint64_t utime = 0, stime = 0;
            if (!(iss >> utime >> stime))
                return std::chrono::nanoseconds(0);

            long clk_tck = sysconf(_SC_CLK_TCK);
            if (clk_tck <= 0)
                clk_tck = 100;
            uint64_t total_ns = (utime + stime) * 1000000000ULL / clk_tck;
            return std::chrono::nanoseconds(total_ns);
        }
    };

    class HeartBeatPublisher
    {
    public:
        static constexpr const char *DEFAULT_TOPIC = "/monitor/heartbeat";
        static constexpr uint32_t DEFAULT_QUEUE_SIZE = 10;

        static HeartBeatPublisher *getInstance()
        {
            static HeartBeatPublisher instance;
            return &instance;
        }

        void init(rclcpp::Node::SharedPtr node,
                  const std::string &node_name,
                  NodeType node_type,
                  const std::string &node_version,
                  const std::string &topic = DEFAULT_TOPIC,
                  uint32_t queue_size = DEFAULT_QUEUE_SIZE)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (is_initialized_)
            {
                RCLCPP_WARN(node->get_logger(), "[HeartBeatPub] Already initialized, skip");
                return;
            }
            if (!node || node_name.empty())
            {
                RCLCPP_ERROR(rclcpp::get_logger("HeartBeatPub"), "[HeartBeatPub] Init failed: invalid node or empty name");
                return;
            }

            node_ptr_ = node;
            node_name_ = node_name;
            node_type_ = nodeTypeToString(node_type);
            node_version_ = node_version;
            process_id_ = static_cast<uint32_t>(getpid());

            pub_ = node_ptr_->create_publisher<communication_msgs::msg::HeartBeat>(topic, rclcpp::QoS(queue_size));
            is_initialized_ = true;

            RCLCPP_INFO(node->get_logger(), "[HeartBeatPub] Init success | %s(%s) v%s | PID:%u | Topic:%s",
                        node_name_.c_str(), node_type_.c_str(), node_version_.c_str(), process_id_, topic.c_str());
        }

        bool sendHeartBeat(NodeStatus status, uint64_t mem_offset = 0)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (!is_initialized_ || !node_ptr_ || !rclcpp::ok())
            {
                RCLCPP_ERROR(rclcpp::get_logger("HeartBeatPub"), "[HeartBeatPub] Send failed: uninitialized or ROS2 invalid");
                return false;
            }

            uint64_t mem_rss = SystemResourceMonitor::getCurrentProcessMemoryRSS() + mem_offset;
            float cpu_usage = SystemResourceMonitor::getCurrentProcessCPUUsage();

            communication_msgs::msg::HeartBeat msg;
            msg.header.stamp = node_ptr_->get_clock()->now();
            msg.node_name = node_name_;
            msg.node_type = node_type_;
            msg.node_version = node_version_;
            msg.timestamp = static_cast<uint64_t>(msg.header.stamp.sec) * 1000000000ULL + msg.header.stamp.nanosec;
            msg.sequence = ++seq_;
            msg.process_id = process_id_;
            msg.status = static_cast<uint32_t>(status);
            msg.memory_rss_kb = mem_rss;
            msg.cpu_percentage = cpu_usage;

            pub_->publish(msg);

            if (enable_debug_)
            {
                RCLCPP_DEBUG(node_ptr_->get_logger(), "[HeartBeatPub] Sent | Seq:%lu | Status:%s | Mem:%luKB | CPU:%.1f%%",
                             seq_, nodeStatusToString(status).c_str(), mem_rss, cpu_usage);
            }
            return true;
        }

        void setDebugLog(bool enabled)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            enable_debug_ = enabled;
        }

        bool isInitialized() const
        {
            std::lock_guard<std::mutex> lock(mutex_);
            return is_initialized_;
        }

        // 局部静态变量由编译器自动管理，无需手动销毁
        static void destroyInstance() {}

    private:
        HeartBeatPublisher() : is_initialized_(false), seq_(0), process_id_(0), enable_debug_(false) {}

        // 析构函数改为默认（public），确保编译器能正常销毁局部静态变量
        ~HeartBeatPublisher() = default;

        HeartBeatPublisher(const HeartBeatPublisher &) = delete;
        HeartBeatPublisher &operator=(const HeartBeatPublisher &) = delete;

        rclcpp::Node::SharedPtr node_ptr_;
        rclcpp::Publisher<communication_msgs::msg::HeartBeat>::SharedPtr pub_;
        std::string node_name_;
        std::string node_type_;
        std::string node_version_;
        uint32_t process_id_;
        uint64_t seq_;
        bool is_initialized_;
        bool enable_debug_;
        mutable std::mutex mutex_;
    };

} // namespace communication_msgs

#endif // COMMUNICATION_MSGS_HEART_BEAT_PUBLISHER_H