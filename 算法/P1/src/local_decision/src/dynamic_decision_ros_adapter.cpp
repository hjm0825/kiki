#include "local_decision/dynamic_decision_ros_adapter.hpp"

#include <glog/logging.h>
#include <tf2/exceptions.h>

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iterator>
#include <limits>
#include <map>
#include <numeric>
#include <sstream>
#include <stdexcept>

// Marker构建使用的二维变换、包络及路径走廊计算。
namespace local_decision::visual_geometry {
namespace {
constexpr double kEps = 1e-9;
Point2 Add(Point2 a, Point2 b) { return {a.x + b.x, a.y + b.y}; }
Point2 Sub(Point2 a, Point2 b) { return {a.x - b.x, a.y - b.y}; }
Point2 Mul(Point2 p, double scale) { return {p.x * scale, p.y * scale}; }
double Cross(Point2 o, Point2 a, Point2 b) {
  return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
}
struct Segment {
  Point2 start, tangent;
  double begin, length;
};
std::vector<Segment> Segments(const std::vector<Point2>& path) {
  std::vector<Segment> result;
  double arc = 0.0;
  for (std::size_t i = 1; i < path.size(); ++i) {
    // 不跨无效点连接；重复点不做归一化。
    if (!Finite(path[i - 1]) || !Finite(path[i])) continue;
    const auto delta = Sub(path[i], path[i - 1]);
    const double length = std::hypot(delta.x, delta.y);
    if (length <= kEps || !std::isfinite(length)) continue;
    result.push_back({path[i - 1], Mul(delta, 1.0 / length), arc, length});
    arc += length;
  }
  return result;
}
}  // namespace
bool Finite(Point2 point) {
  return std::isfinite(point.x) && std::isfinite(point.y);
}
Point2 TransformPointToBase(Point2 p, const MapToBaseTransform2D& t) {
  const double c = std::cos(t.yaw), s = std::sin(t.yaw);
  return {c * p.x - s * p.y + t.tx, s * p.x + c * p.y + t.ty};
}
Polygon BuildRectangle(Point2 center, double yaw, double length, double width) {
  if (!Finite(center) || !std::isfinite(yaw) || !std::isfinite(length) ||
      !std::isfinite(width) || length <= 0 || width <= 0)
    return {};
  Polygon result;
  const MapToBaseTransform2D t{center.x, center.y, yaw};
  for (auto p : Polygon{{length / 2, width / 2},
                        {-length / 2, width / 2},
                        {-length / 2, -width / 2},
                        {length / 2, -width / 2}})
    result.push_back(TransformPointToBase(p, t));
  return result;
}
Polygon ConvexHull(Polygon points) {
  points.erase(std::remove_if(points.begin(), points.end(),
                              [](Point2 p) { return !Finite(p); }),
               points.end());
  std::sort(points.begin(), points.end(), [](Point2 a, Point2 b) {
    return a.x < b.x || (a.x == b.x && a.y < b.y);
  });
  points.erase(
      std::unique(points.begin(), points.end(),
                  [](Point2 a, Point2 b) { return a.x == b.x && a.y == b.y; }),
      points.end());
  if (points.size() < 3) return points;
  Polygon hull(2 * points.size());
  std::size_t n = 0;
  for (auto p : points) {
    while (n >= 2 && Cross(hull[n - 2], hull[n - 1], p) <= 0) --n;
    hull[n++] = p;
  }
  const auto lower = n;
  for (std::size_t i = points.size() - 1; i > 0; --i) {
    const auto p = points[i - 1];
    while (n > lower && Cross(hull[n - 2], hull[n - 1], p) <= 0) --n;
    hull[n++] = p;
  }
  hull.resize(n - 1);
  return hull;
}
std::vector<Polygon> BuildTargetSweep(
    const std::vector<dynamic_decision::PredictionDisplaySample>& samples,
    double length, double width) {
  std::vector<Polygon> result;
  Polygon previous;
  for (const auto& sample : samples) {
    auto current = BuildRectangle(sample.position, sample.yaw, length, width);
    if (current.empty()) {
      previous.clear();
      continue;
    }
    // 跳过相邻重复包络，减少重复填充和顶点。
    if (current.size() == previous.size() &&
        std::equal(current.begin(), current.end(), previous.begin(),
                   [](const Point2& a, const Point2& b) {
                     return std::hypot(a.x - b.x, a.y - b.y) <= 1e-9;
                   }))
      continue;
    auto combined = current;
    combined.insert(combined.end(), previous.begin(), previous.end());
    result.push_back(ConvexHull(std::move(combined)));
    previous = std::move(current);
  }
  return result;
}
std::vector<Polygon> BuildArcBand(const std::vector<Point2>& path,
                                  double begin_s, double end_s, double lower_l,
                                  double upper_l) {
  std::vector<Polygon> result;
  if (!std::isfinite(begin_s) || !std::isfinite(end_s) ||
      !std::isfinite(lower_l) || !std::isfinite(upper_l) || end_s <= begin_s ||
      upper_l <= lower_l)
    return result;
  const auto segments = Segments(path);
  for (std::size_t i = 0; i < segments.size(); ++i) {
    const auto& seg = segments[i];
    const double lo = std::max(begin_s, i == 0 ? begin_s : seg.begin);
    const double hi = std::min(
        end_s, i + 1 == segments.size() ? end_s : seg.begin + seg.length);
    if (hi <= lo) continue;
    const Point2 normal{-seg.tangent.y, seg.tangent.x};
    const auto a = Add(seg.start, Mul(seg.tangent, lo - seg.begin));
    const auto b = Add(seg.start, Mul(seg.tangent, hi - seg.begin));
    result.push_back(
        {Add(a, Mul(normal, lower_l)), Add(b, Mul(normal, lower_l)),
         Add(b, Mul(normal, upper_l)), Add(a, Mul(normal, upper_l))});
  }
  // 使用相邻矩形的局部凸包连接折线拐点。
  const auto count = result.size();
  for (std::size_t i = 1; i < count; ++i) {
    Polygon join{result[i - 1][1], result[i - 1][2], result[i][0],
                 result[i][3]};
    result.push_back(ConvexHull(std::move(join)));
  }
  return result;
}
double PathLength(const std::vector<Point2>& path) {
  const auto segments = Segments(path);
  return segments.empty() ? 0.0
                          : segments.back().begin + segments.back().length;
}
std::vector<Polygon> BuildPathCorridor(const std::vector<Point2>& path,
                                       double half_left, double half_right,
                                       double length) {
  if (length <= 0 || half_left <= 0 || half_right <= 0) return {};
  return BuildArcBand(path, -length / 2, PathLength(path) + length / 2,
                      -half_right, half_left);
}
Point2 PointAtArc(const std::vector<Point2>& path, double s) {
  const auto segments = Segments(path);
  if (segments.empty()) return {std::numeric_limits<double>::quiet_NaN(), 0.0};
  for (const auto& seg : segments)
    if (s <= seg.begin + seg.length)
      return Add(seg.start, Mul(seg.tangent, s - seg.begin));
  const auto& last = segments.back();
  return Add(last.start, Mul(last.tangent, s - last.begin));
}
std::vector<Point2> ThinPoints(const std::vector<Point2>& points,
                               std::size_t maximum) {
  if (points.size() <= maximum) return points;
  std::vector<Point2> result;
  if (maximum < 2) return result;
  for (std::size_t i = 0; i < maximum; ++i)
    result.push_back(points[i * (points.size() - 1) / (maximum - 1)]);
  return result;
}
}  // namespace local_decision::visual_geometry

