#pragma once

#include <utility>
#include <route_planner_core/types.hpp>
#include <sta_nav_msgs/msg/geometry_graph.hpp>
#include <sta_nav_srvs/srv/get_route_path.hpp>
#include <sta_nav_srvs/srv/get_tsp_path.hpp>

namespace route_planner {
namespace conversion {

template <class Out, class In, class Convert>
void copyArray(Out& out, const In& in, Convert convert) {
  out.resize(in.size());
  for (std::size_t i = 0; i < in.size(); ++i) convert(out[i], in[i]);
}

template <class Out, class In>
void copyTime(Out& out, const In& in) {
  out.sec = in.sec;
  out.nanosec = in.nanosec;
}

template <class Out, class In>
void copyHeader(Out& out, const In& in) {
  copyTime(out.stamp, in.stamp);
  out.frame_id = in.frame_id;
}

template <class Out, class In>
void copyPoint(Out& out, const In& in) {
  out.x = in.x;
  out.y = in.y;
  out.z = in.z;
}

template <class Out, class In>
void copyQuaternion(Out& out, const In& in) {
  out.x = in.x;
  out.y = in.y;
  out.z = in.z;
  out.w = in.w;
}

template <class Out, class In>
void copyPose(Out& out, const In& in) {
  copyPoint(out.position, in.position);
  copyQuaternion(out.orientation, in.orientation);
}

template <class Out, class In>
void copyLimitProperty(Out& out, const In& in) {
  out.key = in.key;
  out.value = in.value;
}

template <class Out, class In>
void copySelfDefine(Out& out, const In& in) {
  out.key = in.key;
  out.value = in.value;
}

template <class Out, class In>
void copyPointLimit(Out& out, const In& in) {
  out.id = in.id;
  out.name = in.name;
  out.direct_fix = in.direct_fix;
  out.task_id = in.task_id;
  out.offset = in.offset;
  out.startdelay = in.startdelay;
  out.enddelay = in.enddelay;
  out.pointtype = in.pointtype;
}

template <class Out, class In>
void copyNavLimit(Out& out, const In& in) {
  out.id = in.id;
  out.name = in.name;
  out.plan_type = in.plan_type;
  out.control_type = in.control_type;
  out.direct = in.direct;
  out.chassistype = in.chassistype;
  out.obstype = in.obstype;
  out.left_lanenum = in.left_lanenum;
  out.right_lanenum = in.right_lanenum;
  out.lanewidth = in.lanewidth;
  out.runtype = in.runtype;
  out.maxthrottle = in.maxthrottle;
  out.minthrottle = in.minthrottle;
  out.maxbrake = in.maxbrake;
  out.minbrake = in.minbrake;
  out.maxsteer = in.maxsteer;
  out.minsteer = in.minsteer;
  out.maxgear = in.maxgear;
  out.mingear = in.mingear;
  out.maxspeed = in.maxspeed;
  out.minspeed = in.minspeed;
  out.maxtheta = in.maxtheta;
  out.mintheta = in.mintheta;
  out.rotatevel = in.rotatevel;
  out.xy_tolerance = in.xy_tolerance;
  out.theta_tolerance = in.theta_tolerance;
  out.slowdis = in.slowdis;
  out.followdis = in.followdis;
  out.obscost = in.obscost;
  out.obstime = in.obstime;
  out.replantime = in.replantime;
  out.pathfile = in.pathfile;
  out.type = in.type;
  out.linetype = in.linetype;
  copyArray(out.other, in.other, [](auto& dst, const auto& src) { copyLimitProperty(dst, src); });
}

template <class Out, class In>
void copyNode(Out& out, const In& in) {
  out.id = in.id;
  out.name = in.name;
  out.num = in.num;
  copyPoint(out.point, in.point);
  copyPoint(out.gpspoint, in.gpspoint);
  copyQuaternion(out.orientation, in.orientation);
  copyQuaternion(out.gpsorientation, in.gpsorientation);
  copyPointLimit(out.limit, in.limit);
  copyArray(out.other, in.other, [](auto& dst, const auto& src) { copySelfDefine(dst, src); });
}

template <class Out, class In>
void copyEdge(Out& out, const In& in) {
  out.id = in.id;
  out.name = in.name;
  out.start_node_id = in.start_node_id;
  out.end_node_id = in.end_node_id;
  out.start_id = in.start_id;
  out.end_id = in.end_id;
  out.weight = in.weight;
  out.roadwidth = in.roadwidth;
  out.radius = in.radius;
  out.type = in.type;
  copyArray(out.points, in.points, [](auto& dst, const auto& src) { copyPoint(dst, src); });
  copyArray(out.orientations, in.orientations, [](auto& dst, const auto& src) { copyQuaternion(dst, src); });
  out.params = in.params;
  copyNavLimit(out.limit, in.limit);
}

template <class Out, class In>
void copyArea(Out& out, const In& in) {
  out.id = in.id;
  out.name = in.name;
  out.category = in.category;
  out.safety_distance = in.safety_distance;
  out.height = in.height;
  out.stage = in.stage;
  out.type = in.type;
  copyArray(out.points, in.points, [](auto& dst, const auto& src) { copyPoint(dst, src); });
  copyArray(out.orientations, in.orientations, [](auto& dst, const auto& src) { copyQuaternion(dst, src); });
  copyArray(out.other, in.other, [](auto& dst, const auto& src) { copySelfDefine(dst, src); });
}

template <class Out, class In>
void copyGeometryGraph(Out& out, const In& in) {
  copyHeader(out.header, in.header);
  copyArray(out.nodes, in.nodes, [](auto& dst, const auto& src) { copyNode(dst, src); });
  copyArray(out.edges, in.edges, [](auto& dst, const auto& src) { copyEdge(dst, src); });
  copyArray(out.areas, in.areas, [](auto& dst, const auto& src) { copyArea(dst, src); });
}

template <class Out, class In>
void copyCurve(Out& out, const In& in) {
  out.type = in.type;
  out.id = in.id;
  copyArray(out.points, in.points, [](auto& dst, const auto& src) { copyPoint(dst, src); });
  copyArray(out.orientations, in.orientations, [](auto& dst, const auto& src) { copyQuaternion(dst, src); });
  out.curs = in.curs;
  out.vels = in.vels;
  out.llanenum = in.llanenum;
  out.rlanenum = in.rlanenum;
  out.lanewidth = in.lanewidth;
  out.name = in.name;
  out.resolution = in.resolution;
  copyNode(out.startnode, in.startnode);
  copyNode(out.endnode, in.endnode);
  out.params = in.params;
  copyNavLimit(out.limit, in.limit);
}

template <class Out, class In>
void copyRoutePath(Out& out, const In& in) {
  copyHeader(out.header, in.header);
  copyPose(out.start, in.start);
  copyPose(out.goal, in.goal);
  copyArray(out.curves, in.curves, [](auto& dst, const auto& src) { copyCurve(dst, src); });
}

template <class Out, class In>
void copyRouteRequest(Out& out, const In& in) {
  out.plantype = in.plantype;
  copyPose(out.start, in.start);
  copyPose(out.goal, in.goal);
  copyArray(out.points, in.points, [](auto& dst, const auto& src) { copyPose(dst, src); });
  out.id = in.id;
}

template <class Out, class In>
void copyRouteResponse(Out& out, const In& in) {
  copyRoutePath(out.routepath, in.routepath);
  out.id = in.id;
  copyArray(out.tsppath, in.tsppath, [](auto& dst, const auto& src) { copyPose(dst, src); });
  copyArray(out.allpath, in.allpath, [](auto& dst, const auto& src) { copyPose(dst, src); });
}

template <class Out, class In>
void copyTspRequest(Out& out, const In& in) {
  out.plantype = in.plantype;
  copyArray(out.points, in.points, [](auto& dst, const auto& src) { copyPose(dst, src); });
  out.id = in.id;
}

template <class Out, class In>
void copyTspResponse(Out& out, const In& in) {
  out.id = in.id;
  copyArray(out.tsppath, in.tsppath, [](auto& dst, const auto& src) { copyPose(dst, src); });
  copyArray(out.allpath, in.allpath, [](auto& dst, const auto& src) { copyPose(dst, src); });
}

}  // namespace conversion

inline gp_core::Time toCore(const builtin_interfaces::msg::Time& value) {
  gp_core::Time out;
  conversion::copyTime(out, value);
  return out;
}

inline builtin_interfaces::msg::Time fromCore(const gp_core::Time& value) {
  builtin_interfaces::msg::Time out;
  conversion::copyTime(out, value);
  return out;
}

inline gp_core::Header toCore(const std_msgs::msg::Header& value) {
  gp_core::Header out;
  conversion::copyHeader(out, value);
  return out;
}

inline std_msgs::msg::Header fromCore(const gp_core::Header& value) {
  std_msgs::msg::Header out;
  conversion::copyHeader(out, value);
  return out;
}

inline gp_core::Point toCore(const geometry_msgs::msg::Point& value) {
  gp_core::Point out;
  conversion::copyPoint(out, value);
  return out;
}

inline geometry_msgs::msg::Point fromCore(const gp_core::Point& value) {
  geometry_msgs::msg::Point out;
  conversion::copyPoint(out, value);
  return out;
}

inline gp_core::Quaternion toCore(const geometry_msgs::msg::Quaternion& value) {
  gp_core::Quaternion out;
  conversion::copyQuaternion(out, value);
  return out;
}

inline geometry_msgs::msg::Quaternion fromCore(const gp_core::Quaternion& value) {
  geometry_msgs::msg::Quaternion out;
  conversion::copyQuaternion(out, value);
  return out;
}

inline gp_core::Pose toCore(const geometry_msgs::msg::Pose& value) {
  gp_core::Pose out;
  conversion::copyPose(out, value);
  return out;
}

inline geometry_msgs::msg::Pose fromCore(const gp_core::Pose& value) {
  geometry_msgs::msg::Pose out;
  conversion::copyPose(out, value);
  return out;
}

inline gp_core::LimitProperty toCore(const sta_common_msgs::msg::SelfDefine& value) {
  gp_core::LimitProperty out;
  conversion::copyLimitProperty(out, value);
  return out;
}

inline sta_common_msgs::msg::SelfDefine fromCore(const gp_core::LimitProperty& value) {
  sta_common_msgs::msg::SelfDefine out;
  conversion::copyLimitProperty(out, value);
  return out;
}

inline gp_core::SelfDefine toCore(const sta_nav_msgs::msg::SelfDefine& value) {
  gp_core::SelfDefine out;
  conversion::copySelfDefine(out, value);
  return out;
}

inline sta_nav_msgs::msg::SelfDefine fromCore(const gp_core::SelfDefine& value) {
  sta_nav_msgs::msg::SelfDefine out;
  conversion::copySelfDefine(out, value);
  return out;
}

inline gp_core::PointLimit toCore(const sta_common_msgs::msg::PointLimit& value) {
  gp_core::PointLimit out;
  conversion::copyPointLimit(out, value);
  return out;
}

inline sta_common_msgs::msg::PointLimit fromCore(const gp_core::PointLimit& value) {
  sta_common_msgs::msg::PointLimit out;
  conversion::copyPointLimit(out, value);
  return out;
}

inline gp_core::NavLimit toCore(const sta_common_msgs::msg::NavLimit& value) {
  gp_core::NavLimit out;
  conversion::copyNavLimit(out, value);
  return out;
}

inline sta_common_msgs::msg::NavLimit fromCore(const gp_core::NavLimit& value) {
  sta_common_msgs::msg::NavLimit out;
  conversion::copyNavLimit(out, value);
  return out;
}

inline gp_core::Node toCore(const sta_nav_msgs::msg::Node& value) {
  gp_core::Node out;
  conversion::copyNode(out, value);
  return out;
}

inline sta_nav_msgs::msg::Node fromCore(const gp_core::Node& value) {
  sta_nav_msgs::msg::Node out;
  conversion::copyNode(out, value);
  return out;
}

inline gp_core::Edge toCore(const sta_nav_msgs::msg::Edge& value) {
  gp_core::Edge out;
  conversion::copyEdge(out, value);
  return out;
}

inline sta_nav_msgs::msg::Edge fromCore(const gp_core::Edge& value) {
  sta_nav_msgs::msg::Edge out;
  conversion::copyEdge(out, value);
  return out;
}

inline gp_core::Area toCore(const sta_nav_msgs::msg::Area& value) {
  gp_core::Area out;
  conversion::copyArea(out, value);
  return out;
}

inline sta_nav_msgs::msg::Area fromCore(const gp_core::Area& value) {
  sta_nav_msgs::msg::Area out;
  conversion::copyArea(out, value);
  return out;
}

inline gp_core::GeometryGraph toCore(const sta_nav_msgs::msg::GeometryGraph& value) {
  gp_core::GeometryGraph out;
  conversion::copyGeometryGraph(out, value);
  return out;
}

inline sta_nav_msgs::msg::GeometryGraph fromCore(const gp_core::GeometryGraph& value) {
  sta_nav_msgs::msg::GeometryGraph out;
  conversion::copyGeometryGraph(out, value);
  return out;
}

inline gp_core::Curve toCore(const sta_nav_msgs::msg::Curve& value) {
  gp_core::Curve out;
  conversion::copyCurve(out, value);
  return out;
}

inline sta_nav_msgs::msg::Curve fromCore(const gp_core::Curve& value) {
  sta_nav_msgs::msg::Curve out;
  conversion::copyCurve(out, value);
  return out;
}

inline gp_core::RoutePath toCore(const sta_nav_msgs::msg::RoutePath& value) {
  gp_core::RoutePath out;
  conversion::copyRoutePath(out, value);
  return out;
}

inline sta_nav_msgs::msg::RoutePath fromCore(const gp_core::RoutePath& value) {
  sta_nav_msgs::msg::RoutePath out;
  conversion::copyRoutePath(out, value);
  return out;
}

inline gp_core::RouteRequest toCore(const sta_nav_srvs::srv::GetRoutePath::Request& value) {
  gp_core::RouteRequest out;
  conversion::copyRouteRequest(out, value);
  return out;
}

inline sta_nav_srvs::srv::GetRoutePath::Request fromCore(const gp_core::RouteRequest& value) {
  sta_nav_srvs::srv::GetRoutePath::Request out;
  conversion::copyRouteRequest(out, value);
  return out;
}

inline gp_core::RouteResponse toCore(const sta_nav_srvs::srv::GetRoutePath::Response& value) {
  gp_core::RouteResponse out;
  conversion::copyRouteResponse(out, value);
  return out;
}

inline sta_nav_srvs::srv::GetRoutePath::Response fromCore(const gp_core::RouteResponse& value) {
  sta_nav_srvs::srv::GetRoutePath::Response out;
  conversion::copyRouteResponse(out, value);
  return out;
}

inline gp_core::TspRequest toCore(const sta_nav_srvs::srv::GetTspPath::Request& value) {
  gp_core::TspRequest out;
  conversion::copyTspRequest(out, value);
  return out;
}

inline sta_nav_srvs::srv::GetTspPath::Request fromCore(const gp_core::TspRequest& value) {
  sta_nav_srvs::srv::GetTspPath::Request out;
  conversion::copyTspRequest(out, value);
  return out;
}

inline gp_core::TspResponse toCore(const sta_nav_srvs::srv::GetTspPath::Response& value) {
  gp_core::TspResponse out;
  conversion::copyTspResponse(out, value);
  return out;
}

inline sta_nav_srvs::srv::GetTspPath::Response fromCore(const gp_core::TspResponse& value) {
  sta_nav_srvs::srv::GetTspPath::Response out;
  conversion::copyTspResponse(out, value);
  return out;
}

template <class T>
auto toCore(const std::vector<T>& values) -> std::vector<decltype(toCore(std::declval<const T&>()))> {
  std::vector<decltype(toCore(std::declval<const T&>()))> result;
  result.reserve(values.size());
  for (const auto& value : values) result.push_back(toCore(value));
  return result;
}

template <class T>
auto fromCore(const std::vector<T>& values) -> std::vector<decltype(fromCore(std::declval<const T&>()))> {
  std::vector<decltype(fromCore(std::declval<const T&>()))> result;
  result.reserve(values.size());
  for (const auto& value : values) result.push_back(fromCore(value));
  return result;
}

}  // namespace route_planner
