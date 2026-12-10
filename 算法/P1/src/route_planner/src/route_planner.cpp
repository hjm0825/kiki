/*********************************************************************
*
* Software License Agreement (BSD License)
*
*  Copyright (c) 2008, Willow Garage, Inc.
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
*   * Neither the name of the Willow Garage nor the names of its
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
* Author: Eitan Marder-Eppstein
*********************************************************************/
#include <route_planner/route_planner.h>
#include <route_planner/core_conversion.hpp>
#include <rcutils/logging.h>
#include <route_planner/road_geometry.h>
#include <route_planner/route_planner_config.h>
#include <route_planner/diagnostic_classification.h>
// #include <pluginlib/class_list_macros.hpp>

#include <geometry_msgs/msg/point.hpp>
#include <route_planner/Dijkstra.h>

#include <cmath>
#include <math.h>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>
#include <iostream>
#include <fstream>
#include <limits>
#include <glog/logging.h>
#include <boost/thread.hpp>
#include <boost/algorithm/string.hpp>
#include <boost/algorithm/string/trim.hpp>
#include <boost/filesystem.hpp>
#include <boost/date_time/posix_time/posix_time.hpp>
#include <boost/property_tree/ptree.hpp>
#include <boost/property_tree/json_parser.hpp>
#include <boost/foreach.hpp>
#include <time.h>
#include <ctime>
#include <chrono>
#include <unistd.h>
#include <exception>


#include <pcl/point_types.h>
#include <pcl/common/transforms.h>
#include <pcl_conversions/pcl_conversions.h>
#include <pcl/filters/filter.h>

#include <tf2/utils.h>                      
#include <tf2/LinearMath/Matrix3x3.h>
#include <tf2/LinearMath/Quaternion.h>
#include <tf2_geometry_msgs/tf2_geometry_msgs.hpp>

#include <rclcpp/rclcpp.hpp>
#include <geometry_msgs/msg/transform_stamped.hpp>

sta_nav_msgs::msg::RoutePath global_route_path_;
sta_nav_msgs::msg::RoutePath global_tsp_path_;
sta_nav_msgs::msg::GeometryGraph old_route_map_;//保存上一次规划后使用的路网，只用于重规划
std::vector<int> old_path_index_;//保存上一次规划后使用的轨迹点序列，需要配合old_route_map_使用，只用于重规划


namespace route_planner {
using planning_fault::PlanErrorCode;
using planning_fault::PlanFault;

namespace {
constexpr char kComputeRouteService[] = "/planning/compute_route";
constexpr char kOptimizeWaypointsService[] = "/planning/optimize_waypoints";
constexpr char kGetRouteMapService[] = "/map/get_route_map";
constexpr char kFreePathRequestService[] = "/planning/decision/free_path_request";
constexpr char kObstacleCloudTopic[] = "/perception/obstacle_cloud";
constexpr char kPlanningObstacleCloudTopic[] = "/planning/obstacle_cloud";
}  // namespace
    bool isObstacle = false;


    void RoutePlanner::logCurrentFault() const
    {
        if (current_fault_.ok()) return;
        const std::string message = current_fault_.format();
        RCLCPP_ERROR(this->get_logger(), "%s", message.c_str());
        LOG(ERROR) << message;
    }

    void RoutePlanner::initializeDiagnostics()
    {
      try {
        logger_pub_ = create_publisher<ld_logger_msgs::msg::MqttLogger>(
            "/system/logger", rclcpp::QoS(10).reliable().transient_local());
      } catch (const std::exception& e) {
        RCLCPP_ERROR(get_logger(), "GP_LOGGER_INIT_ERROR: %s", e.what());
      }
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
      try {module_diagnostics_ = et7_diagnostics::Source::create(*this, "gp", {{"gp", 0.0}});} catch (...) {}
      try {
        communication_msgs::msg::GlobalPlannerFault identity;
        identity.schema_version = 1;
        const auto epoch = this->declare_parameter<int64_t>("diagnostics.scene_epoch", 0);
        identity.scene_epoch = epoch > 0 ? static_cast<uint64_t>(epoch) : 0;
        identity.boot_id = communication_msgs::diagnosticBootId();
        identity.source_started_monotonic_ns = communication_msgs::diagnosticMonotonicNs();
        std::ifstream random_id("/proc/sys/kernel/random/uuid");
        std::getline(random_id, identity.source_instance_id);
        if (identity.source_instance_id.empty()) {
            identity.source_instance_id = std::to_string(getpid()) + "-" +
                std::to_string(identity.source_started_monotonic_ns);
        }
        diagnostic_store_.reset(new communication_msgs::GlobalPlannerFaultStore(identity));
        diagnostic_pub_ = this->create_publisher<communication_msgs::msg::GlobalPlannerFault>(
            "/diagnostics/global_planner", rclcpp::QoS(1).reliable().transient_local());
        if (module_diagnostics_) {module_diagnostics_->related_gid(diagnostic_pub_->get_gid());}
        diagnostic_group_ = this->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive);
        diagnostic_timer_ = this->create_wall_timer(
            std::chrono::seconds(1), [this]() {publishDiagnostics();}, diagnostic_group_);
        publishDiagnostics();
      } catch (const std::exception & e) {
        diagnostic_timer_.reset();
        diagnostic_pub_.reset();
        diagnostic_store_.reset();
        RCLCPP_ERROR(this->get_logger(), "GP_DIAGNOSTIC_INIT_ERROR: %s", e.what());
      }
#endif
    }

#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
    void RoutePlanner::publishDiagnostics()
    {
        try {
            // Serialize generation AND publication so the timer cannot publish an old
            // snapshot after the callback has published a success-clear snapshot.
            std::lock_guard<std::mutex> lock(diagnostic_publish_mutex_);
            if (!diagnostic_store_ || !diagnostic_pub_) {return;}
            diagnostic_pub_->publish(diagnostic_store_->snapshot(
                communication_msgs::diagnosticMonotonicNs()));
        } catch (const std::exception & e) {
            RCLCPP_ERROR(this->get_logger(), "GP_DIAGNOSTIC_PUBLISH_ERROR: %s", e.what());
        }
    }
