/*********************************************************************
 *
 * Software License Agreement (BSD License)
 *
 *  Copyright (c) 2008, 2013, Willow Garage, Inc.
 *  All rights reserved.
 *
 *  Redistribution and use in source and binary forms, with or without
 *  modification, are permitted provided that the following conditions
 *  are met:
 *
 *   * Redistributions of source code must retain the above copyright
 *     notice, this list of conditions and the following disclaimer.
 *   * Redistributions in binary form must reproduce the above
 *     copyright notice, this list of conditions and the following
 *     disclaimer in the documentation and/or other materials provided
 *     with the distribution.
 *   * Neither the name of Willow Garage, Inc. nor the names of its
 *     contributors may be used to endorse or promote products derived
 *     from this software without specific prior written permission.
 *
 *  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
 *  "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
 *  LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
 *  FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
 *  COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
 *  INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
 *  BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
 *  LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
 *  CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
 *  LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
 *  ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 *  POSSIBILITY OF SUCH DAMAGE.
 *
 * Author: Bhaskara Marthi
 *         David V. Lu!!
 *********************************************************************/

#include <memory>
#include <string>
#include <ctime>
#include <sstream>
#include <iomanip>
#include <cstdlib>

#include <glog/logging.h>

#include <rclcpp/rclcpp.hpp>

// TF2 (ROS2)
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

#include <route_planner/route_planner.h>

void SignalHandle(const char* data, int size)
{
  std::string str = std::string(data, size);
  LOG(INFO) << str;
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

static bool createDirectory(const std::string& dir_path, const rclcpp::Logger& logger)
{
  if (std::system(("mkdir -p " + dir_path).c_str()) != 0)
  {
    RCLCPP_ERROR(logger, "Failed to create directory: %s", dir_path.c_str());
    return false;
  }
  if (std::system(("chmod -R 777 " + dir_path).c_str()) != 0)
  {
    RCLCPP_ERROR(logger, "Failed to set permissions for directory: %s", dir_path.c_str());
    return false;
  }
  return true;
}

static std::string normalizeLogRoot(std::string log_root)
{
  if (!log_root.empty() && log_root.back() != '/')
  {
    log_root += "/";
  }
  return log_root;
}
int main(int argc, char** argv)
{
  rclcpp::init(argc, argv);

  // One ROS node owns parameters, logging, planner interfaces and TF.
  auto planner = std::make_shared<route_planner::RoutePlanner>(
      "route_planner_node");

  std::string glog_root;
  planner->declare_parameter<std::string>("route_planner.glog_dir", "/opt/leador/logs/");
  planner->get_parameter("route_planner.glog_dir", glog_root);
  glog_root = normalizeLogRoot(glog_root);

  std::string log_dir = glog_root + getCurrentDateStr() + "/route_planner";
  std::string log_file_path = log_dir + "/route_planner_";

  if (!createDirectory(log_dir, planner->get_logger()))
  {
    rclcpp::shutdown();
    return 1;
  }

  FLAGS_max_log_size = 10;
  FLAGS_logbufsecs = 0;

  google::InitGoogleLogging("ROUTE_PLANNER");
  RCLCPP_INFO(planner->get_logger(), "%s", log_file_path.c_str());
  google::SetLogDestination(google::GLOG_INFO, log_file_path.c_str());

  google::InstallFailureSignalHandler();
  google::InstallFailureWriter(&SignalHandle);

  // Reuse the planner node for TF instead of creating a third ROS node.
  tf2_ros::Buffer tf_buffer(planner->get_clock());
  tf2_ros::TransformListener tf_listener(
      tf_buffer, planner, /*spin_thread=*/true);
  planner->initialize("route_planner_node", &tf_buffer);

  // 启动统一心跳：节点已被 shared_ptr 接管，此处调用 shared_from_this() 才安全。
  // start_heartbeat() 内部完成 HeartBeatPublisher::init()，1Hz 发送由节点内定时器驱动。
  planner->start_heartbeat();

  rclcpp::executors::MultiThreadedExecutor exec;
  exec.add_node(planner);
  exec.spin();

  RCLCPP_WARN(planner->get_logger(),
              "[heartbeat-diagnostic] executor spin returned: rclcpp_ok=%s",
              rclcpp::ok() ? "true" : "false");
  LOG(WARNING) << "[heartbeat-diagnostic] executor spin returned: rclcpp_ok="
               << (rclcpp::ok() ? "true" : "false");

  // 退出前发送关闭状态并销毁心跳单例（单例生命周期由 main 管理，不放进节点析构）
  auto hb = communication_msgs::HeartBeatPublisher::getInstance();
  if (hb && hb->isInitialized())
  {
    RCLCPP_WARN(planner->get_logger(),
                "[heartbeat-diagnostic] sending final SHUTTING_DOWN heartbeat");
    LOG(WARNING) << "[heartbeat-diagnostic] sending final SHUTTING_DOWN heartbeat";
    const bool send_succeeded =
        hb->sendHeartBeat(communication_msgs::NodeStatus::SHUTTING_DOWN);
    RCLCPP_WARN(planner->get_logger(),
                "[heartbeat-diagnostic] final SHUTTING_DOWN heartbeat completed: "
                "return_value=%s",
                send_succeeded ? "true" : "false");
    LOG(WARNING) << "[heartbeat-diagnostic] final SHUTTING_DOWN heartbeat completed: "
                 << "return_value=" << (send_succeeded ? "true" : "false");
  }
  else
  {
    const bool publisher_available = static_cast<bool>(hb);
    const bool publisher_initialized = publisher_available && hb->isInitialized();
    RCLCPP_ERROR(planner->get_logger(),
                 "[heartbeat-diagnostic] final heartbeat skipped: publisher_available=%s "
                 "publisher_initialized=%s",
                 publisher_available ? "true" : "false",
                 publisher_initialized ? "true" : "false");
    LOG(ERROR) << "[heartbeat-diagnostic] final heartbeat skipped: publisher_available="
               << (publisher_available ? "true" : "false")
               << " publisher_initialized="
               << (publisher_initialized ? "true" : "false");
  }
  communication_msgs::HeartBeatPublisher::destroyInstance();
  RCLCPP_WARN(planner->get_logger(),
              "[heartbeat-diagnostic] heartbeat singleton destroyed");
  LOG(WARNING) << "[heartbeat-diagnostic] heartbeat singleton destroyed";

  LOG(INFO) << "route_planner_node exit!";
  google::ShutdownGoogleLogging();
  rclcpp::shutdown();
  return 0;
}