namespace local_decision {
namespace {
using Marker = visualization_msgs::msg::Marker;
using Array = visualization_msgs::msg::MarkerArray;
using dynamic_decision::Point2;
namespace geom = visual_geometry;
struct Color {
  float r, g, b, a;
};
constexpr Color kBlue{0.1f, 0.5f, 1.0f, 1.0f}, kGrey{0.5f, 0.5f, 0.5f, 1.0f};
constexpr Color kWhite{0.9f, 0.9f, 0.9f, 1.0f};
// 物理显示保留感知有效尺寸；算法投影依据仍使用核心实际采用的used尺寸。
double DisplaySize(double reported, double computed) {
  return std::isfinite(reported) && reported > 0 ? reported : computed;
}
Color ActionColor(const dynamic_decision::ObstacleDecisionTrace& object) {
  if (object.evaluation == dynamic_decision::TraceEvaluation::SKIPPED)
    return kGrey;
  switch (object.action) {
    case dynamic_decision::Action::STOP:
      return {1, 0, 0, 1};
    case dynamic_decision::Action::FOLLOW:
      return {1, 1, 0, 1};
    case dynamic_decision::Action::OVERTAKE:
      return {0, 0, 0, 1};
    case dynamic_decision::Action::KEEP:
      return {0, 0.8f, 0, 1};
  }
  return kGrey;
}
std::string BehaviorName(const BehaviorDecision& behavior) {
  switch (behavior.behavior_type) {
    case BehaviorType::BEHAVIOR_KEEP_LANE:
      return "KEEP";
    case BehaviorType::BEHAVIOR_FOLLOW:
      return "FOLLOW";
    case BehaviorType::BEHAVIOR_STOP_WAIT:
      return "STOP";
    case BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE:
      return "OVERTAKE";
    default:
      return "UNKNOWN";
  }
}
// ID编码为十六进制namespace，并以出现序号区分重复ID。
std::string ObjectKey(const std::string& id, std::size_t occurrence) {
  std::ostringstream out;
  for (unsigned char c : id)
    out << std::hex << std::setw(2) << std::setfill('0')
        << static_cast<unsigned>(c);
  out << '_' << std::dec << occurrence;
  return out.str();
}
bool Visible(Point2 p) {
  return geom::Finite(p) && std::abs(p.x) < 1e6 && std::abs(p.y) < 1e6;
}
geometry_msgs::msg::Point RosPoint(Point2 p, double z) {
  geometry_msgs::msg::Point point;
  point.x = p.x;
  point.y = p.y;
  point.z = z;
  return point;
}
Marker Base(const std::string& ns, int type, const rclcpp::Time& time,
            const DynamicDecisionVisualizationConfig& cfg, Color color) {
  Marker m;
  m.header.frame_id = "base_link";
  m.header.stamp = time;
  m.ns = "dynamic_decision/" + ns;
  m.id = 0;
  m.type = type;
  m.action = Marker::ADD;
  m.pose.orientation.w = 1.0;
  m.frame_locked = false;
  m.lifetime = rclcpp::Duration::from_seconds(cfg.marker_lifetime);
  m.scale.x = cfg.line_width;
  m.scale.y = cfg.line_width;
  m.scale.z = cfg.line_width;
  m.color.r = color.r;
  m.color.g = color.g;
  m.color.b = color.b;
  m.color.a = color.a;
  return m;
}
struct Builder {
  const DynamicDecisionVisualizationConfig& cfg;
  const DisplayTransformResult& tf;
  rclcpp::Time time;
  Array array;
  std::size_t vertices = 0;
  bool truncated = false;
  bool Add(Marker marker) {
    if (vertices + marker.points.size() >
        static_cast<std::size_t>(cfg.max_total_vertices)) {
      truncated = true;
      return false;
    }
    vertices += marker.points.size();
    array.markers.push_back(std::move(marker));
    return true;
  }
  void Text(const std::string& ns, Point2 point, const std::string& value,
            Color color, bool base = false) {
    if (!base) point = geom::TransformPointToBase(point, tf.transform);
    if (!Visible(point)) return;
    auto m = Base(ns, Marker::TEXT_VIEW_FACING, time, cfg, color);
    m.pose.position = RosPoint(point, 0.3);
    m.scale.z = cfg.text_height;
    m.text = value;
    Add(std::move(m));
  }
  void Lines(const std::string& ns, const std::vector<Point2>& points,
             Color color, bool closed = false, bool dashed = false,
             double width = 1.0, double z = 0.05) {
    auto m = Base(ns, Marker::LINE_LIST, time, cfg, color);
    m.scale.x *= width;
    for (std::size_t i = 1; i < points.size() + (closed ? 1U : 0U); ++i) {
      const auto a = geom::TransformPointToBase(points[i - 1], tf.transform);
      const auto b =
          geom::TransformPointToBase(points[i % points.size()], tf.transform);
      if (!Visible(a) || !Visible(b)) continue;
      const double length = std::hypot(b.x - a.x, b.y - a.y);
      if (length < 1e-9) continue;
      // 按有限数量均匀生成虚线段。
      const int count = dashed
                            ? std::max(2, static_cast<int>(std::min(
                                              256.0, std::ceil(length / 0.15))))
                            : 1;
      for (int j = 0; j < count; j += (dashed ? 2 : 1)) {
        const double r0 = static_cast<double>(j) / count,
                     r1 = static_cast<double>(j + 1) / count;
        m.points.push_back(
            RosPoint({a.x + (b.x - a.x) * r0, a.y + (b.y - a.y) * r0}, z));
        m.points.push_back(
            RosPoint({a.x + (b.x - a.x) * r1, a.y + (b.y - a.y) * r1}, z));
      }
      if (m.points.size() > static_cast<std::size_t>(cfg.max_total_vertices)) {
        truncated = true;
        break;
      }
    }
    if (!m.points.empty()) Add(std::move(m));
  }
  void Polygons(const std::string& ns,
                const std::vector<geom::Polygon>& polygons, Color color) {
    auto fill = Base(ns + "/fill", Marker::TRIANGLE_LIST, time, cfg, color);
    fill.color.a = cfg.corridor_alpha;
    auto edges = Base(ns + "/boundary", Marker::LINE_LIST, time, cfg, color);
    for (const auto& polygon : polygons) {
      std::vector<geometry_msgs::msg::Point> points;
      for (auto point : polygon) {
        point = geom::TransformPointToBase(point, tf.transform);
        if (!Visible(point)) {
          points.clear();
          break;
        }
        points.push_back(RosPoint(point, 0.01));
      }
      if (points.size() < 3) continue;
      for (std::size_t i = 1; i + 1 < points.size(); ++i)
        fill.points.insert(fill.points.end(),
                           {points[0], points[i], points[i + 1]});
      for (std::size_t i = 0; i < points.size(); ++i) {
        auto a = points[i], b = points[(i + 1) % points.size()];
        a.z = b.z = 0.03;
        edges.points.insert(edges.points.end(), {a, b});
      }
      if (fill.points.size() + edges.points.size() >
          static_cast<std::size_t>(cfg.max_total_vertices)) {
        truncated = true;
        break;
      }
    }
    if (!edges.points.empty()) Add(std::move(edges));
    if (!fill.points.empty()) Add(std::move(fill));
  }
  void Points(const std::string& ns, const std::vector<Point2>& points,
              Color color) {
    auto m = Base(ns, Marker::POINTS, time, cfg, color);
    m.scale.x = m.scale.y = 0.08;
    for (auto point : points) {
      point = geom::TransformPointToBase(point, tf.transform);
      if (Visible(point)) m.points.push_back(RosPoint(point, 0.05));
    }
    if (!m.points.empty()) Add(std::move(m));
  }
  void Arrow(const std::string& ns, Point2 begin, Point2 end, Color color) {
    begin = geom::TransformPointToBase(begin, tf.transform);
    end = geom::TransformPointToBase(end, tf.transform);
    if (!Visible(begin) || !Visible(end) ||
        std::hypot(end.x - begin.x, end.y - begin.y) < 1e-9)
      return;
    auto m = Base(ns, Marker::ARROW, time, cfg, color);
    m.scale.x = 0.06;
    m.scale.y = 0.18;
    m.scale.z = 0.2;
    m.points = {RosPoint(begin, 0.06), RosPoint(end, 0.06)};
    Add(std::move(m));
  }
};
}  // namespace

std::vector<std::int64_t> MakeDisplayTransformQueryTimes(std::int64_t stamp,
                                                         double tolerance) {
  if (stamp <= 0 || !std::isfinite(tolerance) || tolerance < 0 || tolerance > 1)
    return {};
  std::vector<std::int64_t> times{stamp};
  const auto span = static_cast<std::int64_t>(std::llround(tolerance * 1e9));
  for (std::int64_t i = 1; i <= 5; ++i) {
    const auto offset = (span * i + 4) / 5;
    if (offset > 0 && stamp > offset && stamp - offset != times.back())
      times.push_back(stamp - offset);
  }
  return times;
}
DynamicDecisionVisualizer::DynamicDecisionVisualizer(
    rclcpp::Node& node, DynamicDecisionVisualizationConfig config, double rate)
    : node_(node), config_(std::move(config)) {
  if (!config_.enabled) return;
  // 校验显示参数范围，失败时记录参数名、实际值及合法范围。
  struct Rule {
    const char* name;
    double value, minimum, maximum;
    bool minimum_exclusive;
  };
  const Rule rules[] = {
      {"decision_rate", rate, 0.1, 1e6, false},
      {"publish_rate", config_.publish_rate, 0.1, 100, false},
      {"tf_time_tolerance", config_.tf_time_tolerance, 0, 1, false},
      {"marker_lifetime", config_.marker_lifetime, 0, 3600, true},
      {"line_width", config_.line_width, 0, 100, true},
      {"text_height", config_.text_height, 0, 100, true},
      {"corridor_alpha", config_.corridor_alpha, 0, 1, false},
      {"max_objects", static_cast<double>(config_.max_objects), 1, 20000,
       false},
      {"max_points_per_object",
       static_cast<double>(config_.max_points_per_object), 8, 4096, false},
      {"max_path_points", static_cast<double>(config_.max_path_points), 2,
       20000, false},
      {"max_total_vertices", static_cast<double>(config_.max_total_vertices),
       1000, 2000000, false},
  };
  for (const auto& rule : rules) {
    if (!std::isfinite(rule.value) ||
        (rule.minimum_exclusive ? rule.value <= rule.minimum
                                : rule.value < rule.minimum) ||
        rule.value > rule.maximum) {
      config_.enabled = false;
      LOG(WARNING) << "[动态绕障] [可视化] 参数非法："
                   << rule.name << '=' << rule.value << "，允许范围"
                   << (rule.minimum_exclusive ? "(" : "[")
                   << rule.minimum << ',' << rule.maximum
                   << "]；绘图已关闭，决策继续运行";
      return;
    }
  }
  if (config_.publish_rate > rate) {
    config_.publish_rate = rate;
    LOG(WARNING) << "[动态绕障] [可视化] 发布频率超过决策频率，已限制为"
                 << rate << "Hz";
  }
  config_.marker_lifetime =
      std::max(config_.marker_lifetime, 3.0 / config_.publish_rate);
  try {
    publisher_ = node_.create_publisher<Array>(
        config_.topic, rclcpp::QoS(1).reliable().durability_volatile());
    ResetTf();
  } catch (const std::exception& exception) {
    // 话题或TF初始化异常时关闭显示并记录原因。
    config_.enabled = false;
    publisher_.reset();
    listener_.reset();
    buffer_.reset();
    std::string error = exception.what();
    std::replace(error.begin(), error.end(), '\n', ' ');
    LOG(WARNING) << "[动态绕障] [可视化] 初始化失败，topic="
                 << config_.topic << "：" << error
                 << "；已关闭绘图，决策继续运行";
    return;
  }
  LOG(INFO) << "[动态绕障] [可视化] 已启用：topic=" << config_.topic
            << " frame=base_link rate=" << config_.publish_rate
            << "Hz，TF仅用于绘图";
}
void DynamicDecisionVisualizer::ResetTf() {
  listener_.reset();
  buffer_ = std::make_shared<tf2_ros::Buffer>(node_.get_clock());
  listener_ = std::make_shared<tf2_ros::TransformListener>(*buffer_);
}
bool DynamicDecisionVisualizer::ShouldCapture(
    std::chrono::steady_clock::time_point now) {
  if (!config_.enabled || !publisher_ ||
      publisher_->get_subscription_count() == 0)
    return false;
  if (last_capture_.time_since_epoch().count() != 0 &&
      std::chrono::duration<double>(now - last_capture_).count() <
          1.0 / config_.publish_rate)
    return false;
  last_capture_ = now;
  return true;
}
DisplayTransformResult DynamicDecisionVisualizer::LookupDisplayTransform(
    std::int64_t stamp) {
  DisplayTransformResult result;
  const auto times =
      MakeDisplayTransformQueryTimes(stamp, config_.tf_time_tolerance);
  if (times.empty() || !buffer_) {
    result.error = "可视化时间无效或TF缓冲未初始化";
    return result;
  }
  for (auto time : times) try {
      const auto tf = buffer_->lookupTransform(
          "base_link", "map",
          rclcpp::Time(time, node_.get_clock()->get_clock_type()),
          rclcpp::Duration::from_seconds(0));
      const auto& p = tf.transform.translation;
      const auto& q = tf.transform.rotation;
      const double norm =
          std::hypot(std::hypot(q.x, q.y), std::hypot(q.z, q.w));
      if (!std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(norm) ||
          norm <= 1e-9) {
        result.error = "TF平移或四元数无效";
        return result;
      }
      const double x = q.x / norm, y = q.y / norm, z = q.z / norm,
                   w = q.w / norm;
      result.transform = {
          p.x, p.y, std::atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))};
      result.query_stamp_ns = time;
      result.valid = true;
      return result;
    } catch (const tf2::TransformException& e) {
      if (result.error.empty()) result.error = e.what();
    }
  std::replace(result.error.begin(), result.error.end(), '\n', ' ');
  return result;
}