#endif

    void RoutePlanner::recordDiagnosticFailure(const planning_fault::PlanFault & original)
    {
        auto fault = original;
        if (fault.ok()) fault.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE, "service_failure");
        try {
            if (logger_pub_) {
                ld_logger_msgs::msg::MqttLogger message;
                message.header.stamp = now();
                message.level = ld_logger_msgs::msg::MqttLogger::LEVEL_ERROR;
                message.from = "route_planner";
                message.msg = "[" + fault.label() + "] " + fault.reason();
                logger_pub_->publish(message);
                LOG(INFO) << "GP_LOGGER_EVENT topic=/system/logger publish_returned=1 " << message.msg;
            } else {
                RCLCPP_ERROR(get_logger(), "GP_LOGGER_UNAVAILABLE: %s", fault.format().c_str());
                LOG(ERROR) << "GP_LOGGER_UNAVAILABLE " << fault.format();
            }
        } catch (const std::exception& e) {
            RCLCPP_ERROR(get_logger(), "GP_LOGGER_PUBLISH_ERROR: %s", e.what());
            LOG(ERROR) << "GP_LOGGER_PUBLISH_ERROR " << e.what();
        }
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
        try {
            if (!diagnostic_store_) {return;}
            if (fault.ok()) {
                fault.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE, "service_failure");
            }
            communication_msgs::msg::GlobalPlannerFault event;
            event.fault_code = static_cast<int32_t>(fault.code());
            event.reason_cn = fault.reason();
            event.stage = fault.stage();
            event.fault_unix_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::system_clock::now().time_since_epoch()).count();
            event.fault_ros_ns = this->now().nanoseconds();
            for (const auto & item : fault.evidence()) {
                event.evidence_keys.push_back(item.first);
                event.evidence_values.push_back(item.second);
            }
            diagnostic_store_->fail(event);
            // Logging identifies source and state transition; a periodic refresh is
            // deliberately not another failure event.
            const auto snapshot = diagnostic_store_->current();
            const auto text = "GP_DIAGNOSTIC_FAILURE source=" + snapshot.source_instance_id +
                " state_sequence=" + std::to_string(snapshot.state_sequence) +
                " report_unix_ns=" + std::to_string(event.fault_unix_ns) + " " + fault.format();
            RCLCPP_ERROR(this->get_logger(), "%s", text.c_str());
            LOG(ERROR) << text;
            publishDiagnostics();
        } catch (const std::exception & e) {
            RCLCPP_ERROR(this->get_logger(), "GP_DIAGNOSTIC_CAPTURE_ERROR: %s", e.what());
        }
