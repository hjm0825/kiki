#ifndef COMMUNICATION_MSGS_ERROR_STATE_PUBLISHER_H
#define COMMUNICATION_MSGS_ERROR_STATE_PUBLISHER_H

#include <rclcpp/rclcpp.hpp>
#include "communication_msgs/msg/error_state.hpp"
#include <string>
#include <mutex>
#include <memory>

namespace communication_msgs
{
    class ErrorStatePublisher
    {
    public:
        /**
         * @brief 单例模式获取实例（每个模块共享一个实例，避免重复创建发布者）
         * @return 实例指针
         */
        static ErrorStatePublisher *getInstance()
        {
            static std::once_flag s_flag;
            std::call_once(s_flag, []()
                           { instance_ = new ErrorStatePublisher(); });
            return instance_;
        }

        /**
         * @brief 初始化节点和发布者（每个模块调用一次）
         * @param node ROS2节点指针
         * @param module_name 模块名称（会作为 from_node 字段）
         * @param queue_size 消息队列大小（默认 10）
         */
        void create(rclcpp::Node::SharedPtr node, const std::string &module_name, uint32_t queue_size = 10)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (is_initialized_)
                return; // 防止重复初始化

            if (!node)
            {
                RCLCPP_ERROR(rclcpp::get_logger("ErrorStatePublisher"), "Invalid node pointer!");
                return;
            }

            node_ = node;
            module_name_ = module_name;
            // 初始化 ROS2 发布者（topic 固定为 "/error_state")
            pub_ = node_->create_publisher<communication_msgs::msg::ErrorState>("/error_state", queue_size);
            is_initialized_ = true;
            RCLCPP_INFO(node_->get_logger(), "[ErrorStatePublisher] Created for module: %s", module_name.c_str());
        }

        /**
         * @brief 上报故障（有故障时持续调用）
         * @param event_code 错误码（必须唯一标识故障类型）
         * @param event_desc 错误描述（详细说明，如："雷达数据接收超时"）
         * @param err_level 错误等级（需要和错误码定义匹配，默认 1）
         * @param need_store 数据存储等级（0:不存储；1:核心数据；2:完整数据，默认 1）
         */
        void reportFault(const std::string &event_code,
                         const std::string &event_desc,
                         int32_t err_level = 1,
                         int32_t need_store = 1)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (!is_initialized_)
            {
                RCLCPP_ERROR(rclcpp::get_logger("ErrorStatePublisher"),
                             "Not initialized! Call init() first.");
                return;
            }

            // 构造故障消息
            communication_msgs::msg::ErrorState msg;
            msg.header.stamp = node_->now(); // 消息时间戳
            msg.event_code = event_code;
            msg.event_desc = event_desc;
            msg.event_status = 1; // 1=故障
            msg.err_level = err_level;
            msg.need_store = need_store;
            msg.from_node = module_name_;
            msg.sequence = ++seq_;

            pub_->publish(msg);
        }

        /**
         * @brief 上报故障恢复（故障消除时调用一次）
         * @param event_code 对应故障的错误码（必须与 reportFault 中的一致）
         * @param event_desc 恢复描述（如："雷达数据接收恢复正常"）
         * @param err_level 错误等级（需要和错误码定义匹配，默认 1）
         * @param need_store 数据存储等级（默认 0=不存储恢复数据）
         */
        void clearFault(const std::string &event_code,
                        const std::string &event_desc = "Fault recovered",
                        int32_t err_level = 1,
                        int32_t need_store = 0)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (!is_initialized_)
            {
                RCLCPP_ERROR(rclcpp::get_logger("ErrorStatePublisher"),
                             "Not initialized! Call init() first.");
                return;
            }

            // 构造恢复消息
            communication_msgs::msg::ErrorState msg;
            msg.header.stamp = node_->now();
            msg.event_code = event_code;
            msg.event_desc = event_desc;
            msg.event_status = 0; // 0=恢复正常
            msg.err_level = err_level;
            msg.need_store = need_store;
            msg.from_node = module_name_;
            msg.sequence = 0;

            pub_->publish(msg);
            seq_ = 0;
        }

        /**
         * @brief 检查是否已初始化
         */
        bool isInitialized() const
        {
            std::lock_guard<std::mutex> lock(mutex_);
            return is_initialized_;
        }

    private:
        // 私有构造函数（单例模式）
        ErrorStatePublisher() : is_initialized_(false), seq_(0) {}
        ~ErrorStatePublisher() = default;

        // 禁止拷贝构造和赋值
        ErrorStatePublisher(const ErrorStatePublisher &) = delete;
        ErrorStatePublisher &operator=(const ErrorStatePublisher &) = delete;

        static ErrorStatePublisher *instance_;                                  // 单例实例
        rclcpp::Node::SharedPtr node_;                                          // ROS2 节点
        rclcpp::Publisher<communication_msgs::msg::ErrorState>::SharedPtr pub_; // 消息发布者
        std::string module_name_;                                               // 模块名称（from_node）
        uint32_t seq_;                                                          // 消息序列号
        bool is_initialized_;                                                   // 初始化标志
        mutable std::mutex mutex_;                                              // 线程安全锁
    };

    // 初始化单例实例
    ErrorStatePublisher *ErrorStatePublisher::instance_ = nullptr;

} // namespace communication_msgs

#endif // COMMUNICATION_MSGS_ERROR_STATE_PUBLISHER_H
