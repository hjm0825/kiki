#include "map_server.h"
#include <heart_beat_publisher.h>
#include <glog/logging.h>
#include <cstdlib>
#include <filesystem>

static void SignalHandle(const char *data, int size)
{
    // 检查data是否为空
    if (data == nullptr)
    {
        LOG(ERROR) << "Data pointer is null";
        return;
    }

    // 检查size是否合理
    if (size == 0)
    {
        LOG(ERROR) << "Size is invalid";
        return;
    }

    std::string str = std::string(data, size);

    // 也可以同时写入到 glog
    LOG(ERROR) << "程序崩溃: " << str;
}

// 创建日志目录
static bool createDirectory(const std::string &dir_path)
{
    std::error_code error;
    std::filesystem::create_directories(dir_path, error);
    return !error;
}

// 获取当前日期字符串，格式为 YYYYMMDD
static std::string getCurrentDateStr()
{
    std::time_t now = std::time(nullptr);
    std::tm tm_now;
    localtime_r(&now, &tm_now);
    std::stringstream ss;
    ss << std::put_time(&tm_now, "%Y%m%d");
    return ss.str();
}

int main(int argc, char *argv[])
{
    rclcpp::init(argc, argv);

    // glog
    FLAGS_max_log_size = 100;
    const char *ros_log_dir = std::getenv("ROS_LOG_DIR");
    const std::filesystem::path log_root =
        ros_log_dir && ros_log_dir[0] != '\0'
        ? std::filesystem::path(ros_log_dir)
        : std::filesystem::path("/tmp/planning_sim_logs");
    std::string log_path =
        (log_root / getCurrentDateStr() / "route_map_server").string();
    std::string log_file_path = log_path + "/route_map_server_";
    if (!createDirectory(log_path))
    {
        return 1;
    }
    google::InitGoogleLogging("route_map_server");
    google::SetLogDestination(google::GLOG_INFO, log_file_path.c_str());
    google::InstallFailureSignalHandler();
    google::InstallFailureWriter(&SignalHandle);
    FLAGS_logbufsecs = 0;

    std::cout << "[route_map_server]: " << PRJ_VERSION << " 版本节点启动" << std::endl;
    LOG(INFO) << "[route_map_server]: " << PRJ_VERSION << " 版本节点启动";

    auto node = std::make_shared<MapServer>();
    communication_msgs::HeartBeatPublisher::getInstance()->init(
        node,
        "route_map_server",
        communication_msgs::NodeType::TOOL,
        PRJ_VERSION);
    std::cout << "[route_map_server]: 节点初始化完成" << std::endl;
    LOG(INFO) << "[route_map_server]: 节点初始化完成";

    // 使用多线程执行器，支持并发服务请求
    rclcpp::executors::MultiThreadedExecutor executor;
    executor.add_node(node);
    executor.spin();

    // 退出前发送 SHUTTING_DOWN 心跳
    communication_msgs::HeartBeatPublisher::getInstance()->sendHeartBeat(
        communication_msgs::NodeStatus::SHUTTING_DOWN);
    rclcpp::shutdown();
    std::cout << "[route_map_server]: 节点结束" << std::endl;
    LOG(INFO) << "[route_map_server]: 节点结束";
    google::ShutdownGoogleLogging();
    return 0;
}