#endif
    }

    void RoutePlanner::recordDiagnosticSuccess()
    {
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
        try {
            if (!diagnostic_store_) {return;}
            if (diagnostic_store_->clearOnSuccess()) {
                const auto snapshot = diagnostic_store_->current();
                const auto text = "GP_DIAGNOSTIC_CLEAR source=" + snapshot.source_instance_id +
                    " state_sequence=" + std::to_string(snapshot.state_sequence);
                RCLCPP_INFO(this->get_logger(), "%s", text.c_str());
                LOG(INFO) << text;
            }
            publishDiagnostics();
        } catch (const std::exception & e) {
            RCLCPP_ERROR(this->get_logger(), "GP_DIAGNOSTIC_CLEAR_ERROR: %s", e.what());
        }
#endif
    }

    // 1) 默认构造：也让它成为 Node（不丢这个构造）
    RoutePlanner::RoutePlanner()
      : RoutePlanner("route_planner")
    {}

    // 2) 指定节点名的两阶段构造：TF Buffer 创建后再调用 initialize()。
    RoutePlanner::RoutePlanner(const std::string& node_name)
      : rclcpp::Node(node_name),
        initialized_(false)
    {
        search_log_ = route_planner::algorithmLog;
        initializeDiagnostics();
    }

    // 3) 带 name + tf 的兼容构造。
    RoutePlanner::RoutePlanner(std::string name, tf2_ros::Buffer* tf)
      : rclcpp::Node(name),
        initialized_(false)
    {
        search_log_ = route_planner::algorithmLog;
        initializeDiagnostics();
        // initialize the planner（逻辑不丢）
        initialize(name, tf);
    }

    RoutePlanner::~RoutePlanner()
    {
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
        diagnostic_timer_.reset();
#endif
        heartbeat_timer_.reset();
    }
	bool checkstring(std::string r1, std::string& a1, std::string& a2, std::string& a3)
	{
		int tmpp1 = r1.find("-");
		int tmpp2 = r1.find("+");
		if(tmpp1 < 0 || tmpp2 < 0)return false;
		a1 = "";
		a2 = "";
		a3 = "";
		for(int i=0;i<tmpp1;i++)
		{
			a1 += r1[i];
		}
		for(int i=tmpp1+1;i<tmpp2;i++)
		{
			a2 += r1[i];
		}
		for(int i=tmpp2+1;i<r1.length();i++)
		{
			a3 += r1[i];
		}
		return true;
	}
	bool checkpathstring(std::string r1, std::string& a1, std::string& a2, std::string& a3)
	{
		int tmpp1 = r1.find("-");
		int tmpp2 = r1.find("+");
		if(tmpp1 < 0 || tmpp2 < 0)return false;
		a1 = "p_";
		a2 = "p_";
		a3 = "p_";
		for(int i=0;i<tmpp1;i++)
		{
			a1 += r1[i];
		}
		for(int i=tmpp1+1;i<tmpp2;i++)
		{
			a2 += r1[i];
		}
		for(int i=tmpp2+1;i<r1.length();i++)
		{
			if(r1[i] == '0' || r1[i] == '1' ||r1[i] == '2' ||r1[i] == '3' ||r1[i] == '4' ||
			r1[i] == '5' ||r1[i] == '6' ||r1[i] == '7' ||r1[i] == '8' ||r1[i] == '9' )
			a3 += r1[i];
			else
				break;
		}
		
		return true;
	}
	int chassistype;
	void RoutePlanner::initialize(std::string name, tf2_ros::Buffer* tf)
	{
		if(!initialized_){
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
            et7_diagnostics::Work initialization(module_diagnostics_, "gp", "INITIALIZATION", 0.0, false);
            const auto observe_initialization_failure = [&]() noexcept {
                initialization.observe([&] {
                    const auto code = current_fault_.code();
                    et7_diagnostics::Evidence evidence = {{"original_stage", current_fault_.stage()}};
                    for (const auto & item : current_fault_.evidence()) evidence.push_back(item);
                    initialization.complete(diagnosticHealth(code), "INITIALIZATION_FAILED", "GP",
                        std::to_string(static_cast<int>(code)), current_fault_.reason(),
                        evidence, false, "initialization");
                });
            };
#endif
			tf_ = tf;
			
			// ===== ROS2 interfaces (keep all names/topics/services) =====
			// All planning callbacks that touch shared planner state are serialized.
			planner_cb_group_ = this->create_callback_group(
				rclcpp::CallbackGroupType::MutuallyExclusive);

			// service servers
			route_path_server_ = this->create_service<sta_nav_srvs::srv::GetRoutePath>(
			kComputeRouteService,
			std::bind(&RoutePlanner::route_path_callback, this,
						std::placeholders::_1, std::placeholders::_2),
			rmw_qos_profile_services_default, planner_cb_group_);

			tsp_path_server_ = this->create_service<sta_nav_srvs::srv::GetTspPath>(
			kOptimizeWaypointsService,
			std::bind(&RoutePlanner::tsp_path_callback, this,
						std::placeholders::_1, std::placeholders::_2),
			rmw_qos_profile_services_default, planner_cb_group_);

			// 创建独立回调组，使 client 调用不与 service 回调死锁
			client_cb_group_ = this->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive);

			// service clients（挂到独立回调组）
			route_map_client_ = this->create_client<route_map_srvs::srv::GetRouteMap>(kGetRouteMapService, rmw_qos_profile_services_default, client_cb_group_);
			free_path_client_ = this->create_client<sta_nav_srvs::srv::GetRoutePath>(kFreePathRequestService, rmw_qos_profile_services_default, client_cb_group_);

			// Point-cloud updates share the planner group because they update
			// obstacle state read by planning callbacks.
			rclcpp::SubscriptionOptions obs_options;
			obs_options.callback_group = planner_cb_group_;
			obs_sub_ = this->create_subscription<sensor_msgs::msg::PointCloud2>(
			kObstacleCloudTopic,
			rclcpp::SensorDataQoS(),
			std::bind(&RoutePlanner::obsCB, this, std::placeholders::_1),
			obs_options);

			// publishers (queue=1)
			pubPlannerCloud_ = this->create_publisher<sensor_msgs::msg::PointCloud2>(kPlanningObstacleCloudTopic, rclcpp::QoS(1));
			
			// 统一心跳：1Hz 定时器驱动 HeartBeatPublisher 发送。
			// 注意：HeartBeatPublisher::init() 在 main() 中（节点构造完成后）调用，
			// 这里仅注册定时器；回调内用 isInitialized() 守卫，避免 init 之前误发。
			heartbeat_timer_ = this->create_wall_timer(
			std::chrono::seconds(1),
			[this]() {
				const auto fired_at = std::chrono::steady_clock::now();
				const std::uint64_t sequence =
					heartbeat_sequence_.fetch_add(1, std::memory_order_relaxed) + 1;

				long long interval_ms = -1;
				if (sequence > 1) {
					interval_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
						fired_at - heartbeat_last_fire_time_).count();
				}
				heartbeat_last_fire_time_ = fired_at;

				const auto status = node_status_.load(std::memory_order_relaxed);
				RCLCPP_INFO(
					this->get_logger(),
					"[heartbeat-diagnostic] timer fired: seq=%llu interval_ms=%lld "
					"status=%d planner_initialized=%s rclcpp_ok=%s",
					static_cast<unsigned long long>(sequence), interval_ms,
					static_cast<int>(status), initialized_ ? "true" : "false",
					rclcpp::ok() ? "true" : "false");
				LOG(INFO) << "[heartbeat-diagnostic] timer fired: seq=" << sequence
						  << " interval_ms=" << interval_ms
						  << " status=" << static_cast<int>(status)
						  << " planner_initialized=" << (initialized_ ? "true" : "false")
						  << " rclcpp_ok=" << (rclcpp::ok() ? "true" : "false");

				try {
					auto hb = communication_msgs::HeartBeatPublisher::getInstance();
					if (!hb) {
						RCLCPP_ERROR(this->get_logger(),
								 "[heartbeat-diagnostic] publisher instance is null: seq=%llu",
								 static_cast<unsigned long long>(sequence));
						LOG(ERROR) << "[heartbeat-diagnostic] publisher instance is null: seq="
								   << sequence;
						return;
					}

					if (!hb->isInitialized()) {
						RCLCPP_ERROR(this->get_logger(),
								 "[heartbeat-diagnostic] publisher is not initialized: seq=%llu",
								 static_cast<unsigned long long>(sequence));
						LOG(ERROR) << "[heartbeat-diagnostic] publisher is not initialized: seq="
								   << sequence;
						return;
					}

					RCLCPP_INFO(this->get_logger(),
								"[heartbeat-diagnostic] send begin: seq=%llu",
								static_cast<unsigned long long>(sequence));
					LOG(INFO) << "[heartbeat-diagnostic] send begin: seq=" << sequence;

					const auto send_started_at = std::chrono::steady_clock::now();
					const bool send_succeeded = hb->sendHeartBeat(status);
					const auto send_elapsed_us =
						std::chrono::duration_cast<std::chrono::microseconds>(
							std::chrono::steady_clock::now() - send_started_at).count();

					RCLCPP_INFO(this->get_logger(),
								"[heartbeat-diagnostic] send completed: seq=%llu "
								"return_value=%s elapsed_us=%lld",
								static_cast<unsigned long long>(sequence),
								send_succeeded ? "true" : "false",
								static_cast<long long>(send_elapsed_us));
					LOG(INFO) << "[heartbeat-diagnostic] send completed: seq=" << sequence
							  << " return_value=" << (send_succeeded ? "true" : "false")
							  << " elapsed_us=" << send_elapsed_us;
				} catch (const std::exception& exception) {
					RCLCPP_FATAL(this->get_logger(),
								 "[heartbeat-diagnostic] heartbeat threw std::exception: "
								 "seq=%llu what=%s",
								 static_cast<unsigned long long>(sequence), exception.what());
					LOG(ERROR) << "[heartbeat-diagnostic] heartbeat threw std::exception: seq="
							   << sequence << " what=" << exception.what();
					throw;
				} catch (...) {
					RCLCPP_FATAL(this->get_logger(),
								 "[heartbeat-diagnostic] heartbeat threw unknown exception: seq=%llu",
								 static_cast<unsigned long long>(sequence));
					LOG(ERROR) << "[heartbeat-diagnostic] heartbeat threw unknown exception: seq="
							   << sequence;
					throw;
				}
			}
			);
			RCLCPP_INFO(this->get_logger(),
						"[heartbeat-diagnostic] 1 Hz wall timer created; waiting for executor spin");
			LOG(INFO) << "[heartbeat-diagnostic] 1 Hz wall timer created; waiting for executor spin";
			current_edge_index_ = -1;
			update_start_id_ = -1;
            update_end_id_ = -1;
            RoutePlannerConfig config;
            const PlanFault config_failure = config.load(*this);
            if (!config_failure.ok()) {
                current_fault_.adopt(config_failure);
                logCurrentFault();
                    recordDiagnosticFailure(current_fault_);
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
                    observe_initialization_failure();
#endif
                return;
            }

            back_speed_limite_ = config.back_speed_limit;
            chassistype_ = config.chassis_type;
            dynamic_line_keep_dis_ = config.dynamic_line_keep_distance;
            update_edge_dis_ = config.update_edge_distance;
            planner_yaw_ = config.start_yaw_threshold;
            turn_angle_threshold_ = config.turn_angle_threshold;
            dynamic_bezier_factor_ = config.curve_factor;
            d_plan_speed_ = config.dynamic_plan_speed;
            replan_flag_ = false;

            const std::string config_summary = config.summary();
            RCLCPP_INFO(this->get_logger(), "route planner config: %s", config_summary.c_str());
            LOG(INFO) << "route planner config: " << config_summary;

			d_plan_update_start_ = false;
			d_plan_update_goal_ = false;

			
			replanRulers_.clear();
            for (size_t i = 0; i < config.replan_rule_texts.size(); ++i) {
                replanRuler rule;
                if (!checkstring(config.replan_rule_texts[i], rule.first_id,
                                 rule.second_id, rule.add_id)) {
                    current_fault_.trySet(PlanErrorCode::GP2011_INVALID_PLANNER_PARAMETER,
                                   "planner_config_load");
                    current_fault_.put("parameter", "route_planner_node.ruler");
                    current_fault_.put("rule_index", i);
                    current_fault_.put("value", config.replan_rule_texts[i]);
                    current_fault_.put("allowed", "first_id-second_id+add_id");
                    logCurrentFault();
                    recordDiagnosticFailure(current_fault_);
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
                    observe_initialization_failure();
#endif
                    return;
                }
                replanRulers_.push_back(rule);
            }
			// tmp_ruler.first_id = "l_82";
			// tmp_ruler.second_id = "b_66";
			// tmp_ruler.add_id = "p_179";
			// replanRulers_.push_back(tmp_ruler);
			for(int i=0;i<replanRulers_.size();i++)
			{
				LOG(INFO)<< "ruler "<<i<<" "<<replanRulers_[i].first_id<<"  "<<replanRulers_[i].second_id<<"  "<<replanRulers_[i].add_id;
				RCLCPP_INFO(this->get_logger(), "[route_planner] : ruler %d  %s  %s  %s",i,replanRulers_[i].first_id.c_str(),
				replanRulers_[i].second_id.c_str(),replanRulers_[i].add_id.c_str());
			}

			//手动加途经点规则  
			pathRulers_.clear();
			// std::string ruler_prefix = "/route_planner_node/ruler";
			// for(int i=11;i<50;i++)
			// {
			// 	std::string tmp_ruler_name = ruler_prefix + std::to_string(i); 
			// 	nh.param(tmp_ruler_name.c_str(), r1, std::string(""));
			// 	if(r1 != "")
			// 	{
			// 		if(checkpathstring(r1,tmp_path_ruler.goal_id,tmp_path_ruler.check_id,tmp_path_ruler.add_id));
			// 		{
			// 			pathRulers_.push_back(tmp_path_ruler);
			// 		}
			// 	}
			// }
            if (!config.path_rule_file.empty()) {
                std::ifstream file(config.path_rule_file);
                if (!file.is_open()) {
                    current_fault_.trySet(PlanErrorCode::GP1003_RULE_FILE_FAILED,
                                   "planner_config_load");
                    current_fault_.put("file_path", config.path_rule_file);
                    current_fault_.put("operation", "open");
                    logCurrentFault();
                    recordDiagnosticFailure(current_fault_);
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
                    observe_initialization_failure();
#endif
                    return;
                }

                std::string line;
                size_t line_number = 0;
                while (std::getline(file, line)) {
                    ++line_number;
                    boost::algorithm::trim(line);
                    if (line.empty() || line[0] == '#') continue;

                    PathRuler rule;
                    if (!checkpathstring(line, rule.goal_id, rule.check_id, rule.add_id)) {
                        current_fault_.trySet(PlanErrorCode::GP1003_RULE_FILE_FAILED,
                                       "planner_config_load");
                        current_fault_.put("file_path", config.path_rule_file);
                        current_fault_.put("line_number", line_number);
                        current_fault_.put("line", line);
                        current_fault_.put("operation", "parse");
                        logCurrentFault();
                    recordDiagnosticFailure(current_fault_);
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
                    observe_initialization_failure();
#endif
                        return;
                    }
                    pathRulers_.push_back(rule);
                }
            }
			for(int i=0;i<pathRulers_.size();i++)
			{
				LOG(INFO)<< "pathruler "<<i<<" "<<pathRulers_[i].goal_id<<"  "<<pathRulers_[i].check_id<<"  "<<pathRulers_[i].add_id;
				RCLCPP_INFO(this->get_logger(), "[route_planner] : pathruler %d  [%s]  [%s]  [%s]",i,pathRulers_[i].goal_id.c_str(),
				pathRulers_[i].check_id.c_str(),pathRulers_[i].add_id.c_str());
			}
			initialized_ = true;
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
            initialization.complete("OK", "INITIALIZED", "", "", "", {}, false, "initialization");
