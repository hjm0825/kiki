#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace gp_core {

struct Time {
  std::int32_t sec = 0;
  std::uint32_t nanosec = 0;
};

struct Header {
  Time stamp;
  std::string frame_id;
};

struct Point {
  double x = 0;
  double y = 0;
  double z = 0;
};

struct Quaternion {
  double x = 0;
  double y = 0;
  double z = 0;
  double w = 1;
};

struct Pose {
  Point position;
  Quaternion orientation;
};

struct LimitProperty {
  std::string key;
  std::string value;
};

struct SelfDefine {
  std::string key;
  std::string value;
};

struct PointLimit {
  std::uint16_t id = 0;
  std::string name;
  bool direct_fix = false;
  std::uint16_t task_id = 0;
  double offset = 0;
  double startdelay = 0;
  double enddelay = 0;
  std::string pointtype;
};

struct NavLimit {
  std::uint16_t id = 0;
  std::string name;
  std::uint8_t plan_type = 0;
  std::uint8_t control_type = 0;
  std::uint8_t direct = 0;
  std::uint8_t chassistype = 0;
  std::uint8_t obstype = 0;
  std::uint8_t left_lanenum = 0;
  std::uint8_t right_lanenum = 0;
  double lanewidth = 0;
  std::uint8_t runtype = 0;
  double maxthrottle = 0;
  double minthrottle = 0;
  double maxbrake = 0;
  double minbrake = 0;
  double maxsteer = 0;
  double minsteer = 0;
  std::uint8_t maxgear = 0;
  std::uint8_t mingear = 0;
  double maxspeed = 0;
  double minspeed = 0;
  double maxtheta = 0;
  double mintheta = 0;
  double rotatevel = 0;
  double xy_tolerance = 0;
  double theta_tolerance = 0;
  double slowdis = 0;
  double followdis = 0;
  double obscost = 0;
  double obstime = 0;
  double replantime = 0;
  std::string pathfile;
  std::string type;
  std::string linetype;
  std::vector<LimitProperty> other;
};

struct Node {
  std::string id;
  std::string name;
  std::uint16_t num = 0;
  Point point;
  Point gpspoint;
  Quaternion orientation;
  Quaternion gpsorientation;
  PointLimit limit;
  std::vector<SelfDefine> other;
};

struct Edge {
  std::string id;
  std::string name;
  std::uint16_t start_node_id = 0;
  std::uint16_t end_node_id = 0;
  std::string start_id;
  std::string end_id;
  double weight = 0;
  double roadwidth = 0;
  double radius = 0;
  std::int32_t type = 0;
  std::vector<Point> points;
  std::vector<Quaternion> orientations;
  std::vector<double> params;
  NavLimit limit;
};

struct Area {
  std::string id;
  std::string name;
  std::string category;
  double safety_distance = 0;
  double height = 0;
  std::uint16_t stage = 0;
  std::uint16_t type = 0;
  std::vector<Point> points;
  std::vector<Quaternion> orientations;
  std::vector<SelfDefine> other;
};

struct GeometryGraph {
  Header header;
  std::vector<Node> nodes;
  std::vector<Edge> edges;
  std::vector<Area> areas;
};

struct Curve {
  static constexpr std::int32_t NONE = 0;
  static constexpr std::int32_t POINTS = 1;
  static constexpr std::int32_t LINE = 2;
  static constexpr std::int32_t ARC = 3;
  std::int32_t type = 0;
  std::string id;
  std::vector<Point> points;
  std::vector<Quaternion> orientations;
  std::vector<double> curs;
  std::vector<double> vels;
  std::vector<std::uint8_t> llanenum;
  std::vector<std::uint8_t> rlanenum;
  std::vector<double> lanewidth;
  std::string name;
  float resolution = 0;
  Node startnode;
  Node endnode;
  std::vector<double> params;
  NavLimit limit;
};

struct RoutePath {
  Header header;
  Pose start;
  Pose goal;
  std::vector<Curve> curves;
};

struct RouteRequest {
  std::uint8_t plantype = 0;
  Pose start;
  Pose goal;
  std::vector<Pose> points;
  std::vector<std::string> id;
};

struct RouteResponse {
  RoutePath routepath;
  std::vector<std::string> id;
  std::vector<Pose> tsppath;
  std::vector<Pose> allpath;
};

struct TspRequest {
  std::uint8_t plantype = 0;
  std::vector<Pose> points;
  std::vector<std::string> id;
};

struct TspResponse {
  std::vector<std::string> id;
  std::vector<Pose> tsppath;
  std::vector<Pose> allpath;
};

}  // namespace gp_core
