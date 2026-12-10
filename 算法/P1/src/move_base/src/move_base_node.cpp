/*
 * Copyright (c) 2013, Willow Garage, Inc.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 *     * Redistributions of source code must retain the above copyright
 *       notice, this list of conditions and the following disclaimer.
 *     * Redistributions in binary form must reproduce the above copyright
 *       notice, this list of conditions and the following disclaimer in the
 *       documentation and/or other materials provided with the distribution.
 *     * Neither the name of the Willow Garage, Inc. nor the names of its
 *       contributors may be used to endorse or promote products derived from
 *       this software without specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
 * ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
 * LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
 * CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 * POSSIBILITY OF SUCH DAMAGE.
 */

#include <memory>
#include <string>
#include <cstdlib>
#include <filesystem>
#include <unistd.h>
#include "rclcpp/rclcpp.hpp"
// #include "tf2_ros/transform_listener.h"
// #include "tf2_ros/buffer.h"
#include "move_base/move_base.h"
#include <glog/logging.h>
#include <ctime>
#include <sstream>
#include <iomanip>


// 崩溃信号回调：仅使用 async-signal-safe 的 write() 系统调用
void SignalHandle(const char* data, int size)
{
    if (data != nullptr && size > 0) {
        (void)write(STDERR_FILENO, data, size);
    }
}

static std::string getCurrentDateStr()
{
    std::time_t now = std::time(nullptr);
    std::tm tm_now;
    localtime_r(&now, &tm_now);
    std::stringstream ss;
    ss << std::put_time(&tm_now, "%Y%m%d");
    return ss.str();
}

static bool createDirectory(const std::string &dir_path)
{
    std::error_code error;
    std::filesystem::create_directories(dir_path, error);
    return !error;
}

int main(int argc, char** argv){
    const char *ros_log_dir = std::getenv("ROS_LOG_DIR");
    const std::filesystem::path log_root =
        ros_log_dir && ros_log_dir[0] != '\0'
        ? std::filesystem::path(ros_log_dir)
        : std::filesystem::path("/tmp/planning_sim_logs");
    std::string log_dir =
        (log_root / getCurrentDateStr() / "move_base").string();
    std::string log_file_path = log_dir + "/move_base_";
    // 创建目录
    if (!createDirectory(log_dir))
    {
        return 1;
    }

    google::InitGoogleLogging("MOVE_BASE");
    google::SetLogDestination(google::GLOG_INFO, log_file_path.c_str());
    
    FLAGS_logbufsecs = 0;
    FLAGS_max_log_size = 10;
    FLAGS_stop_logging_if_full_disk = true;
    FLAGS_colorlogtostderr = true;
    FLAGS_alsologtostderr = true;

    google::InstallFailureSignalHandler();
    google::InstallFailureWriter(&SignalHandle);

    rclcpp::init(argc, argv);
    rclcpp::NodeOptions options;
    auto move_base_node = std::make_shared<move_base_ros2::MoveBase>(options);

    move_base_node->start_heartbeat();
    // auto tf_buffer = std::make_shared<tf2_ros::Buffer>(move_base_node->get_clock());
    // auto tf_listener = std::make_shared<tf2_ros::TransformListener>(*tf_buffer);

    RCLCPP_INFO(move_base_node->get_logger(), "Starting spin");
    LOG(INFO) << "Starting spin";

    rclcpp::spin(move_base_node);

    // 退出前发送关闭状态并销毁心跳单例（单例生命周期由 main 管理，不放进节点析构）
    auto hb = communication_msgs::HeartBeatPublisher::getInstance();
    if (hb && hb->isInitialized())
    {
        hb->sendHeartBeat(communication_msgs::NodeStatus::SHUTTING_DOWN);
    }
    communication_msgs::HeartBeatPublisher::destroyInstance();

    rclcpp::shutdown();
    google::ShutdownGoogleLogging();

    return 0;
}
