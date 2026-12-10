#include <memory>
#include <string>
#include <cstdlib>
#include <filesystem>
#include <chrono>
#include <ctime>
#include <sstream>
#include <iomanip>
#include <sys/stat.h>
#include <glog/logging.h>
#include "rclcpp/rclcpp.hpp"
#include "tf2_ros/buffer.h"
#include "tf2_ros/transform_listener.h"
#include "local_path_planner/local_path_planner.h"
#include "heart_beat_publisher.h"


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

int main(int argc, char** argv)
{
	rclcpp::init(argc, argv);

	const char *ros_log_dir = std::getenv("ROS_LOG_DIR");
	const std::filesystem::path log_root =
		ros_log_dir && ros_log_dir[0] != '\0'
		? std::filesystem::path(ros_log_dir)
		: std::filesystem::path("/tmp/planning_sim_logs");
	std::string log_dir =
		(log_root / getCurrentDateStr() / "local_path_planner").string();
	std::string log_file_prefix = log_dir + "/local_path_planner_";
	if (!createDirectory(log_dir)) return 1;
	FLAGS_max_log_size = 10;
	FLAGS_logbufsecs = 0;
	google::InitGoogleLogging("LOCAL_PATH_PLANNER");
	google::SetLogDestination(google::GLOG_INFO, log_file_prefix.c_str());
	google::InstallFailureSignalHandler();
	google::InstallFailureWriter(&SignalHandle);

	// ========== 创建 ROS2 节点 ==========
	auto node = std::make_shared<rclcpp::Node>("local_path_planner");

	// ========== 创建 tf2 相关对象 ==========
	auto tf_buffer = std::make_shared<tf2_ros::Buffer>(node->get_clock());
	auto tf_listener = std::make_shared<tf2_ros::TransformListener>(*tf_buffer);

	// ========== 创建 LocalPathPlanner 实例并初始化 ==========
	auto planner = std::make_shared<local_path_planner::LocalPathPlanner>();
	planner->initialize("local_path_planner", node, tf_buffer);
	LOG(INFO) << "LocalPathPlanner node started, waiting for move_base connections...";
	// ========== 【新增】心跳发布器初始化 ==========
	auto hb_pub = communication_msgs::HeartBeatPublisher::getInstance();
	// 参数：节点名、节点类型、版本号（枚举 NodeType 需根据实际情况填写，此处示例为 PERCEPTION）
	hb_pub->init(node, "local_path_planner", communication_msgs::NodeType::PERCEPTION, "v1.0.0");
	hb_pub->setDebugLog(true);   // 可选，开启调试日志

	// ========== 创建多线程执行器（用于处理回调） ==========
	// Run heartbeat as a ROS callback so MultiThreadedExecutor can stay inside
	// spin() and execute the dedicated local-decision callback group in parallel.
	auto heartbeat_timer = node->create_wall_timer(
		std::chrono::seconds(1), [planner, &hb_pub]() {
			const communication_msgs::NodeStatus status =
				planner->getHeartbeatStatus();
			hb_pub->sendHeartBeat(status);
		});

	rclcpp::executors::MultiThreadedExecutor executor;
	executor.add_node(node);
	executor.spin();

	// ========== 退出前发送关闭状态并清理 ==========
	hb_pub->sendHeartBeat(communication_msgs::NodeStatus::SHUTTING_DOWN);
	communication_msgs::HeartBeatPublisher::destroyInstance();

	LOG(INFO) << "local_path_planner node exit!";
	google::ShutdownGoogleLogging();
	rclcpp::shutdown();
	return 0;
}
