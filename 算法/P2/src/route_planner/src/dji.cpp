#include <route_planner/dji.h>
#include <route_planner/core_conversion.hpp>
#include <cstdio>
#include <utility>

// 旧 SDK 的链接符号，G0 外部探针直接调用 normalizeAngle。
double normalizeAngle(double angle) { return gp_core::normalizeAngle(angle); }
double getYawFromQuaternion(const geometry_msgs::msg::Quaternion& q) {
    return gp_core::getYawFromQuaternion(route_planner::toCore(q));
}

void route_planner::writeRosLog(const rclcpp::Logger& logger, int severity,
                                const gp_core::SourceLocation& source,
                                const char* format, std::va_list args)
{
    if (!rcutils_logging_logger_is_enabled_for(logger.get_name(), severity)) return;
    // 常规消息在栈上格式化，含长路段 ID 的诊断仍完整传递。
    char buffer[256];
    std::va_list copy;
    va_copy(copy, args);
    const int size = std::vsnprintf(buffer, sizeof(buffer), format, copy);
    va_end(copy);
    if (size < 0) return;
    const char* message = buffer;
    std::vector<char> full;
    if (static_cast<std::size_t>(size) >= sizeof(buffer)) {
        full.resize(static_cast<std::size_t>(size) + 1);
        std::vsnprintf(full.data(), full.size(), format, args);
        message = full.data();
    }
    rcutils_log_location_t location{source.function_name, source.file_name, source.line_number};
    rcutils_log(&location, severity, logger.get_name(), "%s", message);
}

void route_planner::algorithmLog(gp_core::LogLevel level, const gp_core::SourceLocation& source,
                                 const char* format, std::va_list args)
{
    static const auto logger = rclcpp::get_logger("route_planner.algorithm");
    int severity = RCUTILS_LOG_SEVERITY_INFO;
    switch (level) {
    case gp_core::LogLevel::Debug: severity = RCUTILS_LOG_SEVERITY_DEBUG; break;
    case gp_core::LogLevel::Info:  break;
    case gp_core::LogLevel::Warn:  severity = RCUTILS_LOG_SEVERITY_WARN; break;
    case gp_core::LogLevel::Error: severity = RCUTILS_LOG_SEVERITY_ERROR; break;
    }
    writeRosLog(logger, severity, source, format, args);
}

Dijkstra::Dijkstra() : GraphSearch(route_planner::algorithmLog) {}

Dijkstra::Dijkstra(sta_nav_msgs::msg::GeometryGraph map) : Dijkstra() {
    setMap(std::move(map));
}

void Dijkstra::setMap(sta_nav_msgs::msg::GeometryGraph map) {
    route_map_ = std::move(map);
    build(route_planner::toCore(route_map_));
}

void Dijkstra::addedge(sta_nav_msgs::msg::Edge edge, int index, bool bydirect, int direct) {
    GraphSearch::addedge(route_planner::toCore(route_map_), route_planner::toCore(edge),
                         index, bydirect, direct);
}