Array DynamicDecisionVisualizer::BuildMarkers(
    const DynamicDecisionVisualizationFrame& frame,
    const DisplayTransformResult& transform) const {
  if (!transform.valid || !frame.trace.valid || !frame.dynamic_output.valid ||
      !frame.behavior.decision_valid)
    throw std::invalid_argument("invalid visualization snapshot");
  Builder draw{config_, transform, rclcpp::Time(transform.query_stamp_ns),
               Array(), 0,         false};
  const auto& trace = frame.trace;
  const auto path = geom::ThinPoints(trace.path, config_.max_path_points);
  draw.Text("origin/label", {0, 0}, "BASE_LINK", {0, 1, 1, 1}, true);
  // 原点十字直接以 base 坐标填点；不受 map 平移影响。
  auto origin =
      Base("origin", Marker::LINE_LIST, draw.time, config_, {0, 1, 1, 1});
  origin.points = {RosPoint({-0.2, 0}, 0.05), RosPoint({0.2, 0}, 0.05),
                   RosPoint({0, -0.2}, 0.05), RosPoint({0, 0.2}, 0.05)};
  draw.Add(std::move(origin));
  double yaw = frame.raw.vehicle_state.yaw;
  const bool ego_heading_valid = std::isfinite(yaw);
  if (!ego_heading_valid) {
    const auto a = geom::PointAtArc(trace.path, trace.ego_s),
               b = geom::PointAtArc(trace.path, trace.ego_s + 0.1);
    yaw = std::atan2(b.y - a.y, b.x - a.x);
  }
  draw.Lines("ego/body",
             geom::BuildRectangle(trace.ego_position, yaw, trace.ego_length,
                                  frame.raw.vehicle_state.vehicle_width),
             kBlue, true, !ego_heading_valid);
  draw.Arrow("ego/heading", trace.ego_position,
             {trace.ego_position.x + std::cos(yaw),
              trace.ego_position.y + std::sin(yaw)},
             kBlue);
  draw.Text("ego/label", trace.ego_position,
            "EGO L=" + std::to_string(trace.ego_length) +
                " W=" + std::to_string(frame.raw.vehicle_state.vehicle_width) +
                (ego_heading_valid ? "" : " HEADING_UNKNOWN"),
            kBlue);
  // 优先绘制目标框及判定依据，再分配走廊填充预算。
  std::vector<std::size_t> occurrences(trace.objects.size());
  std::map<std::string, std::size_t> occurrence_count;
  for (std::size_t i = 0; i < trace.objects.size(); ++i)
    occurrences[i] = occurrence_count[trace.objects[i].id]++;
  std::vector<std::size_t> order;
  for (std::size_t i = 0; i < trace.objects.size(); ++i)
    if (trace.objects[i].detail_available) order.push_back(i);
  const auto rank = [](const dynamic_decision::ObstacleDecisionTrace& o) {
    if (o.selected) return -1;
    if (o.evaluation == dynamic_decision::TraceEvaluation::SKIPPED) return 4;
    switch (o.action) {
      case dynamic_decision::Action::STOP:
        return 0;
      case dynamic_decision::Action::FOLLOW:
        return 1;
      case dynamic_decision::Action::OVERTAKE:
        return 2;
      case dynamic_decision::Action::KEEP:
        return 3;
    }
    return 4;
  };
  std::stable_sort(order.begin(), order.end(), [&](auto a, auto b) {
    return rank(trace.objects[a]) < rank(trace.objects[b]);
  });
  // basis绘制行为判定依据，collision绘制首次冲突采样。
  const auto basis = [&](const std::string& ns,
                         const dynamic_decision::ObstacleDecisionTrace& o,
                         bool collision, Color color) {
    const double es = collision ? o.collision_ego_s : o.basis_ego_s;
    const double ts = collision ? o.collision_target_s : o.basis_target_s;
    const double lateral = collision ? o.collision_lateral : o.basis_lateral;
    const auto ego_band = geom::BuildArcBand(
        trace.path, es - trace.ego_length / 2, es + trace.ego_length / 2,
        -trace.half_right, trace.half_left);
    const auto target_band = geom::BuildArcBand(
        trace.path, ts - o.used_length / 2, ts + o.used_length / 2,
        lateral - o.used_width / 2, lateral + o.used_width / 2);
    for (std::size_t k = 0; k < ego_band.size(); ++k)
      draw.Lines(ns + "/ego_" + std::to_string(k), ego_band[k], kBlue, true,
                 true, 1, 0.07);
    for (std::size_t k = 0; k < target_band.size(); ++k)
      draw.Lines(ns + "/target_" + std::to_string(k), target_band[k], color,
                 true, true, o.selected ? 2 : 1, 0.07);
    const auto ep = collision ? o.collision_ego_position : o.basis_ego_position;
    const auto tp =
        collision ? o.collision_target_position : o.basis_target_position;
    draw.Lines(ns + "/link", {ep, tp}, kWhite, false, true, 1, 0.08);
    std::ostringstream text;
    text << std::fixed << std::setprecision(2)
         << (collision ? "COLLISION" : "BASIS")
         << " t=" << (collision ? o.first_collision_tau : o.basis_tau)
         << " gap=" << o.basis_gap;
    draw.Text(ns + "/label", tp, text.str(), color);
  };
  for (auto index : order) {
    const auto& o = trace.objects[index];
    const auto color = ActionColor(o);
    const std::string ns = "target/" + ObjectKey(o.id, occurrences[index]);
    const bool heading =
        !o.display_samples.empty() && o.display_samples.front().heading_valid;
    const double object_yaw =
        o.display_samples.empty()
            ? std::atan2(o.basis_tangent.y, o.basis_tangent.x)
            : o.display_samples.front().yaw;
    const double display_length = DisplaySize(o.raw_length, o.used_length);
    const double display_width = DisplaySize(o.raw_width, o.used_width);
    const auto box = geom::BuildRectangle(o.observed_position, object_yaw,
                                          display_length, display_width);
    if (o.action == dynamic_decision::Action::OVERTAKE)
      draw.Lines(ns + "/contrast", box, kWhite, true, !heading,
                 o.selected ? 3 : 2);
    draw.Lines(ns + "/body", box, color, true, !heading, o.selected ? 2 : 1);
    if (o.geometry_adjusted)
      draw.Lines(ns + "/fallback", box, kGrey, true, true, 3);
    std::ostringstream label;
    label << std::fixed << std::setprecision(2) << "ID=" << o.id << ' '
          << (o.evaluation == dynamic_decision::TraceEvaluation::SKIPPED
                  ? "UNKNOWN"
                  : dynamic_decision::actionName(o.action))
          << " L/W=" << display_length << '/' << display_width << '\n'
          << o.reason;
    if (o.geometry_adjusted) {
      const bool reported_valid = std::isfinite(o.raw_length) &&
                                  o.raw_length > 0 &&
                                  std::isfinite(o.raw_width) && o.raw_width > 0;
      label << (reported_valid ? "\nSIZE_ADJUSTED" : "\nFALLBACK")
            << " raw=" << o.raw_length << '/' << o.raw_width
            << " calc=" << o.used_length << '/' << o.used_width;
    }
    if (!heading) label << "\nHEADING_UNKNOWN PROJECTION_BOX";
    if (o.evaluation == dynamic_decision::TraceEvaluation::DEGRADED_EVALUATED)
      label << "\nDEGRADED clean/rejected=" << o.clean_prediction_count << '/'
            << o.rejected_points;
    if (o.selected && Visible(o.observed_position)) {
      auto selected_position =
          geom::TransformPointToBase(o.observed_position, transform.transform);
      selected_position.y += 0.7;
      draw.Text(ns + "/selected_label", selected_position, "SELECTED", kWhite,
                true);
    }
    if (Visible(o.observed_position))
      draw.Text(ns + "/label", o.observed_position, label.str(), color);
    else
      draw.Text(ns + "/label", {2.0, -2.0 - 0.4 * index}, label.str(), kGrey,
                true);
    if (o.basis_valid) basis(ns + "/basis", o, false, color);
    if (o.has_collision) basis(ns + "/collision", o, true, color);
    draw.Points(ns + "/observed", {o.observed_position}, kGrey);
    if (o.evaluation != dynamic_decision::TraceEvaluation::SKIPPED)
      draw.Points(ns + "/t0", {o.algorithm_t0_position}, color);
  }
  draw.Lines("ego/path", path, kBlue, false, false, 1, 0.03);
  draw.Polygons("ego/corridor",
                geom::BuildPathCorridor(path, trace.half_left, trace.half_right,
                                        trace.ego_length),
                kBlue);
  const double end =
      trace.ego_s + trace.prediction_speed * trace.effective_last_sample_time;
  draw.Polygons(
      "ego/evaluated",
      geom::BuildArcBand(trace.path, trace.ego_s - trace.ego_length / 2,
                         end + trace.ego_length / 2, -trace.half_right,
                         trace.half_left),
      kBlue);
  draw.Arrow("ego/movement", geom::PointAtArc(trace.path, trace.ego_s),
             geom::PointAtArc(trace.path, trace.ego_s + 1), kBlue);
  // 按感知、外推、冻结阶段绘制核心提供的预测采样。
  for (auto index : order) {
    const auto& o = trace.objects[index];
    const auto color = ActionColor(o);
    const auto ns = "target/" + ObjectKey(o.id, occurrences[index]);
    std::vector<Point2> raw_points;
    if (o.source_index < frame.raw.perception.objects.size())
      for (const auto& p :
           frame.raw.perception.objects[o.source_index].predicted_trajectory)
        raw_points.push_back({p.x, p.y});
    draw.Points(ns + "/raw_points",
                geom::ThinPoints(raw_points, config_.max_points_per_object),
                kGrey);
    std::vector<Point2> prediction, extrapolation;
    for (const auto& p : o.display_samples) {
      if (p.phase == dynamic_decision::PredictionDisplayPhase::PERCEPTION)
        prediction.push_back(p.position);
      else {
        if (extrapolation.empty() && !prediction.empty())
          extrapolation.push_back(prediction.back());
        extrapolation.push_back(p.position);
      }
    }
    if (o.action == dynamic_decision::Action::OVERTAKE) {
      draw.Lines(ns + "/prediction_contrast", prediction, kWhite, false, false,
                 2);
      draw.Lines(ns + "/extrapolation_contrast", extrapolation, kWhite, false,
                 true, 2);
    }
    draw.Lines(ns + "/prediction", prediction, color);
    draw.Lines(ns + "/extrapolation", extrapolation, color, false, true);
    if (!o.display_samples.empty() &&
        o.display_samples.back().phase ==
            dynamic_decision::PredictionDisplayPhase::HELD) {
      const auto p = o.display_samples.back().position;
      geom::Polygon circle;
      for (int k = 0; k < 24; ++k)
        circle.push_back({p.x + 0.2 * std::cos(k * 6.283185307 / 24),
                          p.y + 0.2 * std::sin(k * 6.283185307 / 24)});
      draw.Lines(ns + "/held", circle, color, true);
      draw.Text(ns + "/held_label", p, "HOLD", color);
    }
    draw.Polygons(
        ns + "/corridor",
        geom::BuildTargetSweep(o.display_samples,
                               DisplaySize(o.raw_length, o.used_length),
                               DisplaySize(o.raw_width, o.used_width)),
        color);
  }
  std::size_t degraded = 0, skipped = 0;
  for (const auto& o : trace.objects) {
    degraded +=
        o.evaluation == dynamic_decision::TraceEvaluation::DEGRADED_EVALUATED;
    skipped += o.evaluation == dynamic_decision::TraceEvaluation::SKIPPED;
  }
  std::ostringstream status;
  status << std::fixed << std::setprecision(3)
         << "FORCE_ALL_SCENES=" << config_.force_all_scenes
         << " " << config_.test_label << "\n"
         << "FINAL=" << BehaviorName(frame.behavior) << " DYNAMIC="
         << dynamic_decision::actionName(frame.dynamic_output.action)
         << " seq=" << frame.decision_sequence << "\n"
         << frame.behavior.decision_reason
         << "\nSELECTED=" << frame.dynamic_output.target_id
         << "\ntrajectory=" << frame.raw.trajectory.stamp_ns
         << " perception=" << frame.raw.perception.stamp_ns
         << "\nreceive_age ego/path/perception="
         << frame.raw.vehicle_state_age_s << '/' << frame.raw.trajectory_age_s
         << '/' << frame.raw.perception_age_s << "\nTF offset="
         << (transform.query_stamp_ns - frame.snapshot_stamp_ns) / 1e6 << " ms"
         << " shown=" << order.size() << '/' << trace.objects.size()
         << " DEGRADED=" << degraded << " SKIPPED=" << skipped
         << " OBJECTS=" << frame.raw.perception.objects.size()
         << " GEOMETRY_FALLBACK=" << std::count_if(trace.objects.begin(), trace.objects.end(),
              [](const auto& o) { return o.geometry_adjusted; });
  if (frame.behavior.decision_reason.rfind("local_stop_preserved:", 0) == 0)
    status << "\nLOCAL_STOP_PRESERVED";
  if (draw.truncated || trace.details_truncated ||
      path.size() < trace.path.size())
    status << "\nTRUNCATED";
  draw.Text("status", {1.0, -3.0}, status.str(), kWhite, true);
  draw.Text("legend", {1.0, 3.0},
            "STOP=red KEEP=green OVERTAKE=black FOLLOW=yellow "
            "UNKNOWN=grey\nSolid=perception Dashed=extrapolation/basis; sweep "
            "overlap alone is not collision",
            kWhite, true);
  return std::move(draw.array);
}