#endif
			LOG(INFO)<< "init over";
			RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>init over");
		}
		else
		RCLCPP_WARN(this->get_logger(), "This planner has already been initialized, you can't call it twice, doing nothing");
	}
		bool RoutePlanner::processPointcloud(const sensor_msgs::msg::PointCloud2& input)
	{
	obs_points_.clear();

	// ====== 1) 获取 map->base_link 变换（等价替代 tf_->waitForTransform + lookupTransform）======
	Eigen::Matrix4f laser2robotMat = Eigen::Matrix4f::Identity();

	// ROS1: ros::Rate rate(20.0); + spinOnce 等待
	// ROS2: rclcpp::Rate + canTransform 轮询（executor 在外面 spin，这里不再 spinOnce）
	rclcpp::Rate rate(20.0);
	int countFrame = 0;
    bool transform_ok = false;

	// 你原来是 while(1) + try/catch + countFrame>100 break
	while (rclcpp::ok())
	{
		try
		{
		// ROS1: waitForTransform("map","base_link", ros::Time(), ros::Duration(0.1))
		// ROS2: canTransform(target, source, time, timeout)
		// 这里用 TimePointZero 对齐“最新一帧”，语义最接近 ros::Time() 的“最新可用”
		const bool ok = tf_->canTransform(
			"map", "base_link",
			tf2::TimePointZero,
			tf2::durationFromSec(0.1));

		if (!ok)
		{
			rate.sleep();
			countFrame++;
			if (countFrame > 100) {
			LOG(INFO) << "got tf error (canTransform timeout), break";
			break;
			}
			continue;
		}

		geometry_msgs::msg::TransformStamped tf_stamped =
			tf_->lookupTransform("map", "base_link", tf2::TimePointZero);

		// Transform -> R(3x3) + t(3x1)
		tf2::Quaternion q(
			tf_stamped.transform.rotation.x,
			tf_stamped.transform.rotation.y,
			tf_stamped.transform.rotation.z,
			tf_stamped.transform.rotation.w);

		tf2::Matrix3x3 R(q);
		const auto & t = tf_stamped.transform.translation;

		// 填 laser2robotMat（保持你原来 mat_b/mat_t 的填法语义一致）
		laser2robotMat(0, 3) = static_cast<float>(t.x);
		laser2robotMat(1, 3) = static_cast<float>(t.y);
		laser2robotMat(2, 3) = static_cast<float>(t.z);

		for (int i = 0; i < 3; ++i) {
			for (int j = 0; j < 3; ++j) {
			laser2robotMat(i, j) = static_cast<float>(R[i][j]);
			}
		}

        transform_ok = true;
		break;  // 成功拿到 TF 就退出等待循环
		}
		catch (const std::exception & e)
		{
		// ROS1: catch(tf::TransformException ex)
		LOG(INFO) << "got tf error: " << e.what();
		countFrame++;
		if (countFrame > 100) {
			break;
		}
		rate.sleep();
		}
	}

    if (!transform_ok) {
        current_fault_.trySet(PlanErrorCode::GP1002_TF_FAILED, "pointcloud_tf");
        current_fault_.put("source_frame", input.header.frame_id);
        current_fault_.put("target_frame", "map");
        current_fault_.put("vehicle_frame", "base_link");
        current_fault_.put("retry_count", countFrame);
        return false;
    }

	// ====== 2) 点云处理：from msg -> remove NaN -> transform -> 写 obs_points_ ======
	pcl::PointCloud<pcl::PointXYZ> cloud;
	pcl::fromROSMsg(input, cloud);

	std::vector<int> mapping;
	pcl::removeNaNFromPointCloud(cloud, cloud, mapping);

	LOG(INFO) << "processPointcloud  " << cloud.size();
	// 你原来 ROS_INFO("cloud.size() %d", cloud.size())
	RCLCPP_INFO(this->get_logger(), "cloud.size()  %zu", cloud.size());

	pcl::transformPointCloud(cloud, cloud, laser2robotMat);

	LOG(INFO) << "11111";
	for (size_t i = 0; i < cloud.size(); i++)
	{
		obs_points_.push_back(Geolib::Point(cloud.points[i].x, cloud.points[i].y));
	}

	// ====== 3) 发布规划障碍物点云（等价替代 ros::Time::now + pub.publish）======
	sensor_msgs::msg::PointCloud2 laserCloudTemp;
	pcl::toROSMsg(cloud, laserCloudTemp);

	LOG(INFO) << "22222";
	laserCloudTemp.header.stamp = this->now();     // ROS1: ros::Time::now()
	laserCloudTemp.header.frame_id = "map";        // ROS2 通常不要带前导 '/'

	pubPlannerCloud_->publish(laserCloudTemp);     // ROS2 publisher 是 shared_ptr

	LOG(INFO) << "33333";
	return true;
	}

	void RoutePlanner::obsCB(const sensor_msgs::msg::PointCloud2::ConstSharedPtr input)
	{
	    const auto callback_started_at = std::chrono::steady_clock::now();
	    const std::uint64_t sequence =
	        obstacle_callback_sequence_.fetch_add(1, std::memory_order_relaxed) + 1;
	    obs_pointcloud_ = *input;
	    const auto copy_elapsed_us = std::chrono::duration_cast<std::chrono::microseconds>(
	        std::chrono::steady_clock::now() - callback_started_at).count();

	    RCLCPP_INFO_THROTTLE(
	        this->get_logger(), *this->get_clock(), 5000,
	        "[heartbeat-diagnostic] point-cloud callback active in planner callback group: "
	        "seq=%llu data_bytes=%zu copy_elapsed_us=%lld",
	        static_cast<unsigned long long>(sequence), input->data.size(),
	        static_cast<long long>(copy_elapsed_us));
	}
	bool RoutePlanner::route_path_callback_impl(sta_nav_srvs::srv::GetRoutePath::Request & req,sta_nav_srvs::srv::GetRoutePath::Response & res)
	{

        if (!initialized_) {
            if (current_fault_.ok()) {
                current_fault_.trySet(PlanErrorCode::GP2011_INVALID_PLANNER_PARAMETER,
                               "planner_not_initialized");
            }
            logCurrentFault();
            return false;
        }

        const auto input = toCore(req);
        if (!checkRouteRequest(input)) return false;

		auto request = std::make_shared<route_map_srvs::srv::GetRouteMap::Request>();

		LOG(INFO) << "start route planning";
		LOG(INFO) << "start(" << req.start.position.x << "," << req.start.position.y
				<< ") goal(" << req.goal.position.x << "," << req.goal.position.y << ")";
		RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>start route planning");
		RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>start(%.2f, %.2f) goal(%.2f, %.2f)",
				req.start.position.x, req.start.position.y,
				req.goal.position.x, req.goal.position.y);

		// 1) 等 service 就绪（同步语义）
		if (!route_map_client_ || !route_map_client_->wait_for_service(std::chrono::seconds(1))) {
            current_fault_.trySet(PlanErrorCode::GP1001_ROUTE_MAP_SERVICE_FAILED, "route_map_service");
            current_fault_.put("service", route_map_client_ ? route_map_client_->get_service_name() : kGetRouteMapService);
            current_fault_.put("operation", "wait_for_service");
            logCurrentFault();
            return false;
		}

		// 2) 发送请求 + 同步等待 future 完成（保持你原来 call() 的阻塞效果）
		//    client 已挂到独立 callback group，由 MultiThreadedExecutor 的其他线程处理响应，
		//    此处直接 wait future 即可，不会死锁。
		auto future = route_map_client_->async_send_request(request);
		auto future_status = future.wait_for(std::chrono::seconds(5));

		if (future_status != std::future_status::ready) {
            current_fault_.trySet(PlanErrorCode::GP1001_ROUTE_MAP_SERVICE_FAILED, "route_map_service");
            current_fault_.put("service", route_map_client_ ? route_map_client_->get_service_name() : kGetRouteMapService);
            current_fault_.put("operation", "wait_for_response");
            current_fault_.put("timeout_seconds", 5);
            logCurrentFault();
            return false;
		}

		auto response = future.get();
		LOG(INFO) << "got route map : " << response->routemap.nodes.size() << " nodes, "
				<< response->routemap.edges.size() << " edges, "
				<< response->routemap.areas.size() << " areas ";
		RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>got route map : %d nodes %d edges %d areas",
				(int)response->routemap.nodes.size(),
				(int)response->routemap.edges.size(),
				(int)response->routemap.areas.size());

        auto result = toCore(res);
        const bool ok = routeOnMap(input, toCore(response->routemap), result);
        if (ok) res = fromCore(result);
        return ok;
    }

	void RoutePlanner::route_path_callback(const std::shared_ptr<sta_nav_srvs::srv::GetRoutePath::Request> req_ptr,std::shared_ptr<sta_nav_srvs::srv::GetRoutePath::Response> res_ptr)
	{
	auto & req = *req_ptr;
	auto & res = *res_ptr;

#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
    et7_diagnostics::Work work(module_diagnostics_, "gp", "ROUTE_REQUEST", 10.0);
#endif
	const bool ok = this->route_path_callback_impl(req, res);
    if (ok) {recordDiagnosticSuccess();}
    else {recordDiagnosticFailure(current_fault_);}
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
    work.observe([&] {
      // Match the existing fault publisher's fallback without modifying its input.
      const auto code = current_fault_.ok() && !ok ? PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE : current_fault_.code();
      const auto health = ok ? "OK" : diagnosticHealth(code);
      const bool routine_result = !ok && std::string(health) == "OK";
      work.complete(health, ok ? "REQUEST_SUCCEEDED" : "REQUEST_FAILED",
                    "GP", ok ? "" : std::to_string(static_cast<int>(code)),
                    ok ? "" : planning_fault::planErrorReason(code),
                    {{"original_success", ok ? "true" : "false"}, {"original_stage", current_fault_.stage()}},
                    true, routine_result ? "" : "planner_state");
    });
#endif
	if (!ok) {
		RCLCPP_ERROR(this->get_logger(), "[route_planner] route_path_callback_impl failed");
	}
	}
	bool RoutePlanner::tsp_path_callback_impl(sta_nav_srvs::srv::GetTspPath::Request & req,sta_nav_srvs::srv::GetTspPath::Response & res)
	{
		auto request = std::make_shared<route_map_srvs::srv::GetRouteMap::Request>();

		// 1) 等 service 就绪（同步语义）
		if (!route_map_client_ || !route_map_client_->wait_for_service(std::chrono::seconds(1))) {
		current_fault_.trySet(PlanErrorCode::GP1001_ROUTE_MAP_SERVICE_FAILED, "tsp_map_service");
        current_fault_.put("operation", "wait_for_service");
		LOG(INFO) << "route_map service not available";
		RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>route_map service not available");
		return false;
		}

		// 2) 发送请求 + 同步等待 future 完成（保持你原来 call() 的阻塞效果）
		//    client 已挂到独立 callback group，由 MultiThreadedExecutor 的其他线程处理响应，
		//    此处直接 wait future 即可，不会死锁。
		auto future = route_map_client_->async_send_request(request);
		auto future_status = future.wait_for(std::chrono::seconds(5));

		if (future_status != std::future_status::ready) {
		current_fault_.trySet(PlanErrorCode::GP1001_ROUTE_MAP_SERVICE_FAILED, "tsp_map_service");
        current_fault_.put("operation", "wait_for_response");
		LOG(INFO) << "Failed to call route map";
		RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>Failed to call route map");
		return false;
		}

		auto response = future.get();

		LOG(INFO) << "got route map : " << response->routemap.nodes.size() << " nodes, "
				<< response->routemap.edges.size() << " edges, "
				<< response->routemap.areas.size() << " areas ";
		RCLCPP_INFO(this->get_logger(), "[route_planner] : <1>got route map : %d nodes %d edges %d areas",
				(int)response->routemap.nodes.size(),
				(int)response->routemap.edges.size(),
				(int)response->routemap.areas.size());

        auto result = toCore(res);
        const bool ok = sortOnMap(toCore(req), toCore(response->routemap), result);
        res = fromCore(result);
        return ok;
    }

	void RoutePlanner::tsp_path_callback(const std::shared_ptr<sta_nav_srvs::srv::GetTspPath::Request> req_ptr,std::shared_ptr<sta_nav_srvs::srv::GetTspPath::Response> res_ptr)
	{
	auto & req = *req_ptr;
	auto & res = *res_ptr;

    struct RestoreFault {
        planning_fault::PlanFault & target;
        planning_fault::PlanFault saved;
        explicit RestoreFault(planning_fault::PlanFault & value)
          : target(value), saved(value) {target.clear();}
        ~RestoreFault() {target = std::move(saved);}
    } restore(current_fault_);
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
    et7_diagnostics::Work work(module_diagnostics_, "gp", "TSP_REQUEST", 10.0);
#endif
	const bool ok = this->tsp_path_callback_impl(req, res);
    if (ok) {recordDiagnosticSuccess();}
    else {recordDiagnosticFailure(current_fault_);}
#if ROUTE_PLANNER_MODULE_DIAGNOSTICS
    work.observe([&] {
      // Match the existing fault publisher's fallback without modifying its input.
      const auto code = current_fault_.ok() && !ok ? PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE : current_fault_.code();
      const auto health = ok ? "OK" : diagnosticHealth(code);
      const bool routine_result = !ok && std::string(health) == "OK";
      work.complete(health, ok ? "REQUEST_SUCCEEDED" : "REQUEST_FAILED",
                    "GP", ok ? "" : std::to_string(static_cast<int>(code)),
                    ok ? "" : planning_fault::planErrorReason(code),
                    {{"original_success", ok ? "true" : "false"}, {"original_stage", current_fault_.stage()}},
                    true, routine_result ? "" : "planner_state");
    });
#endif
	if (!ok) {
		RCLCPP_ERROR(this->get_logger(), "[route_planner] tsp_path_callback_impl failed");
	}
	}

	void RoutePlanner::start_heartbeat()
	{
		// 在此调用 shared_from_this() 是安全的：本函数由 main() 在节点被
		// std::make_shared 接管之后调用，weak_ptr 已就绪（构造期调用则会抛异常）。
		RCLCPP_INFO(this->get_logger(),
					"[heartbeat-diagnostic] initialization begin: topic=/monitor/heartbeat "
					"identity=route_planner_node version=%s timer_valid=%s",
					ROUTE_PLANNER_VERSION, heartbeat_timer_ ? "true" : "false");
		LOG(INFO) << "[heartbeat-diagnostic] initialization begin: topic=/monitor/heartbeat"
				  << " identity=route_planner_node version=" << ROUTE_PLANNER_VERSION
				  << " timer_valid=" << (heartbeat_timer_ ? "true" : "false");

		try {
			auto hb = communication_msgs::HeartBeatPublisher::getInstance();
			if (!hb) {
				RCLCPP_FATAL(this->get_logger(),
							 "[heartbeat-diagnostic] initialization failed: publisher instance is null");
				LOG(ERROR) << "[heartbeat-diagnostic] initialization failed: publisher instance is null";
				return;
			}

			hb->init(shared_from_this(),
					 "route_planner_node",
					 communication_msgs::NodeType::PLANNING,
					 ROUTE_PLANNER_VERSION);

			const bool publisher_initialized = hb->isInitialized();
			RCLCPP_INFO(this->get_logger(),
						"[heartbeat-diagnostic] initialization completed: "
						"topic=/monitor/heartbeat publisher_initialized=%s",
						publisher_initialized ? "true" : "false");
			LOG(INFO) << "[heartbeat-diagnostic] initialization completed: "
					  << "topic=/monitor/heartbeat publisher_initialized="
					  << (publisher_initialized ? "true" : "false");
		} catch (const std::exception& exception) {
			RCLCPP_FATAL(this->get_logger(),
						 "[heartbeat-diagnostic] initialization threw std::exception: %s",
						 exception.what());
			LOG(ERROR) << "[heartbeat-diagnostic] initialization threw std::exception: "
					   << exception.what();
			throw;
		} catch (...) {
			RCLCPP_FATAL(this->get_logger(),
						 "[heartbeat-diagnostic] initialization threw unknown exception");
			LOG(ERROR) << "[heartbeat-diagnostic] initialization threw unknown exception";
			throw;
		}

	}

	void RoutePlanner::set_node_status(communication_msgs::NodeStatus status)
	{
		const auto previous = node_status_.exchange(status);
		RCLCPP_WARN(this->get_logger(),
					"[heartbeat-diagnostic] node status changed: old=%d new=%d",
					static_cast<int>(previous), static_cast<int>(status));
		LOG(WARNING) << "[heartbeat-diagnostic] node status changed: old="
					 << static_cast<int>(previous)
					 << " new=" << static_cast<int>(status);
	}
	
	bool RoutePlanner::updateobstacle(sta_nav_msgs::msg::GeometryGraph& route_map, std::vector<int> route_path, const geometry_msgs::msg::Pose& posepoint)
	{
		// if(1)//isObstacle && route_path.size())
		// {
		// 	is_graph_change_ = true;
		// 	double tx, ty;
		// 	geometry_msgs::Point start, end, pt, crosspoint, crosstmp;
		// 	pt = posepoint.position;
		// 	int nearby_id = 0;
		// 	//recordlog("updateobstacle");
		// 	isObstacle = false;
		// 	ROS_INFO("[route_planner] : <2>Obst on node ; route_path: %d",  route_path.size());

		// 	int tmpnode = -1;
		// 		if(!updateGraph(route_map, posepoint,tmpnode))
		// 		{
		// 			ROS_INFO("[route_planner] : updateobstacle failed");
		// 			return false;
		// 		}
		// 	pt.x = route_map.nodes[tmpnode].point.x;
		// 	pt.y = route_map.nodes[tmpnode].point.y;

		// 	//节点上遇障碍物 
		// 	//先定位要去的route_path节点，再判断是哪条边，进而确定要删除的边，包含打断过程
		// 	double dis = 10000000000000.0;
		// 	for(int i=0;i< route_path.size();i++)
		// 	{
		// 		double dis_c = sqrt(
		// 		(route_map.nodes[route_path[i]].point.x - pt.x)*(route_map.nodes[route_path[i]].point.x - pt.x) + 
		// 		(route_map.nodes[route_path[i]].point.y - pt.y)*(route_map.nodes[route_path[i]].point.y - pt.y) );
			
		// 		if(dis > dis_c)
		// 		{
		// 			dis = dis_c;
		// 			nearby_id = i;
		// 		}
		// 	}
		// 	ROS_INFO("[route_planner]: updateobstacle min dis to nodes is %.2f  nearby_id: %d (%.2f %.2f)",dis,nearby_id,route_map.nodes[nearby_id].point.x,route_map.nodes[nearby_id].point.y);
		// 	LOG(INFO) << "updateobstacle min dis to nodes is "<<dis<<" nearby_id: "<<nearby_id << "  ("<<route_map.nodes[nearby_id].point.x<<" "<<route_map.nodes[nearby_id].point.y << ")";
		
		// 	{	
		// 		for(int i=0;i<route_map.edges.size();i++)
		// 		{  
		// 			if(route_map.edges[i].start_node_id == route_path[nearby_id] && route_map.edges[i].end_node_id == route_path[nearby_id+1])
		// 			{
		// 				ROS_INFO("[route_planner] : route planner find obs edge #%d  s(%.2f %.2f) -> e(%.2f %.2f)", i,
		// 				route_map.nodes[route_path[nearby_id]].point.x,
		// 				route_map.nodes[route_path[nearby_id]].point.y, 
		// 				route_map.nodes[route_path[nearby_id+1]].point.x,
		// 				route_map.nodes[route_path[nearby_id+1]].point.y);
		// 				route_map.edges[i].weight = 10000000000000.0;
		// 			}
		// 			if(route_map.edges[i].end_node_id == route_path[nearby_id] && route_map.edges[i].start_node_id == route_path[nearby_id+1])
		// 			{
		// 				ROS_INFO("[route_planner] : route planner find obs edge #%d  e(%.2f %.2f) -> s(%.2f %.2f)", i,
		// 				route_map.nodes[route_path[nearby_id]].point.x,
		// 				route_map.nodes[route_path[nearby_id]].point.y, 
		// 				route_map.nodes[route_path[nearby_id+1]].point.x,
		// 				route_map.nodes[route_path[nearby_id+1]].point.y);
		// 				route_map.edges[i].weight = 10000000000000.0;
		// 			}
		// 		}

		// 	}
		// 	else//在路网边上遇障，该点到边终点的边去除
		// 	{
		// 		int nodeindex = -1;
		// 		if(!updateGraph(route_map, posepoint,nodeindex))
		// 		{
		// 			ROS_INFO("[route_planner] : updateobstacle failed");
		// 			return false;
		// 		}
		// 		if(nodeindex == -1 || update_start_id_ == -1 || update_end_id_ == -1)
		// 		{
		// 			ROS_INFO("[route_planner] : route planner updateobstacle failed %d %d %d",nodeindex,update_start_id_,update_end_id_);
		// 			return false;
		// 		}
		// 		//节点update_start_id_到节点update_end_id_的边被打断，该边序号为current_edge_index_
		// 		//更新后，update_start_id_到nodeindex的边为current_edge_index_，nodeindex到update_end_id_为最后一个边
		// 		for(int i=1;i< route_path.size();i++)
		// 		{
		// 			if(route_path[i-1] == update_start_id_ && route_path[i] == update_end_id_)
		// 			{
		// 				route_map.edges[route_map.edges.size() - 1].weight = 10000000000000.0;
		// 			}
		// 			if(route_path[i-1] == update_end_id_ && route_path[i] == update_start_id_)
		// 			{
		// 				route_map.edges[current_edge_index_].weight = 10000000000000.0;
		// 			}
		// 		}
		// 	}
			
		// }
		return true;
	}

    bool RoutePlanner::prepareObstaclePoints() { return processPointcloud(obs_pointcloud_); }
    gp_core::Time RoutePlanner::routeStamp() const {
        return toCore(static_cast<builtin_interfaces::msg::Time>(now()));
    }
    void RoutePlanner::clearObstacleMarker() { isObstacle = false; }

    // 保留旧 SDK 可观察的进程共享历史和更新时机。
    RoutePlanner::HistorySize RoutePlanner::historySize() const {
        return {old_route_map_.nodes.size(), old_route_map_.edges.size(), old_path_index_.size()};
    }
    void RoutePlanner::remember(const gp_core::GeometryGraph& graph, const std::vector<int>& indices) {
        old_route_map_ = fromCore(graph);
        old_path_index_ = indices;
    }

    bool RoutePlanner::assembleResult(const gp_core::GeometryGraph& graph,
                                      const std::vector<int>& indices, gp_core::RoutePath& result) {
        gp_core::RoutePath candidate;
        candidate.header = toCore(global_route_path_.header);
        candidate.start = toCore(global_route_path_.start);
        candidate.goal = toCore(global_route_path_.goal);
        const bool ok = Planner::reconfigurePlan(graph, indices, candidate);
        global_route_path_ = fromCore(candidate);
        if (ok) result = std::move(candidate);
        return ok;
    }

    void RoutePlanner::writeMessage(gp_core::SourceLocation location, MessageLevel level,
                                   const char* format, std::va_list args) const {
        const auto logger = get_logger();
        const int severity = level == MessageLevel::info ? RCUTILS_LOG_SEVERITY_INFO :
                             level == MessageLevel::warn ? RCUTILS_LOG_SEVERITY_WARN : RCUTILS_LOG_SEVERITY_ERROR;
        writeRosLog(logger, severity, location, format, args);
    }

    bool RoutePlanner::dynamic_changemap(geometry_msgs::msg::Pose start, geometry_msgs::msg::Pose goal,
                                         sta_nav_msgs::msg::GeometryGraph& graph) {
        auto work = toCore(graph);
        const bool ok = Planner::dynamic_changemap(toCore(start), toCore(goal), work);
        graph = fromCore(work);
        return ok;
    }
    bool RoutePlanner::getRoutePlan(geometry_msgs::msg::Pose start, geometry_msgs::msg::Pose goal,
                                    sta_nav_msgs::msg::GeometryGraph& graph, std::vector<int>& indices,
                                    const std::vector<geometry_msgs::msg::Pose>& points, int type) {
        auto work = toCore(graph);
        const bool ok = Planner::getRoutePlan(toCore(start), toCore(goal), work, indices, toCore(points), type);
        graph = fromCore(work);
        return ok;
    }
    bool RoutePlanner::unStopPlan(sta_nav_msgs::msg::GeometryGraph& graph,
                                  const std::vector<geometry_msgs::msg::Pose>& points,
                                  std::vector<int>& indices, double yaw) {
        auto work = toCore(graph);
        const bool ok = Planner::unStopPlan(work, toCore(points), indices, yaw);
        graph = fromCore(work);
        return ok;
    }
    bool RoutePlanner::updateGraph(sta_nav_msgs::msg::GeometryGraph& graph, const geometry_msgs::msg::Pose& pose,
                                   int& index, bool start, PlanErrorCode off_graph_code) {
        auto work = toCore(graph);
        const bool ok = Planner::updateGraph(work, toCore(pose), index, start, off_graph_code);
        graph = fromCore(work);
        return ok;
    }
    bool RoutePlanner::getEdge(const sta_nav_msgs::msg::GeometryGraph& graph, sta_nav_msgs::msg::Edge& edge,
                               int start, int end, int preferred) {
        auto value = toCore(edge);
        const bool ok = Planner::getEdge(toCore(graph), value, start, end, preferred);
        edge = fromCore(value);
        return ok;
    }
    bool RoutePlanner::reconfigurePlan(const sta_nav_msgs::msg::GeometryGraph& graph,
                                       std::vector<int> indices, sta_nav_msgs::msg::RoutePath& path) {
        auto value = toCore(path);
        const bool ok = Planner::reconfigurePlan(toCore(graph), std::move(indices), value);
        path = fromCore(value);
        return ok;
    }
    bool RoutePlanner::updatepointcloudobstacle(sta_nav_msgs::msg::GeometryGraph& graph, std::vector<int> indices,
                                               const geometry_msgs::msg::Pose& pose) {
        auto work = toCore(graph);
        const bool ok = Planner::updatepointcloudobstacle(work, std::move(indices), toCore(pose));
        graph = fromCore(work);
        return ok;
    }
    bool RoutePlanner::checkedgebypointcloud(const sta_nav_msgs::msg::GeometryGraph& graph,
                                             sta_nav_msgs::msg::Edge edge) {
        return Planner::checkedgebypointcloud(toCore(graph), toCore(edge));
    }
    double RoutePlanner::getmindis2edge(const sta_nav_msgs::msg::GeometryGraph& graph,
                                        const sta_nav_msgs::msg::Edge& edge, geometry_msgs::msg::Point point,
                                        geometry_msgs::msg::Point& nearest, std::vector<double>& directions) {
        auto value = toCore(nearest);
        const double distance = Planner::getmindis2edge(toCore(graph), toCore(edge), toCore(point), value, directions);
        nearest = fromCore(value);
        return distance;
    }
    void RoutePlanner::getmindis2node(sta_nav_msgs::msg::GeometryGraph& graph, const geometry_msgs::msg::Point& point,
                                      geometry_msgs::msg::Point& nearest, double& distance, int& index) {
        auto work = toCore(graph);
        auto value = toCore(nearest);
        Planner::getmindis2node(work, toCore(point), value, distance, index);
        nearest = fromCore(value);
    }

    double get_dyaw(double robot, double goal) { return gp_core::get_dyaw(robot, goal); }
    void check_route_direct(int direct, double yaw, std::vector<double>& directions) {
        gp_core::check_route_direct(direct, yaw, directions);
    }
}