Array DynamicDecisionVisualizer::PreparePublication(Array markers) {
  std::set<std::pair<std::string, int>> current;
  for (const auto& m : markers.markers)
    if (m.action == Marker::ADD) current.emplace(m.ns, m.id);
  Array result;
  for (const auto& id : previous_ids_)
    if (current.count(id) == 0) {
      Marker m;
      m.header.frame_id = "base_link";
      m.header.stamp = node_.now();
      m.ns = id.first;
      m.id = id.second;
      m.action = Marker::DELETE;
      result.markers.push_back(m);
    }
  result.markers.insert(result.markers.end(),
                        std::make_move_iterator(markers.markers.begin()),
                        std::make_move_iterator(markers.markers.end()));
  previous_ids_ = std::move(current);
  return result;
}
void DynamicDecisionVisualizer::Publish(
    const DynamicDecisionVisualizationFrame& frame) noexcept {
  if (!publisher_) return;
  try {
    if (last_snapshot_ns_ > 0 && frame.snapshot_stamp_ns < last_snapshot_ns_) {
      last_snapshot_ns_ = frame.snapshot_stamp_ns;
      ResetTf();
      PublishFailure(frame.decision_sequence, "clock_jump");
      return;
    }
    last_snapshot_ns_ = frame.snapshot_stamp_ns;
    if (!frame.trace.valid || !frame.dynamic_output.valid ||
        !frame.behavior.decision_valid) {
      std::ostringstream reason;
      reason << (frame.trace.failure_reason.empty() ? frame.dynamic_output.reason
                                                   : frame.trace.failure_reason)
             << " raw_valid=" << frame.dynamic_output.valid
             << " DYNAMIC=" << dynamic_decision::actionName(frame.dynamic_output.action)
             << " FINAL=" << BehaviorName(frame.behavior)
             << " final_reason=" << frame.behavior.decision_reason
             << " OBJECTS=" << frame.raw.perception.objects.size()
             << " RECEIVED ego/path/perception=" << frame.raw.vehicle_state_received
             << '/' << frame.raw.trajectory_received << '/' << frame.raw.perception_received;
      PublishFailure(frame.decision_sequence, reason.str());
      return;
    }
    const auto transform = LookupDisplayTransform(frame.snapshot_stamp_ns);
    if (!transform.valid) {
      PublishFailure(frame.decision_sequence, "TF不可用：" + transform.error);
      return;
    }
    auto markers = BuildMarkers(frame, transform);
    const bool truncated = std::any_of(
        markers.markers.begin(), markers.markers.end(), [](const Marker& m) {
          return m.ns == "dynamic_decision/status" &&
                 m.text.find("TRUNCATED") != std::string::npos;
        });
    if (truncated)
      LOG(WARNING) << "[动态绕障] [可视化] 绘图预算已截断，详情见状态数量；算法输入未截断"
                   << " 序号=" << frame.decision_sequence;
    publisher_->publish(PreparePublication(std::move(markers)));
    last_failure_reason_.clear();
  } catch (const std::exception& e) {
    PublishFailure(frame.decision_sequence,
                   std::string("绘图异常：") + e.what());
  }
}
void DynamicDecisionVisualizer::PublishFailure(
    std::uint64_t sequence, const std::string& reason) noexcept {
  if (!publisher_) return;
  try {
    const auto now = std::chrono::steady_clock::now();
    if (reason == last_failure_reason_ &&
        std::chrono::duration<double>(now - last_failure_time_).count() <
            1.0 / config_.publish_rate)
      return;
    last_failure_reason_ = reason;
    last_failure_time_ = now;
    Array array;
    auto m =
        Base("status", Marker::TEXT_VIEW_FACING, node_.now(), config_, kGrey);
    m.pose.position = RosPoint({1, -2}, 0.3);
    m.scale.z = config_.text_height;
    m.text = "VISUALIZATION INVALID seq=" + std::to_string(sequence) +
        " FORCE_ALL_SCENES=" + std::to_string(config_.force_all_scenes) +
        " " + config_.test_label + "\n";
    const bool ascii = std::all_of(reason.begin(), reason.end(),
                                   [](unsigned char c) { return c < 128; });
    m.text += ascii ? reason : "TF_OR_INPUT_FAILURE: see tagged log";
    array.markers.push_back(m);
    publisher_->publish(PreparePublication(std::move(array)));
    LOG(WARNING) << "[动态绕障] [可视化] 本帧已清理：" << reason
                 << "；决策输出不受绘图影响 序号=" << sequence;
  } catch (const std::exception& e) {
    LOG(WARNING) << "[动态绕障] [可视化] 失败提示发布异常：" << e.what()
                 << " 序号=" << sequence;
  }
}
}  // namespace local_decision

namespace local_decision {
namespace {
// 将合法源时间戳转换为纳秒；格式无效时返回0。
std::uint64_t SourceStampNs(const builtin_interfaces::msg::Time& stamp) {
  if (stamp.sec < 0 || stamp.nanosec >= 1000000000U) return 0;
  return static_cast<std::uint64_t>(stamp.sec) * 1000000000ULL + stamp.nanosec;
}
bool InputFresh(bool received, const rclcpp::Time& received_at,
                const rclcpp::Time& now, double timeout) {
  if (!received || received_at.nanoseconds() == 0 ||
      received_at.get_clock_type() != now.get_clock_type())
    return false;
  const double age = (now - received_at).seconds();
  return age >= 0 && (timeout <= 0 || age <= timeout);
}
}  // namespace

DynamicDecisionRosAdapter::DynamicDecisionRosAdapter(
    rclcpp::Node& node, DynamicDecisionInterfaceConfig config,
    DynamicDecisionVisualizationConfig visual_config, double decision_rate)
    : node_(node),
      interface_(std::move(config)),
      visual_config_(std::move(visual_config)),
      decision_rate_(decision_rate),
      vehicle_received_at_(0, 0, node.get_clock()->get_clock_type()),
      trajectory_received_at_(0, 0, node.get_clock()->get_clock_type()),
      perception_received_at_(0, 0, node.get_clock()->get_clock_type()) {}

bool DynamicDecisionRosAdapter::InitializeInputs() {
  std::lock_guard<std::mutex> lock(execution_mutex_);
  if (inputs_initialized_) return true;
  if (!interface_.config().enabled) return false;
  try {
    // 创建更新规划/感知缓存的订阅。
    trajectory_sub_ =
        node_.create_subscription<ld_planning_msgs::msg::TrajectoryInfos>(
            interface_.config().trajectory_topic,
            rclcpp::QoS(rclcpp::KeepLast(10)).reliable(),
            [this](ld_planning_msgs::msg::TrajectoryInfos::ConstSharedPtr msg) {
              OnDynamicTrajectory(msg);
            });
    perception_sub_ = node_.create_subscription<
        perception_fuse_msgs::msg::DetectedObjectArray>(
        interface_.config().perception_topic, rclcpp::SensorDataQoS(),
        [this](perception_fuse_msgs::msg::DetectedObjectArray::ConstSharedPtr
                   msg) { OnDynamicPerception(msg); });
    visualizer_ = std::make_unique<DynamicDecisionVisualizer>(
        node_, visual_config_, decision_rate_);
    inputs_initialized_ = true;
    return true;
  } catch (const std::exception& e) {
    trajectory_sub_.reset();
    perception_sub_.reset();
    visualizer_.reset();
    LOG(WARNING) << "[动态绕障] [输入初始化失败] " << e.what();
    return false;
  }
}

void DynamicDecisionRosAdapter::UpdateVehicleState(
    const VehicleState& state, const rclcpp::Time& received_at) {
  std::lock_guard<std::mutex> lock(input_mutex_);
  cached_.vehicle_state = state;
  cached_.vehicle_state_received = true;
  vehicle_received_at_ = received_at;
}

void DynamicDecisionRosAdapter::OnDynamicTrajectory(
    const ld_planning_msgs::msg::TrajectoryInfos::ConstSharedPtr msg) {
  if (!msg) return;
  DynamicDecisionTrajectoryInput converted;
  converted.stamp_ns = SourceStampNs(msg->header.stamp);
  converted.frame_id = msg->header.frame_id;
  if (msg->run_direction_type.type ==
      ld_planning_msgs::msg::RunDirectionType::FORWARD)
    converted.run_direction = dynamic_decision::RunDirection::FORWARD;
  else if (msg->run_direction_type.type ==
           ld_planning_msgs::msg::RunDirectionType::REVERSE)
    converted.run_direction = dynamic_decision::RunDirection::REVERSE;
  converted.points.reserve(msg->trajectory.points.size());
  for (const auto& source : msg->trajectory.points) {
    converted.points.push_back({source.pose.position.x, source.pose.position.y,
                                source.longitudinal_velocity_mps});
  }
  std::lock_guard<std::mutex> lock(input_mutex_);
  cached_.trajectory = std::move(converted);
  cached_.trajectory_received = true;
  trajectory_received_at_ = node_.now();
}

void DynamicDecisionRosAdapter::OnDynamicPerception(
    const perception_fuse_msgs::msg::DetectedObjectArray::ConstSharedPtr msg) {
  if (!msg) return;
  DynamicDecisionPerceptionInput converted;
  converted.stamp_ns = SourceStampNs(msg->header.stamp);
  converted.frame_id = msg->header.frame_id;
  converted.objects.reserve(msg->objects.size());
  for (const auto& source : msg->objects) {
    DynamicDecisionObjectInput object;
    object.id = std::to_string(source.id);
    object.x = source.pose.position.x;
    object.y = source.pose.position.y;
    // map坐标、3D物理尺寸；不提取感知速度方向、heading或2D像素尺寸。
    object.length = source.dimensions.x;
    object.width = source.dimensions.y;
    object.predicted_trajectory.reserve(source.predicted_trajectory.size());
    for (const auto& point : source.predicted_trajectory)
      object.predicted_trajectory.push_back({point.point.x, point.point.y});
    converted.objects.push_back(std::move(object));
  }
  std::lock_guard<std::mutex> lock(input_mutex_);
  cached_.perception = std::move(converted);
  cached_.perception_received = true;
  perception_received_at_ = node_.now();
}

DynamicDecisionRawInput DynamicDecisionRosAdapter::BuildSnapshot(
    std::int64_t* snapshot_stamp_ns) const {
  std::lock_guard<std::mutex> lock(input_mutex_);
  const auto now = node_.now();
  if (snapshot_stamp_ns) *snapshot_stamp_ns = now.nanoseconds();
  auto raw = cached_;
  const auto age = [&now](bool received, const rclcpp::Time& time) {
    return received && time.get_clock_type() == now.get_clock_type()
               ? (now - time).seconds()
               : -1.0;
  };
  raw.vehicle_state_age_s =
      age(raw.vehicle_state_received, vehicle_received_at_);
  raw.trajectory_age_s = age(raw.trajectory_received, trajectory_received_at_);
  raw.perception_age_s = age(raw.perception_received, perception_received_at_);
  const auto& config = interface_.config();
  raw.vehicle_state_fresh =
      InputFresh(raw.vehicle_state_received, vehicle_received_at_, now,
                 config.vehicle_state_timeout);
  raw.trajectory.fresh =
      InputFresh(raw.trajectory_received, trajectory_received_at_, now,
                 config.trajectory_timeout);
  raw.perception.fresh =
      InputFresh(raw.perception_received, perception_received_at_, now,
                 config.perception_timeout);
  return raw;
}

bool DynamicDecisionRosAdapter::Run(
    std::uint64_t sequence, const BehaviorDecision& baseline,
    BehaviorDecision* candidate,
    dynamic_decision::DynamicDecisionOutput* output, std::string* error) {
  std::lock_guard<std::mutex> lock(execution_mutex_);
  // 复制基础行为，保存行为映射前的停车约束。
  const auto local_baseline = baseline;
  if (candidate) *candidate = local_baseline;
  pending_visual_.reset();
  std::int64_t stamp = 0;
  auto raw = BuildSnapshot(&stamp);
  std::size_t predictions = 0, geometry_fallback = 0;
  for (const auto& object : raw.perception.objects) {
    predictions += object.predicted_trajectory.size();
    geometry_fallback += !std::isfinite(object.length) || object.length <= 0.0 ||
                         !std::isfinite(object.width) || object.width <= 0.0;
  }
  LOG(INFO) << "[动态绕障] [输入快照] seq=" << sequence
            << " force_all_scenes=" << visual_config_.force_all_scenes
            << " received_ego=" << raw.vehicle_state_received
            << " received_trajectory=" << raw.trajectory_received
            << " received_perception=" << raw.perception_received
            << " age_ego=" << raw.vehicle_state_age_s
            << " age_trajectory=" << raw.trajectory_age_s
            << " age_perception=" << raw.perception_age_s
            << " objects=" << raw.perception.objects.size()
            << " prediction_points=" << predictions
            << " geometry_fallback=" << geometry_fallback;
  // 核心及接口层的所有日志统一写入节点已初始化的局部决策 glog。
  const auto log = [sequence](const std::string& line) {
    const bool warning = line.find("[输入校验失败]") != std::string::npos ||
                         line.find("[目标输入异常]") != std::string::npos ||
                         line.find("[输出失败]") != std::string::npos ||
                         line.find("[可视化]") != std::string::npos;
    if (warning)
      LOG(WARNING) << line << " 序号=" << sequence;
    else
      LOG(INFO) << line << " 序号=" << sequence;
  };
  if (visualizer_ &&
      visualizer_->ShouldCapture(std::chrono::steady_clock::now())) {
    try {
      pending_visual_ = std::make_unique<DynamicDecisionVisualizationFrame>();
      pending_visual_->trace.options.max_objects =
          visualizer_->config().max_objects;
      pending_visual_->trace.options.max_points_per_object =
          visualizer_->config().max_points_per_object;
    } catch (const std::exception& e) {
      pending_visual_.reset();
      LOG(WARNING) << "[动态绕障] [可视化] 快照分配失败，继续决策："
                   << e.what() << " 序号=" << sequence;
    }
  }
  const bool applied = interface_.Run(
      raw, sequence, candidate, output, error, nullptr, log, &local_baseline,
      pending_visual_ ? &pending_visual_->trace : nullptr);
  if (pending_visual_) {
    try {
      pending_visual_->snapshot_stamp_ns = stamp;
      pending_visual_->decision_sequence = sequence;
      pending_visual_->raw = std::move(raw);
      pending_visual_->baseline = local_baseline;
      if (candidate) pending_visual_->behavior = *candidate;
      if (output) pending_visual_->dynamic_output = *output;
    } catch (const std::exception& e) {
      pending_visual_.reset();
      LOG(WARNING) << "[动态绕障] [可视化] 快照组装失败：" << e.what()
                   << " 序号=" << sequence;
    }
  }
  // 返回候选行为映射状态。
  return applied;
}

void DynamicDecisionRosAdapter::PublishVisualization(
    const BehaviorDecision& final_behavior) {
  std::lock_guard<std::mutex> lock(execution_mutex_);
  if (!visualizer_ || !pending_visual_) return;
  auto frame = std::move(pending_visual_);
  try {
    frame->behavior = final_behavior;
    visualizer_->Publish(*frame);
  } catch (const std::exception& e) {
    LOG(WARNING) << "[动态绕障] [可视化] 最终行为快照失败：" << e.what()
                 << " 序号=" << frame->decision_sequence;
  }
}
}  // namespace local_decision
