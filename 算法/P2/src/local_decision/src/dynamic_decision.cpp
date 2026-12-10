#include "local_decision/dynamic_decision.hpp"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <limits>
#include <sstream>
#include <numeric>
#include <set>

namespace dynamic_decision {
namespace {

constexpr double kEps = 1e-9;
constexpr double kDedupDistance = 1e-9;   // 相邻点距 <= 此值视为重合，跳过
constexpr double kMinSegmentLen2 = 1e-12; // 线段长度平方 <= 此值没有方向，跳过
constexpr int kMaxHalfSamples = 2000;     // 保留的半窗采样上限。
constexpr double kGridCell = 2.0;               // 空间网格格边长 [m]
constexpr long long kMaxGridCells = 1LL << 18;  // 网格容量上限，超限时停用网格。
constexpr double kMaxGridDim = 1.0e7;           // 整数转换前的网格单边数量上限。
constexpr double kMaxPlanSpread = 1.0e6;        // 折线包围盒单边跨度上限 [m]。

constexpr double kDegToRad = 3.14159265358979323846 / 180.0;  // 角度阈值换算用

double clampDouble(double value, double lo, double hi) {
  return std::max(lo, std::min(hi, value));
}

// 检查投影有效性及路径首尾端点钳制。
bool projectionUsable(const Projection& p, const Polyline& plan) {
  if (!p.valid) return false;
  if (!p.clamped) return true;
  const int lastSegment = static_cast<int>(plan.segmentCount()) - 1;
  return !(p.segment == 0 || p.segment == lastSegment);
}

// 折线上弧长 s 处的点（在累加弧长表上线性插值），s 超出两端时钳到端点。
bool pointAtArcLength(const Polyline& plan, double s, Point2& out) {
  const std::vector<Point2>& pts = plan.points();
  const std::vector<double>& cum = plan.cumulativeS();
  if (pts.size() < 2 || cum.size() != pts.size()) return false;
  if (!std::isfinite(s)) return false;
  if (s <= 0.0) {
    out = pts.front();
    return true;
  }
  if (s >= cum.back()) {
    out = pts.back();
    return true;
  }
  std::size_t lo = 0;
  std::size_t hi = cum.size() - 1;
  while (hi - lo > 1) {
    const std::size_t mid = lo + (hi - lo) / 2;
    if (cum[mid] <= s) {
      lo = mid;
    } else {
      hi = mid;
    }
  }
  const double seg = cum[hi] - cum[lo];
  const double t = seg > kEps ? (s - cum[lo]) / seg : 0.0;
  out.x = pts[lo].x + t * (pts[hi].x - pts[lo].x);
  out.y = pts[lo].y + t * (pts[hi].y - pts[lo].y);
  return true;
}

// 取投影弧长两侧span范围内的弦向；弦长退化时返回线段方向。
bool planFrameAt(const Polyline& plan, const Projection& p, double span, Point2& tangent,
                 Point2& normal) {
  if (span > kEps && std::isfinite(p.s)) {
    Point2 a;
    Point2 b;
    if (pointAtArcLength(plan, p.s - span, a) && pointAtArcLength(plan, p.s + span, b)) {
      const double dx = b.x - a.x;
      const double dy = b.y - a.y;
      const double l2 = dx * dx + dy * dy;
      if (l2 > kMinSegmentLen2) {
        const double inv = 1.0 / std::sqrt(l2);
        tangent = Point2{dx * inv, dy * inv};
        normal = Point2{-dy * inv, dx * inv};   // rot90_CCW，与 build() 同一约定（左正）
        return true;
      }
    }
  }
  return plan.segmentFrame(p.segment, tangent, normal);
}


}  // namespace

Target makeTarget(const std::string& id, double x, double y, double vx, double vy,
                  double scaleX, double scaleY) {
  Target target;
  target.id = id;
  target.pos = Point2{x, y};
  target.vx = vx;
  target.vy = vy;
  target.length = scaleX > 0.0 ? scaleX : 2.0;
  target.width = scaleY > 0.0 ? scaleY : 1.0;
  return target;
}

double followDistance(double speed, const Config& config) {
  return clampDouble(speed * config.followRatio, config.followMin, config.followMax);
}

const char* actionName(Action action) {
  switch (action) {
    case Action::KEEP: return "KEEP";
    case Action::FOLLOW: return "FOLLOW";
    case Action::STOP: return "STOP";
    case Action::OVERTAKE: return "OVERTAKE";
  }
  return "KEEP";
}

bool Polyline::build(const std::vector<Point2>& raw) {
  points_.clear();
  cumS_.clear();
  dx_.clear();
  dy_.clear();
  len2_.clear();
  nx_.clear();
  ny_.clear();
  counter = Counter{};
  gridOk_ = false;
  gridHead_.clear();
  gridNodeSeg_.clear();
  gridNodeNext_.clear();

  for (const Point2& p : raw) {

    if (!std::isfinite(p.x) || !std::isfinite(p.y)) {
      points_.clear();
      return false;
    }
    if (!points_.empty()) {
      const Point2& last = points_.back();
      if (std::hypot(p.x - last.x, p.y - last.y) <= kDedupDistance) continue;
    }
    points_.push_back(p);
  }
  if (points_.size() < 2) {
    points_.clear();
    return false;
  }


  {
    double minX = points_[0].x;
    double maxX = minX;
    double minY = points_[0].y;
    double maxY = minY;
    for (const Point2& p : points_) {
      minX = std::min(minX, p.x);
      maxX = std::max(maxX, p.x);
      minY = std::min(minY, p.y);
      maxY = std::max(maxY, p.y);
    }
    if (!((maxX - minX) <= kMaxPlanSpread) || !((maxY - minY) <= kMaxPlanSpread)) {
      points_.clear();
      return false;
    }
  }
  // 按相邻路径点的实际距离累加弧长。
  const std::size_t n = points_.size();
  cumS_.assign(n, 0.0);
  for (std::size_t i = 1; i < n; ++i) {
    cumS_[i] = cumS_[i - 1] + std::hypot(points_[i].x - points_[i - 1].x,
                                         points_[i].y - points_[i - 1].y);
  }

  dx_.resize(n - 1);
  dy_.resize(n - 1);
  len2_.resize(n - 1);
  nx_.resize(n - 1);
  ny_.resize(n - 1);
  for (std::size_t i = 0; i + 1 < n; ++i) {
    dx_[i] = points_[i + 1].x - points_[i].x;
    dy_[i] = points_[i + 1].y - points_[i].y;
    len2_[i] = dx_[i] * dx_[i] + dy_[i] * dy_[i];
    if (!(len2_[i] > kMinSegmentLen2)) {
      nx_[i] = 0.0;
      ny_[i] = 0.0;
      continue;
    }
    const double inv = 1.0 / std::sqrt(len2_[i]);
    // 左向单位法向为(-tangent.y, tangent.x)。
    nx_[i] = -dy_[i] * inv;
    ny_[i] = dx_[i] * inv;
  }
  buildGrid();   // 网格不可用时，窗外检查触发全量搜索。
  return true;
}

Projection Polyline::scan(double x, double y, int lo, int hi) const {
  Projection p;

  if (!std::isfinite(x) || !std::isfinite(y)) return p;
  const int lastSegment = static_cast<int>(segmentCount()) - 1;
  if (lo < 0) lo = 0;
  if (hi > lastSegment) hi = lastSegment;

  double bestD2 = std::numeric_limits<double>::infinity();
  long long scanned = 0;
  for (int i = lo; i <= hi; ++i) {
    ++scanned;
    const double segmentLen2 = len2_[i];
    if (!(segmentLen2 > kMinSegmentLen2)) continue;   // 重合点线段没有方向
    const double ax = points_[i].x;
    const double ay = points_[i].y;
    const double tRaw = ((x - ax) * dx_[i] + (y - ay) * dy_[i]) / segmentLen2;
    const double tc = clampDouble(tRaw, 0.0, 1.0);
    const double qx = ax + tc * dx_[i];
    const double qy = ay + tc * dy_[i];
    const double d2 = (x - qx) * (x - qx) + (y - qy) * (y - qy);
    if (!(d2 < bestD2)) continue;   // 仅接受更小距离；相等时保留前段，NaN不更新结果。
    bestD2 = d2;
    p.clamped = (tRaw < 0.0 || tRaw > 1.0);
    p.s = cumS_[i] + tc * (cumS_[i + 1] - cumS_[i]);
    // 点在折线左侧时lateral>0。
    p.lateral = (x - qx) * nx_[i] + (y - qy) * ny_[i];
    p.segment = i;
    p.valid = true;
  }
  counter.scannedSegments += scanned;
  return p;
}

double Polyline::segmentDistance2(double x, double y, int segment) const {
  if (segment < 0 || segment >= static_cast<int>(segmentCount())) {
    return std::numeric_limits<double>::infinity();
  }
  const double l2 = len2_[segment];
  if (!(l2 > kMinSegmentLen2)) return std::numeric_limits<double>::infinity();
  const double ax = points_[segment].x;
  const double ay = points_[segment].y;
  const double t =
      clampDouble(((x - ax) * dx_[segment] + (y - ay) * dy_[segment]) / l2, 0.0, 1.0);
  const double qx = ax + t * dx_[segment];
  const double qy = ay + t * dy_[segment];
  return (x - qx) * (x - qx) + (y - qy) * (y - qy);
}

int Polyline::cellX(double x) const {
  return static_cast<int>(std::floor((x - gridMinX_) * gridInvCell_));
}

int Polyline::cellY(double y) const {
  return static_cast<int>(std::floor((y - gridMinY_) * gridInvCell_));
}

bool Polyline::buildGrid() {
  const std::size_t nseg = segmentCount();
  if (nseg == 0) return false;

  double minX = points_[0].x;
  double maxX = minX;
  double minY = points_[0].y;
  double maxY = minY;
  for (const Point2& pt : points_) {
    minX = std::min(minX, pt.x);
    maxX = std::max(maxX, pt.x);
    minY = std::min(minY, pt.y);
    maxY = std::max(maxY, pt.y);
  }

  gridMinX_ = minX - kGridCell;   // 各向外扩一格：查询点落在路径外侧时格子仍然存在
  gridMinY_ = minY - kGridCell;
  gridInvCell_ = 1.0 / kGridCell;
  const double wExact = (maxX - minX) * gridInvCell_ + 3.0;
  const double hExact = (maxY - minY) * gridInvCell_ + 3.0;
  if (!(wExact > 0.0) || !(hExact > 0.0)) return false;   // 非正数或NaN不满足有效网格条件。
  if (wExact >= kMaxGridDim || hExact >= kMaxGridDim) return false;
  gridW_ = static_cast<int>(wExact);
  gridH_ = static_cast<int>(hExact);
  if (gridW_ <= 0 || gridH_ <= 0) return false;
  if (static_cast<long long>(gridW_) * gridH_ > kMaxGridCells) return false;

  gridHead_.assign(static_cast<std::size_t>(gridW_) * gridH_, -1);
  for (std::size_t i = 0; i < nseg; ++i) {
    if (!(len2_[i] > kMinSegmentLen2)) continue;   // 退化段不参与（与 scan 的口径一致）
    const double ax = points_[i].x;
    const double ay = points_[i].y;
    const double bx = points_[i + 1].x;
    const double by = points_[i + 1].y;
    const int x0 = std::max(cellX(std::min(ax, bx)), 0);
    const int x1 = std::min(cellX(std::max(ax, bx)), gridW_ - 1);
    const int y0 = std::max(cellY(std::min(ay, by)), 0);
    const int y1 = std::min(cellY(std::max(ay, by)), gridH_ - 1);
    for (int cy = y0; cy <= y1; ++cy) {
      for (int cx = x0; cx <= x1; ++cx) {
        const std::size_t c = static_cast<std::size_t>(cy) * gridW_ + cx;
        gridNodeSeg_.push_back(static_cast<int>(i));
        gridNodeNext_.push_back(gridHead_[c]);
        gridHead_[c] = static_cast<int>(gridNodeSeg_.size()) - 1;
      }
    }
  }
  gridOk_ = true;
  return true;
}

bool Polyline::outsideCloser(double x, double y, double bestD2, int lo, int hi) const {
  if (!gridOk_) return true;             // 无网格时触发全量搜索。
  if (!(bestD2 > 0.0)) return true;      // 距离为零或无效时触发全量搜索。
  const double r = std::sqrt(bestD2);
  // 候选网格范围限幅后转换为整数，只遍历已建网格中的单元。
  const double gxLo = gridMinX_;
  const double gxHi = gridMinX_ + kGridCell * static_cast<double>(gridW_);
  const double gyLo = gridMinY_;
  const double gyHi = gridMinY_ + kGridCell * static_cast<double>(gridH_);
  const int x0 = std::max(cellX(clampDouble(x - r, gxLo, gxHi)) - 1, 0);
  const int x1 = std::min(cellX(clampDouble(x + r, gxLo, gxHi)) + 1, gridW_ - 1);
  const int y0 = std::max(cellY(clampDouble(y - r, gyLo, gyHi)) - 1, 0);
  const int y1 = std::min(cellY(clampDouble(y + r, gyLo, gyHi)) + 1, gridH_ - 1);
  for (int cy = y0; cy <= y1; ++cy) {
    if (cy < 0 || cy >= gridH_) continue;
    for (int cx = x0; cx <= x1; ++cx) {
      if (cx < 0 || cx >= gridW_) continue;
      for (int node = gridHead_[static_cast<std::size_t>(cy) * gridW_ + cx]; node >= 0;
           node = gridNodeNext_[static_cast<std::size_t>(node)]) {
        const int s = gridNodeSeg_[static_cast<std::size_t>(node)];
        if (s >= lo && s <= hi) continue;   // 跳过已搜索的窗口线段。
        ++counter.outsideChecks;
        if (segmentDistance2(x, y, s) < bestD2) return true;
      }
    }
  }
  return false;
}

bool Polyline::inBandWithinArc(double x, double y, double halfLeft, double halfRight, double sEgo,
                               double halfSum, int egoSegment, double& sHit) const {
  const int last = static_cast<int>(segmentCount()) - 1;
  if (last < 0) return false;
  if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(sEgo) ||
      !std::isfinite(halfSum)) {
    return false;   // 非有限距离不作为有效命中。
  }
  const double sLo = sEgo - halfSum;
  const double sHi = sEgo + halfSum;
  int lo = std::min(std::max(egoSegment, 0), last);
  int hi = lo;
  while (lo > 0 && cumS_[lo + 1] >= sLo) --lo;
  while (hi < last && cumS_[hi] <= sHi) ++hi;
  lo = std::max(lo - 1, 0);              // 弧长邻域向两端各扩展一段。
  hi = std::min(hi + 1, last);
  double bestD2 = std::numeric_limits<double>::infinity();
  bool found = false;
  for (int i = lo; i <= hi; ++i) {
    ++counter.arcChecks;
    const double l2 = len2_[i];
    if (!(l2 > kMinSegmentLen2)) continue;   // 退化段：与 scan() 同口径
    const double tRaw = ((x - points_[i].x) * dx_[i] + (y - points_[i].y) * dy_[i]) / l2;
    // 邻域命中仅接受线段内垂足；端点钳制不计入命中。
    if (tRaw < 0.0 || tRaw > 1.0) continue;
    const double qx = points_[i].x + tRaw * dx_[i];
    const double qy = points_[i].y + tRaw * dy_[i];
    const double lateral = (x - qx) * nx_[i] + (y - qy) * ny_[i];   // 符号沿用 scan() 那一处定义
    const bool inBand = (lateral >= 0.0) ? (lateral <= halfLeft) : (-lateral <= halfRight);
    if (!inBand) continue;
    const double s = cumS_[i] + tRaw * (cumS_[i + 1] - cumS_[i]);
    if (std::abs(s - sEgo) > halfSum) continue;
    const double d2 = (x - qx) * (x - qx) + (y - qy) * (y - qy);
    if (!(d2 < bestD2)) continue;          // 保留邻域内距离最小的有效命中。
    bestD2 = d2;
    sHit = s;
    found = true;
  }
  return found;
}

bool Polyline::segmentFrame(int segment, Point2& tangent, Point2& normal) const {
  if (segment < 0 || segment >= static_cast<int>(segmentCount())) return false;
  if (!(len2_[segment] > kMinSegmentLen2)) return false;
  // 从预计算左向法向旋转得到单位切向。
  normal = Point2{nx_[segment], ny_[segment]};
  tangent = Point2{ny_[segment], -nx_[segment]};
  return true;
}

// 搜索二维点到规划折线的最近投影。
Projection Polyline::project(double x, double y, int seedSegment) const {
  const int lastSegment = static_cast<int>(segmentCount()) - 1;
  if (lastSegment < 0) return Projection{};
  const int half = windowSegments;
  if (half <= 0 || seedSegment < 0) return scan(x, y, 0, lastSegment);

  int lo = seedSegment - half;
  int hi = seedSegment + half;
  for (int attempt = 0; attempt < 2; ++attempt) {
    if (lo <= 0 && hi >= lastSegment) break;   // 窗口已覆盖全部线段，直接交给全扫
    const int loC = std::max(lo, 0);
    const int hiC = std::min(hi, lastSegment);
    const Projection p = scan(x, y, loC, hiC);
    // 使用限幅后的实际搜索区间检查边界命中。
    if (p.valid && p.segment > loC && p.segment < hiC) {
      // 网格校验窗口外是否存在更近线段。
      if (!outsideCloser(x, y, segmentDistance2(x, y, p.segment), loC, hiC)) return p;
      break;   // 窗外存在更近线段，回退全量搜索。
    }
    const int wider = half * 4;
    lo = seedSegment - wider;
    hi = seedSegment + wider;
  }
  ++counter.fullScans;
  return scan(x, y, 0, lastSegment);
}

namespace {

Result DecideSnapshotCompatibility(
    const Snapshot& snapshot,
    const Config& config,
    Polyline::Counter* counter_out) {
  // 将Snapshot转换为正式预测序列输入。
  DynamicDecisionConfig primary_config;
  primary_config.decision = config;
  primary_config.prediction_dt =
      (std::isfinite(config.timeStep) && config.timeStep > kEps)
          ? config.timeStep
          : 0.2;

  DynamicDecisionInput input;
  input.path = snapshot.plan;
  input.goal = snapshot.goal;
  input.ego_position = Point2{snapshot.egoX, snapshot.egoY};
  input.ego_actual_speed = std::abs(snapshot.egoSpeed);
  input.ego_plan_speed =
      (std::isfinite(snapshot.egoPlanSpeed) && snapshot.egoPlanSpeed >= 0.0)
          ? std::abs(snapshot.egoPlanSpeed)
          : input.ego_actual_speed;
  input.ego_length = snapshot.egoLength;
  input.half_left = snapshot.halfLeft;
  input.half_right = snapshot.halfRight;
  // Snapshot路径按实际行驶方向排列，转换后使用前向弧长语义。
  input.run_direction = RunDirection::FORWARD;
  input.targets_fresh = snapshot.targetsFresh;

  const double horizon =
      (std::isfinite(config.horizon) && config.horizon >= 0.0)
          ? config.horizon
          : 0.0;
  const int sample_count = std::min(
      4000,
      static_cast<int>(std::ceil(horizon / primary_config.prediction_dt)));
  input.obstacles.reserve(snapshot.targets.size());
  for (const Target& target : snapshot.targets) {
    ObstaclePredictionInput converted;
    converted.id = target.id;
    converted.current_position = target.pos;
    converted.length = target.length;
    converted.width = target.width;
    // 兼容目标按vx/vy生成恒速预测；低速目标生成单点动态序列。
    converted.is_static = false;

    const double vx = std::isfinite(target.vx) ? target.vx : 0.0;
    const double vy = std::isfinite(target.vy) ? target.vy : 0.0;
    if (std::hypot(vx, vy) <= kEps || sample_count == 0) {
      converted.predicted_points.push_back(
          PredictedPoint{target.pos, 0.0});
    } else {
      converted.predicted_points.reserve(
          static_cast<std::size_t>(sample_count) + 1U);
      for (int index = 0; index <= sample_count; ++index) {
        const double time = std::min(
            horizon,
            static_cast<double>(index) * primary_config.prediction_dt);
        converted.predicted_points.push_back(PredictedPoint{
            Point2{target.pos.x + vx * time, target.pos.y + vy * time},
            time});
        if (time >= horizon) {
          break;
        }
      }
    }
    input.obstacles.push_back(converted);
  }

  // 调用正式核心并转换兼容输出。
  const DynamicDecisionOutput primary = decide(input, primary_config, counter_out);
  Result result;
  result.action = primary.action;
  result.targetId = primary.target_id;
  result.reason = primary.reason;
  result.gap = primary.gap;
  result.tau = primary.tau;
  result.degenerateTargets = primary.degenerate_targets;

  Polyline path;
  path.windowSegments = config.projectionWindowSegments;
  if (path.build(snapshot.plan)) {
    const Projection ego = path.project(snapshot.egoX, snapshot.egoY);
    if (ego.valid) {
      result.lateralEgo = ego.lateral;
    }
  }
  return result;
}

}  // namespace

Result decide(const Snapshot& snapshot, const Config& config,
              Polyline::Counter* counterOut) {
  return DecideSnapshotCompatibility(snapshot, config, counterOut);
}

namespace {

struct StopTargetObservation {
  bool found = false;
  bool overlapsCorridor = false;
  bool clearLeft = false;
  bool clearRight = false;
  double vLat = 0.0;
};

// 计算旧STOP目标完整包络的横向占用。
// 运动目标按速度方向投影矩形；低速目标使用外接圆半径。
StopTargetObservation observeStopTarget(const Snapshot& snapshot, const Config& config,
                                        const std::string& targetId) {
  StopTargetObservation out;
  if (targetId.empty()) return out;

  const Target* target = nullptr;
  for (const Target& candidate : snapshot.targets) {
    if (candidate.id == targetId) {
      target = &candidate;
      break;
    }
  }
  if (target == nullptr || !std::isfinite(target->pos.x) || !std::isfinite(target->pos.y)) return out;

  Polyline plan;
  plan.windowSegments = config.projectionWindowSegments;
  if (!plan.build(snapshot.plan)) return out;
  const Projection projection = plan.project(target->pos.x, target->pos.y);
  if (!projectionUsable(projection, plan)) return out;

  Point2 tangent;
  Point2 normal;
  if (!planFrameAt(plan, projection, config.sameDirSpan, tangent, normal)) return out;

  const double vx = std::isfinite(target->vx) ? target->vx : 0.0;
  const double vy = std::isfinite(target->vy) ? target->vy : 0.0;
  const double speed = std::hypot(vx, vy);
  const double length = (std::isfinite(target->length) && target->length > 0.0)
                            ? target->length
                            : ((std::isfinite(snapshot.egoLength) && snapshot.egoLength > 0.0)
                                   ? snapshot.egoLength
                                   : 2.0);
  const double width = (std::isfinite(target->width) && target->width > 0.0) ? target->width : 1.0;

  double lateralExtent = 0.5 * std::hypot(length, width);
  if (speed >= std::max(config.stillSpeed, kEps)) {
    const double ux = vx / speed;
    const double uy = vy / speed;
    const double sideX = -uy;
    const double sideY = ux;
    lateralExtent = 0.5 * length * std::abs(ux * normal.x + uy * normal.y) +
                    0.5 * width * std::abs(sideX * normal.x + sideY * normal.y);
  }

  const double margin =
      (std::isfinite(config.stopReleaseMargin) && config.stopReleaseMargin >= 0.0)
          ? config.stopReleaseMargin
          : 0.2;
  const double left = std::max(0.0, snapshot.halfLeft);
  const double right = std::max(0.0, snapshot.halfRight);
  const double lower = projection.lateral - lateralExtent;
  const double upper = projection.lateral + lateralExtent;

  out.found = true;
  out.vLat = vx * normal.x + vy * normal.y;
  out.overlapsCorridor = lower <= left && upper >= -right;
  out.clearLeft = lower > left + margin;
  out.clearRight = upper < -right - margin;
  return out;
}

void updateCrossingState(DecisionState& state, const StopTargetObservation& observation,
                         const Config& config) {
  if (!observation.found) return;
  if (observation.overlapsCorridor) state.targetEnteredCorridor = true;
  const double directionSpeed =
      (std::isfinite(config.stopDirectionSpeed) && config.stopDirectionSpeed >= 0.0)
          ? config.stopDirectionSpeed
          : 0.05;
  if (state.crossingDirection == 0 && std::abs(observation.vLat) >= directionSpeed) {
    state.crossingDirection = observation.vLat > 0.0 ? 1 : -1;
  }
}

bool crossedCompletely(const DecisionState& state, const StopTargetObservation& observation) {
  if (!observation.found || !state.targetEnteredCorridor) return false;
  if (state.crossingDirection > 0) return observation.clearLeft;
  if (state.crossingDirection < 0) return observation.clearRight;
  return observation.clearLeft || observation.clearRight;
}

}  // namespace

Result decide(const Snapshot& snapshot, const Config& config, DecisionState& state,
              double dtSeconds, Polyline::Counter* counterOut) {
  Snapshot effective = snapshot;
  // 锁存期间保留触发时预测速度，参与后续冲突检查。
  if (state.stopLatched) {
    const double supplied =
        (std::isfinite(effective.egoPlanSpeed) && effective.egoPlanSpeed >= 0.0)
            ? effective.egoPlanSpeed
            : effective.egoSpeed;
    effective.egoPlanSpeed = std::max(supplied, state.latchedPredictionSpeed);
  }

  const Result raw =
      DecideSnapshotCompatibility(effective, config, counterOut);
  const bool safetyStop =
      raw.action == Action::STOP &&
      (raw.reason == "intrusion_stop" || raw.reason == "intrusion_stop_ego_stopped" ||
       raw.reason == "same_dir_merge_yield_stop");
  const double dt = (std::isfinite(dtSeconds) && dtSeconds > 0.0) ? dtSeconds : 0.0;

  if (safetyStop) {
    const double supplied =
        (std::isfinite(effective.egoPlanSpeed) && effective.egoPlanSpeed >= 0.0)
            ? effective.egoPlanSpeed
            : effective.egoSpeed;
    if (!state.stopLatched) {
      state = DecisionState{};
      state.stopLatched = true;
    }
    if (!state.targetId.empty() && state.targetId != raw.targetId) {
      state.crossingDirection = 0;
      state.targetEnteredCorridor = false;
    }
    state.targetId = raw.targetId;
    state.triggerReason = raw.reason;
    state.latchedPredictionSpeed =
        std::max(state.latchedPredictionSpeed, std::max(effective.egoSpeed, supplied));
    state.heldSeconds += dt;
    state.clearCycles = 0;
    state.latchedResult = raw;
    updateCrossingState(state, observeStopTarget(effective, config, state.targetId), config);
    return raw;
  }

  if (!state.stopLatched) return raw;

  state.heldSeconds += dt;
  const StopTargetObservation observation = observeStopTarget(effective, config, state.targetId);
  updateCrossingState(state, observation, config);
  // 目标已进入走廊且完整包络沿锁存方向越过对侧边界和余量时，累计安全周期数。
  const bool validClearEvidence =
      raw.action != Action::STOP && raw.reason != "plan_degenerate" &&
      raw.reason != "snapshot_degenerate" && raw.reason != "targets_stale" &&
      crossedCompletely(state, observation);
  if (validClearEvidence) {
    ++state.clearCycles;
  } else {
    state.clearCycles = 0;
  }

  const double minHold =
      (std::isfinite(config.stopMinHold) && config.stopMinHold >= 0.0) ? config.stopMinHold : 0.5;
  const int requiredClear = std::max(1, std::min(config.stopClearCycles, 10000));
  if (state.heldSeconds >= minHold && state.clearCycles >= requiredClear) {
    state = DecisionState{};
    return raw;
  }

  Result held = state.latchedResult;
  held.action = Action::STOP;
  held.targetId = state.targetId;
  held.reason = "intrusion_stop_latched";
  return held;
}

namespace {

constexpr double kEpsilon = 1.0e-9;
constexpr int kMaxSamples = 4000;
constexpr double kPi = 3.14159265358979323846;

bool UsesStoppedLaunchHypothesis(
    const DynamicDecisionInput& input,
    const Config& config) {
  const double supplied_speed =
      std::max(input.ego_actual_speed, input.ego_plan_speed);
  return supplied_speed <= config.stillSpeed &&
         config.stoppedLaunchSpeed > kEpsilon &&
         config.stoppedLaunchAcceleration > kEpsilon;
}

double EgoPredictionSpeed(
    const DynamicDecisionInput& input,
    const Config& config) {
  const double supplied_speed =
      std::max(input.ego_actual_speed, input.ego_plan_speed);
  return UsesStoppedLaunchHypothesis(input, config)
             ? config.stoppedLaunchSpeed
             : supplied_speed;
}

double EgoPredictedAdvance(
    const DynamicDecisionInput& input,
    const Config& config,
    double time) {
  const double safe_time = std::max(0.0, time);
  if (!UsesStoppedLaunchHypothesis(input, config)) {
    return EgoPredictionSpeed(input, config) * safe_time;
  }

  const double initial_speed = std::max(0.0, input.ego_actual_speed);
  const double cruise_speed =
      std::max(initial_speed, config.stoppedLaunchSpeed);
  const double acceleration = config.stoppedLaunchAcceleration;
  const double acceleration_time =
      std::max(0.0, (cruise_speed - initial_speed) / acceleration);
  const double accelerating_time = std::min(safe_time, acceleration_time);
  const double accelerating_distance =
      initial_speed * accelerating_time +
      0.5 * acceleration * accelerating_time * accelerating_time;
  return accelerating_distance +
         cruise_speed * std::max(0.0, safe_time - acceleration_time);
}

bool IsFinite(const Point2& point) {
  return std::isfinite(point.x) && std::isfinite(point.y);
}

double Clamp(double value, double lower, double upper) {
  return std::max(lower, std::min(value, upper));
}

bool IsUsableProjection(const Projection& projection, const Polyline& path) {
  if (!projection.valid) {
    return false;
  }
  if (!projection.clamped) {
    return true;
  }
  const int last_segment = static_cast<int>(path.segmentCount()) - 1;
  return projection.segment != 0 && projection.segment != last_segment;
}

struct PreparedPrediction {
  std::vector<PredictedPoint> points;  // 已清洗，时间严格递增的序列。
  Point2 tail_velocity;               // 尾部多点最小二乘拟合速度。
  bool tail_fit_valid = false;
  int rejected_points = 0;            // 非有限、重复、乱序或跳变点的统计。
};

// 尾部时间窗内做最小二乘速度拟合，并检查RMSE及分段方向一致性。
bool FitTail(
    const std::vector<PredictedPoint>& points,
    const DynamicDecisionConfig& config,
    Point2* velocity,
    double* rmse) {
  if (velocity == nullptr || rmse == nullptr) {
    return false;
  }
  *velocity = Point2{};
  *rmse = std::numeric_limits<double>::infinity();

  const int minimum_points = std::max(2, config.tail_fit_min_points);
  if (points.size() < static_cast<std::size_t>(minimum_points)) {
    return false;
  }

  const double window =
      std::isfinite(config.tail_fit_window) && config.tail_fit_window > 0.0
          ? config.tail_fit_window
          : 1.0;
  std::size_t begin = 0;
  const double lower_time = points.back().relative_time - window;
  while (begin + static_cast<std::size_t>(minimum_points) < points.size() &&
         points[begin].relative_time < lower_time) {
    ++begin;
  }
  if (points.size() - begin < static_cast<std::size_t>(minimum_points)) {
    begin = points.size() - static_cast<std::size_t>(minimum_points);
  }

  const std::size_t count = points.size() - begin;
  double mean_time = 0.0;
  double mean_x = 0.0;
  double mean_y = 0.0;
  for (std::size_t i = begin; i < points.size(); ++i) {
    mean_time += points[i].relative_time;
    mean_x += points[i].position.x;
    mean_y += points[i].position.y;
  }
  mean_time /= static_cast<double>(count);
  mean_x /= static_cast<double>(count);
  mean_y /= static_cast<double>(count);

  double denominator = 0.0;
  double numerator_x = 0.0;
  double numerator_y = 0.0;
  for (std::size_t i = begin; i < points.size(); ++i) {
    const double dt = points[i].relative_time - mean_time;
    denominator += dt * dt;
    numerator_x += dt * (points[i].position.x - mean_x);
    numerator_y += dt * (points[i].position.y - mean_y);
  }
  if (!(denominator > kEpsilon)) {
    return false;
  }

  velocity->x = numerator_x / denominator;
  velocity->y = numerator_y / denominator;
  if (!IsFinite(*velocity)) {
    return false;
  }

  double squared_error = 0.0;
  for (std::size_t i = begin; i < points.size(); ++i) {
    const double dt = points[i].relative_time - mean_time;
    const double error_x =
        points[i].position.x - (mean_x + velocity->x * dt);
    const double error_y =
        points[i].position.y - (mean_y + velocity->y * dt);
    squared_error += error_x * error_x + error_y * error_y;
  }
  *rmse = std::sqrt(squared_error / static_cast<double>(count));
  const double maximum_rmse =
      std::isfinite(config.tail_fit_max_rmse) &&
              config.tail_fit_max_rmse >= 0.0
          ? config.tail_fit_max_rmse
          : 0.5;
  if (!(*rmse <= maximum_rmse)) {
    return false;
  }

  double speed = std::hypot(velocity->x, velocity->y);
  if (speed > kEpsilon) {
    const double minimum_cosine =
        Clamp(config.tail_fit_min_direction_cos, -1.0, 1.0);
    for (std::size_t i = begin + 1; i < points.size(); ++i) {
      const double dx = points[i].position.x - points[i - 1].position.x;
      const double dy = points[i].position.y - points[i - 1].position.y;
      const double displacement = std::hypot(dx, dy);
      if (displacement <= kEpsilon) {
        continue;
      }
      const double cosine =
          (dx * velocity->x + dy * velocity->y) /
          (displacement * speed);
      if (cosine < minimum_cosine) {
        return false;
      }
    }
  }

  // 超速拟合保留方向，将幅值限至maxTargetSpeed。
  const double maximum_speed =
      std::isfinite(config.decision.maxTargetSpeed) &&
              config.decision.maxTargetSpeed >= 0.0
          ? config.decision.maxTargetSpeed
          : 8.0;
  if (speed > maximum_speed && speed > kEpsilon) {
    const double scale = maximum_speed / speed;
    velocity->x *= scale;
    velocity->y *= scale;
  }
  return true;
}

PreparedPrediction PreparePrediction(
    const ObstaclePredictionInput& target,
    const DynamicDecisionConfig& config) {
  PreparedPrediction prepared;
  if (target.is_static) {
    return prepared;
  }

  const double default_dt =
      std::isfinite(config.prediction_dt) &&
              config.prediction_dt > kEpsilon
          ? config.prediction_dt
          : 0.1;
  const double speed_scale =
      std::isfinite(config.prediction_jump_speed_scale) &&
              config.prediction_jump_speed_scale >= 1.0
          ? config.prediction_jump_speed_scale
          : 1.5;
  const double absolute_jump =
      std::isfinite(config.prediction_max_jump) &&
              config.prediction_max_jump > 0.0
          ? config.prediction_max_jump
          : 2.0;
  const double maximum_speed =
      std::isfinite(config.decision.maxTargetSpeed) &&
              config.decision.maxTargetSpeed >= 0.0
          ? config.decision.maxTargetSpeed
          : 8.0;

  // 校正时间后过滤重复/跳变点。
  // 跳变门限为max(prediction_max_jump, maxTargetSpeed*dt*裕量)。
  prepared.points.reserve(target.predicted_points.size());
  for (std::size_t i = 0; i < target.predicted_points.size(); ++i) {
    PredictedPoint point = target.predicted_points[i];
    if (!IsFinite(point.position)) {
      ++prepared.rejected_points;
      continue;
    }

    const double index_time = static_cast<double>(i) * default_dt;
    if (!std::isfinite(point.relative_time) || point.relative_time < 0.0) {
      point.relative_time = index_time;
      ++prepared.rejected_points;
    }

    if (!prepared.points.empty()) {
      const PredictedPoint& previous = prepared.points.back();
      if (!(point.relative_time > previous.relative_time + kEpsilon)) {
        point.relative_time = index_time;
      }
      if (!(point.relative_time > previous.relative_time + kEpsilon)) {
        ++prepared.rejected_points;
        continue;
      }

      const double dt = point.relative_time - previous.relative_time;
      const double jump_limit =
          std::max(absolute_jump, maximum_speed * dt * speed_scale);
      const double jump =
          std::hypot(
              point.position.x - previous.position.x,
              point.position.y - previous.position.y);
      if (jump <= kEpsilon) {
        ++prepared.rejected_points;
        continue;
      }
      if (jump > jump_limit) {
        ++prepared.rejected_points;
        continue;
      }
    }
    prepared.points.push_back(point);
  }

  // 动态目标的预测点全被过滤时仍保留当前位置，但不会获得有效外推速度。
  if (prepared.points.empty() && IsFinite(target.current_position)) {
    prepared.points.push_back(PredictedPoint{target.current_position, 0.0});
  }

  double rmse = std::numeric_limits<double>::infinity();
  prepared.tail_fit_valid =
      FitTail(
          prepared.points,
          config,
          &prepared.tail_velocity,
          &rmse);
  return prepared;
}

Point2 PositionAt(
    const ObstaclePredictionInput& target,
    const PreparedPrediction& prediction,
    double relative_time) {
  if (target.is_static || prediction.points.empty()) {
    return target.current_position;
  }

  if (relative_time <= prediction.points.front().relative_time) {
    return prediction.points.front().position;
  }

  // 感知覆盖时域内，在相邻预测点之间按时间线性插值。
  for (std::size_t i = 1; i < prediction.points.size(); ++i) {
    if (relative_time > prediction.points[i].relative_time) {
      continue;
    }
    const PredictedPoint& first = prediction.points[i - 1];
    const PredictedPoint& second = prediction.points[i];
    const double duration = second.relative_time - first.relative_time;
    const double ratio =
        duration > kEpsilon
            ? (relative_time - first.relative_time) / duration
            : 0.0;
    return Point2{
        first.position.x +
            ratio * (second.position.x - first.position.x),
        first.position.y +
            ratio * (second.position.y - first.position.y)};
  }

  // 预测末端按有效拟合速度外推；拟合无效时保持末点。
  const PredictedPoint& last = prediction.points.back();
  if (!prediction.tail_fit_valid) {
    return last.position;
  }
  const double dt = relative_time - last.relative_time;
  return Point2{
      last.position.x + prediction.tail_velocity.x * dt,
      last.position.y + prediction.tail_velocity.y * dt};
}

bool OverlapsCorridor(
    const Projection& projection,
    double target_width,
    const DynamicDecisionInput& input) {
  const double half_width = 0.5 * std::max(0.0, target_width);
  const double lower = projection.lateral - half_width;
  const double upper = projection.lateral + half_width;
  return lower <= input.half_left && upper >= -input.half_right;
}

int ActionRank(Action action) {
  // 多目标行为优先级：STOP > FOLLOW > OVERTAKE > KEEP。
  switch (action) {
    case Action::STOP:
      return 0;
    case Action::FOLLOW:
      return 1;
    case Action::OVERTAKE:
      return 2;
    case Action::KEEP:
      return 3;
  }
  return 3;
}

struct Candidate {
  std::size_t source_index = 0;
  Action action = Action::KEEP;
  std::string target_id;
  std::string reason;
  double gap = 0.0;
  double tau = std::numeric_limits<double>::infinity();
  bool fit_valid = false;
  Point2 fit_velocity;
  // 保存触发行为分支的时空采样，用于日志和Trace。
  Point2 observed_position;
  Point2 current_position;
  Point2 basis_position;
  Point2 ego_basis_position;
  double basis_tau = 0.0;
  double basis_target_s = 0.0;
  double basis_ego_s = 0.0;
  double basis_lateral = 0.0;
  double current_gap = 0.0;
  double basis_gap = 0.0;
  double target_speed = 0.0;
  double target_along_speed = 0.0;
  double target_length = 0.0;
  double target_width = 0.0;
  bool same_direction = false;
  bool in_corridor = false;
  std::size_t raw_prediction_points = 0;
  std::size_t used_prediction_points = 0;
  bool is_static = false;
};

bool BetterCandidate(const Candidate& candidate, const Candidate& current) {
  const int candidate_rank = ActionRank(candidate.action);
  const int current_rank = ActionRank(current.action);
  if (candidate_rank != current_rank) {
    return candidate_rank < current_rank;
  }
  // 同行为优先级比较包络净距，较小者优先。
  return candidate_rank < ActionRank(Action::KEEP) &&
         candidate.gap < current.gap;
}

std::string ConfigValidationError(const DynamicDecisionConfig& config) {
  struct NumericRule {
    const char* name;
    double value;
    double minimum;
    double maximum;
    bool minimum_exclusive;
  };
  const double unlimited = std::numeric_limits<double>::infinity();
  const NumericRule rules[] = {
      {"decision.stillSpeed", config.decision.stillSpeed, 0.0, unlimited, false},
      {"decision.sameDirAngleDeg", config.decision.sameDirAngleDeg, 0.0, 180.0, false},
      {"decision.overtakeSpeedDiff", config.decision.overtakeSpeedDiff, 0.0, unlimited, false},
      {"decision.overtakeMinGap", config.decision.overtakeMinGap, 0.0, unlimited, false},
      {"decision.followRatio", config.decision.followRatio, 0.0, unlimited, false},
      {"decision.followMin", config.decision.followMin, 0.0, unlimited, false},
      {"decision.followMax", config.decision.followMax, 0.0, unlimited, false},
      {"decision.horizon", config.decision.horizon, 0.0, unlimited, false},
      {"decision.timeStep", config.decision.timeStep, 0.0, unlimited, true},
      {"decision.stoppedLaunchSpeed", config.decision.stoppedLaunchSpeed, 0.0, unlimited, false},
      {"decision.stoppedLaunchAcceleration", config.decision.stoppedLaunchAcceleration, 0.0, unlimited, true},
      {"decision.maxTargetSpeed", config.decision.maxTargetSpeed, 0.0, unlimited, false},
      {"prediction_dt", config.prediction_dt, 0.0, unlimited, true},
      {"tail_fit_window", config.tail_fit_window, 0.0, unlimited, true},
      {"tail_fit_max_rmse", config.tail_fit_max_rmse, 0.0, unlimited, false},
      {"tail_fit_min_direction_cos", config.tail_fit_min_direction_cos, -1.0, 1.0, false},
      {"prediction_max_jump", config.prediction_max_jump, 0.0, unlimited, true},
      {"prediction_jump_speed_scale", config.prediction_jump_speed_scale, 1.0, unlimited, false},
      {"static_overtake_min_gap", config.static_overtake_min_gap, 0.0, unlimited, false},
  };
  for (const NumericRule& rule : rules) {
    if (!std::isfinite(rule.value) ||
        (rule.minimum_exclusive ? rule.value <= rule.minimum
                                : rule.value < rule.minimum) ||
        rule.value > rule.maximum) {
      std::ostringstream detail;
      detail << rule.name << '=' << rule.value
             << "，合法范围" << (rule.minimum_exclusive ? "(" : "[")
             << rule.minimum << ',';
      if (std::isfinite(rule.maximum)) detail << rule.maximum;
      else detail << "正无穷";
      detail << ']';
      return detail.str();
    }
  }
  if (config.decision.followMax < config.decision.followMin) {
    std::ostringstream detail;
    detail << "decision.followMax=" << config.decision.followMax
           << " 小于 decision.followMin=" << config.decision.followMin;
    return detail.str();
  }
  return {};
}

// 将动作及原因码映射为中文日志说明。
const char* ActionText(Action action) {
  switch (action) {
    case Action::KEEP: return "保持";
    case Action::FOLLOW: return "跟车";
    case Action::STOP: return "停车";
    case Action::OVERTAKE: return "绕障超车";
  }
  return "未知";
}

const char* ReasonText(const std::string& reason) {
  if (reason == "no_target") return "没有障碍物";
  if (reason == "nominal") return "未发现需要改变行为的障碍物";
  if (reason == "static_obstacle_stop") return "静态障碍在走廊内且当前净距不足";
  if (reason == "static_obstacle_overtake") return "静态障碍在走廊内且净距满足绕障条件";
  if (reason == "intrusion_stop") return "预测轨迹与自车走廊发生时空冲突";
  if (reason == "intrusion_stop_ego_stopped") return "自车已停但预测轨迹仍与走廊冲突";
  if (reason == "same_dir_close_follow") return "同向目标当前净距进入跟车阈值";
  if (reason == "same_dir_speed_diff_overtake") return "同向目标预测冲突且净距、速差满足超车条件";
  if (reason == "same_dir_merge_yield_stop") return "同向目标从走廊外并入并发生预测冲突";
  if (reason == "same_dir_closing_follow") return "同向目标将与自车发生预测冲突";
  return "未分类原因";
}

}  // namespace
// 拟合指定时刻附近的预测点，返回有效的局部显示方向。
bool EstimatePredictionHeading(const std::vector<PredictedPoint>& points,
                               double time, const DynamicDecisionConfig& config,
                               double* yaw) {
  if (!yaw || !std::isfinite(time)) return false;
  std::vector<PredictedPoint> local;
  for (const auto& point : points) {
    if (std::abs(point.relative_time - time) <= 0.25 && IsFinite(point.position))
      local.push_back(point);
  }
  if (local.size() < 3) return false;
  auto fit_config = config;
  fit_config.tail_fit_min_points = 3;
  fit_config.tail_fit_window = 1.0;
  Point2 velocity;
  double rmse = 0.0;
  if (!FitTail(local, fit_config, &velocity, &rmse)) return false;
  // 低于stillSpeed的拟合结果不提供有效显示朝向。
  const double speed = std::hypot(velocity.x, velocity.y);
  if (speed <= kEpsilon || speed < config.decision.stillSpeed) return false;
  *yaw = std::atan2(velocity.y, velocity.x);
  return true;
}

namespace {
// 展示采样优先保留关键时刻，其余预算均匀分配；不增加投影计数。
void FinishTrace(const DynamicDecisionInput& input, const DynamicDecisionConfig& config,
                 const std::vector<PreparedPrediction>& prepared,
                 DynamicDecisionTrace* trace) {
  if (!trace) return;
  std::vector<std::size_t> order(trace->objects.size());
  std::iota(order.begin(), order.end(), 0);
  std::stable_sort(order.begin(), order.end(), [trace](std::size_t a, std::size_t b) {
    const auto& x = trace->objects[a]; const auto& y = trace->objects[b];
    if (x.selected != y.selected) return x.selected;
    const int rx = x.evaluation == TraceEvaluation::SKIPPED ? 4 : ActionRank(x.action);
    const int ry = y.evaluation == TraceEvaluation::SKIPPED ? 4 : ActionRank(y.action);
    return rx < ry;
  });
  const auto count = std::min(order.size(), trace->options.max_objects);
  trace->details_truncated = count < order.size();
  for (std::size_t index = 0; index < count; ++index) {
    auto& object = trace->objects[order[index]];
    const auto& target = input.obstacles[object.source_index];
    const auto& prediction = prepared[object.source_index];
    object.detail_available = true;
    object.clean_points = prediction.points;
    if (!IsFinite(object.observed_position) || object.evaluation == TraceEvaluation::SKIPPED) continue;
    std::set<double> times{0.0};
    const double end = trace->effective_last_sample_time;
    if (!target.is_static) {
      times.insert(end);
      if (object.prediction_end_time <= end) times.insert(object.prediction_end_time);
      if (object.basis_valid) times.insert(object.basis_tau);
      if (object.has_collision) times.insert(object.first_collision_tau);
      const auto maximum = std::min<std::size_t>(4096, std::max<std::size_t>(8, trace->options.max_points_per_object));
      const auto remaining = maximum - times.size();
      for (std::size_t k = 0; k < remaining; ++k)
        times.insert(end * static_cast<double>(k + 1) / static_cast<double>(remaining + 1));
    }
    for (const double time : times) {
      PredictionDisplaySample sample;
      sample.time = time;
      sample.position = PositionAt(target, prediction, time);
      sample.heading_valid = !target.is_static &&
          EstimatePredictionHeading(prediction.points, time, config, &sample.yaw);
      if (!sample.heading_valid && prediction.tail_fit_valid &&
          std::hypot(prediction.tail_velocity.x, prediction.tail_velocity.y) > kEpsilon &&
          std::hypot(prediction.tail_velocity.x, prediction.tail_velocity.y) >= config.decision.stillSpeed) {
        sample.yaw = std::atan2(prediction.tail_velocity.y, prediction.tail_velocity.x);
        sample.heading_valid = true;
      }
      if (!sample.heading_valid) sample.yaw = std::atan2(object.basis_tangent.y, object.basis_tangent.x);
      if (time > object.prediction_end_time)
        sample.phase = prediction.tail_fit_valid ? PredictionDisplayPhase::EXTRAPOLATED : PredictionDisplayPhase::HELD;
      object.display_samples.push_back(sample);
    }
  }
}
}  // namespace

DynamicDecisionOutput decide(
    const DynamicDecisionInput& input,
    const DynamicDecisionConfig& config,
    Polyline::Counter* counter_out,
    const DecisionLogSink& log,
    DynamicDecisionTrace* trace) {
  // 校验输入、扫描所有目标并按动作优先级和净距选取结果。
  DynamicDecisionOutput output;
  if (trace) {
    trace->ResetResults();
    trace->source_trajectory_stamp_ns = input.source_trajectory_stamp_ns;
  }
  output.source_trajectory_stamp_ns =
      input.source_trajectory_stamp_ns;
  output.tau = std::numeric_limits<double>::infinity();

  // 校验失败日志包含异常字段、原因码及轨迹源时间；位置使用路径坐标系。
  const auto reject = [&](const char* reason, const std::string& detail) {
    output.reason = reason;
    if (trace) trace->failure_reason = reason;
    if (log) {
      std::ostringstream line;
      line << "[动态绕障] [输入校验失败] 原因=" << detail
           << " code=" << reason
           << " 轨迹时间戳=" << input.source_trajectory_stamp_ns
           << "；本轮不执行动态决策";
      log(line.str());
    }
  };

  Polyline path;
  path.windowSegments = config.decision.projectionWindowSegments;
  if (!path.build(input.path)) {
    reject("plan_degenerate", "路径点不足、重复或路径几何退化；点数=" +
        std::to_string(input.path.size()));
    return output;
  }

  const bool input_finite =
      IsFinite(input.ego_position) &&
      IsFinite(input.goal) &&
      std::isfinite(input.ego_actual_speed) &&
      std::isfinite(input.ego_plan_speed) &&
      std::isfinite(input.ego_length) &&
      std::isfinite(input.half_left) &&
      std::isfinite(input.half_right);
  const std::string config_error = ConfigValidationError(config);
  if (!input_finite ||
      input.ego_actual_speed < 0.0 ||
      input.ego_plan_speed < 0.0 ||
      input.ego_length <= 0.0 ||
      input.half_left <= 0.0 ||
      input.half_right <= 0.0 ||
      input.run_direction == RunDirection::UNKNOWN ||
      !config_error.empty()) {
    std::ostringstream detail;
    detail << std::fixed << std::setprecision(3);
    if (!input_finite) {
      detail << "自车位置、目标点、速度或车体尺寸存在非有限值"
             << "；自车位置=(" << input.ego_position.x << ',' << input.ego_position.y << ')'
             << " 目标点=(" << input.goal.x << ',' << input.goal.y << ')'
             << " 实速=" << input.ego_actual_speed
             << " 名义速度=" << input.ego_plan_speed
             << " 车长=" << input.ego_length
             << " 左半宽=" << input.half_left
             << " 右半宽=" << input.half_right;
    } else if (input.ego_actual_speed < 0.0 || input.ego_plan_speed < 0.0) {
      detail << "自车速度标量为负；实速=" << input.ego_actual_speed
             << " 名义速度=" << input.ego_plan_speed;
    } else if (input.ego_length <= 0.0 ||
               input.half_left <= 0.0 || input.half_right <= 0.0) {
      detail << "车体尺寸无效；车长=" << input.ego_length
             << " 左半宽=" << input.half_left
             << " 右半宽=" << input.half_right;
    } else if (input.run_direction == RunDirection::UNKNOWN) {
      detail << "行驶方向未知；方向值=" << static_cast<int>(input.run_direction);
    } else {
      detail << "动态决策参数无效；" << config_error;
    }
    reject("snapshot_degenerate", detail.str());
    if (counter_out != nullptr) {
      *counter_out = path.counter;
    }
    return output;
  }
  if (!input.targets_fresh) {
    reject("targets_stale", "感知障碍物数据未收到或已超时");
    if (counter_out != nullptr) {
      *counter_out = path.counter;
    }
    return output;
  }

  const Projection ego =
      path.project(input.ego_position.x, input.ego_position.y);
  if (!IsUsableProjection(ego, path)) {
    std::ostringstream detail;
    detail << std::fixed << std::setprecision(3)
           << "自车无法可靠投影到局部轨迹；自车位置=("
           << input.ego_position.x << ',' << input.ego_position.y << ')'
           << " 投影有效=" << ego.valid
           << " 端点钳制=" << ego.clamped;
    reject("ego_projection_invalid", detail.str());
    if (counter_out != nullptr) {
      *counter_out = path.counter;
    }
    return output;
  }

  double goal_s = path.length();
  const Projection goal = path.project(input.goal.x, input.goal.y);
  if (goal.valid && !goal.clamped && goal.s > ego.s) {
    goal_s = goal.s;
  }

  output.valid = true;
  if (trace) {
    trace->valid = true;
    trace->path = path.points();
    trace->ego_position = input.ego_position;
    trace->ego_s = ego.s; trace->goal_s = goal_s;
    trace->ego_length = input.ego_length;
    trace->half_left = input.half_left; trace->half_right = input.half_right;
    trace->prediction_speed = EgoPredictionSpeed(input, config.decision);
    trace->time_step = config.decision.timeStep > kEpsilon ? config.decision.timeStep : 0.2;
    trace->configured_horizon = config.decision.horizon;
    trace->sample_count = static_cast<int>(std::min(static_cast<double>(kMaxSamples),
        std::ceil(trace->configured_horizon / trace->time_step)));
    for (int k = 0; k <= trace->sample_count; ++k) {
      const double time = std::min(trace->configured_horizon, k * trace->time_step);
      if (ego.s + EgoPredictedAdvance(input, config.decision, time) > goal_s) break;
      trace->effective_last_sample_time = time;
    }
    trace->objects.reserve(input.obstacles.size());
  }
  if (input.obstacles.empty()) {
    output.reason = "no_target";
    if (log) {
      log("[动态绕障] [决策结果] 动作=保持(KEEP) 原因=没有障碍物 code=no_target 轨迹时间戳=" +
          std::to_string(input.source_trajectory_stamp_ns));
    }
    if (counter_out != nullptr) {
      *counter_out = path.counter;
    }
    return output;
  }

  // 自车沿路径按max(实际速度, 名义规划速度)预测未来弧长。
  const double prediction_speed =
      EgoPredictionSpeed(input, config.decision);
  const double time_step =
      config.decision.timeStep > kEpsilon
          ? config.decision.timeStep
          : 0.2;
  const double horizon =
      config.decision.horizon >= 0.0
          ? config.decision.horizon
          : 0.0;
  const int sample_count =
      // 采样次数在浮点域限幅后转换为整数。
      static_cast<int>(std::min(
          static_cast<double>(kMaxSamples), std::ceil(horizon / time_step)));
  const double same_direction_cosine =
      std::cos(config.decision.sameDirAngleDeg * kPi / 180.0);
  const double following_distance =
      followDistance(input.ego_actual_speed, config.decision);

  Candidate selected;
  int degenerate_targets = 0;
  int skipped_targets = 0;
  std::vector<PreparedPrediction> visual_predictions;
  if (trace) visual_predictions.resize(input.obstacles.size());

  for (std::size_t source_index = 0; source_index < input.obstacles.size(); ++source_index) {
    const ObstaclePredictionInput& target = input.obstacles[source_index];
    ObstacleDecisionTrace* diagnostic = nullptr;
    if (trace) {
      trace->objects.emplace_back(); diagnostic = &trace->objects.back();
      diagnostic->source_index = source_index; diagnostic->id = target.id;
      diagnostic->is_static = target.is_static; diagnostic->observed_position = target.current_position;
      diagnostic->raw_length = target.length; diagnostic->raw_width = target.width;
      diagnostic->raw_prediction_count = target.predicted_points.size();
      diagnostic->reason = "position_non_finite";
    }
    bool target_degenerate = false;
    if (!IsFinite(target.current_position)) {
      ++degenerate_targets;
      ++skipped_targets;
      if (log) {
        std::ostringstream line;
        line << "[动态绕障] [目标输入异常] 目标ID=" << target.id
             << " 原因=当前位置存在非有限值"
             << " 位置=(" << target.current_position.x << ','
             << target.current_position.y << ")；已跳过该目标";
        log(line.str());
      }
      continue;
    }

    double target_length = target.length;
    if (!std::isfinite(target_length) || target_length <= 0.0) {
      target_length = input.ego_length;
      target_degenerate = true;
    }
    target_length = std::min(target_length, path.length());

    double target_width = target.width;
    if (!std::isfinite(target_width) || target_width <= 0.0) {
      target_width = input.half_left + input.half_right;
      target_degenerate = true;
    }

    const PreparedPrediction prediction =
        PreparePrediction(target, config);
    if (diagnostic) {
      visual_predictions[source_index] = prediction;
      diagnostic->used_length = target_length; diagnostic->used_width = target_width;
      diagnostic->geometry_adjusted = target_length != target.length || target_width != target.width;
      diagnostic->clean_prediction_count = prediction.points.size();
      diagnostic->rejected_points = prediction.rejected_points;
      diagnostic->tail_fit_valid = prediction.tail_fit_valid;
      diagnostic->tail_velocity = prediction.tail_velocity;
      if (!prediction.points.empty()) diagnostic->prediction_end_time = prediction.points.back().relative_time;
      diagnostic->reason = "current_projection_invalid";
    }
    target_degenerate = target_degenerate ||
        prediction.rejected_points > 0;
    if (target_degenerate) {
      ++degenerate_targets;
      if (log) {
        std::ostringstream line;
        line << "[动态绕障] [目标输入异常] 目标ID=" << target.id
             << " 原因=";
        if (!std::isfinite(target.length) || target.length <= 0.0 ||
            !std::isfinite(target.width) || target.width <= 0.0) {
          line << "车体尺寸无效"
               << " 原始长宽=(" << target.length << ',' << target.width << ')'
               << " 替代长宽=(" << target_length << ',' << target_width << ')';
        }
        if (prediction.rejected_points > 0) {
          line << " 预测点异常剔除数=" << prediction.rejected_points;
        }
        line << "；继续用清洗后的数据判断";
        log(line.str());
      }
    }

    const Point2 current_position =
        target.is_static
            ? target.current_position
            : PositionAt(target, prediction, 0.0);
    const Projection current =
        path.project(current_position.x, current_position.y);
    if (!IsUsableProjection(current, path)) {
      ++skipped_targets;
      if (log) {
        std::ostringstream line;
        line << std::fixed << std::setprecision(3)
             << "[动态绕障] [目标输入异常] 目标ID=" << target.id
             << " 原因=当前位置无法可靠投影到局部轨迹"
             << " 位置=(" << current_position.x << ',' << current_position.y << ')'
             << " 投影有效=" << current.valid
             << " 端点钳制=" << current.clamped
             << "；已跳过该目标";
        log(line.str());
      }
      continue;
    }

    const double half_length_sum =
        0.5 * (input.ego_length + target_length);
    const double longitudinal_delta = current.s - ego.s;
    const double current_gap =
        longitudinal_delta - half_length_sum;
    const bool in_corridor =
        OverlapsCorridor(current, target_width, input);
    const bool entirely_behind =
        longitudinal_delta + half_length_sum < 0.0;

    Candidate candidate;
    candidate.source_index = source_index;
    candidate.target_id = target.id;
    candidate.gap = current_gap;
    candidate.target_length = target_length;
    candidate.target_width = target_width;
    candidate.fit_valid = prediction.tail_fit_valid;
    candidate.fit_velocity = prediction.tail_velocity;
    candidate.observed_position = target.current_position;
    candidate.current_position = current_position;
    candidate.basis_position = current_position;
    candidate.ego_basis_position = input.ego_position;
    candidate.basis_target_s = current.s;
    candidate.basis_ego_s = ego.s;
    candidate.basis_lateral = current.lateral;
    candidate.current_gap = current_gap;
    candidate.basis_gap = current_gap;
    candidate.raw_prediction_points = target.predicted_points.size();
    candidate.used_prediction_points = prediction.points.size();
    candidate.is_static = target.is_static;
    candidate.in_corridor = in_corridor;

    // 标记目标评估状态，并记录实际使用的几何关系。
    if (diagnostic) {
      diagnostic->evaluation = target_degenerate ? TraceEvaluation::DEGRADED_EVALUATED : TraceEvaluation::EVALUATED;
      diagnostic->algorithm_t0_position = current_position;
      diagnostic->current_s = current.s; diagnostic->current_lateral = current.lateral;
      diagnostic->current_gap = current_gap; diagnostic->in_corridor = in_corridor;
      diagnostic->entirely_behind = entirely_behind;
      Point2 normal;
      path.segmentFrame(current.segment, diagnostic->basis_tangent, normal);
    }
    const auto capture_candidate = [&]() {
      if (!diagnostic) return;
      diagnostic->action = candidate.action; diagnostic->reason = candidate.reason;
      diagnostic->basis_valid = true; diagnostic->basis_tau = candidate.basis_tau;
      diagnostic->basis_target_s = candidate.basis_target_s; diagnostic->basis_ego_s = candidate.basis_ego_s;
      diagnostic->basis_lateral = candidate.basis_lateral; diagnostic->basis_gap = candidate.basis_gap;
      diagnostic->basis_target_position = candidate.basis_position;
      diagnostic->basis_ego_position = candidate.ego_basis_position;
    };

    if (target.is_static) {
      // 静态目标按当前走廊占用、完整后方包络及净距阈值分类。
      if (!in_corridor || entirely_behind) {
        if (diagnostic) diagnostic->reason = !in_corridor ? "outside_corridor" : "entirely_behind";
        continue;
      }
      const double safe_gap =
          std::max(0.0, config.static_overtake_min_gap);
      if (current_gap < safe_gap) {
        candidate.action = Action::STOP;
        candidate.reason = "static_obstacle_stop";
        candidate.tau = 0.0;
      } else {
        candidate.action = Action::OVERTAKE;
        candidate.reason = "static_obstacle_overtake";
      }
      capture_candidate();
      if (BetterCandidate(candidate, selected)) {
        selected = candidate;
      }
      continue;
    }

    if (in_corridor && entirely_behind) {
      if (diagnostic) diagnostic->reason = "entirely_behind";
      continue;
    }

    Point2 tangent;
    Point2 normal;
    if (!path.segmentFrame(current.segment, tangent, normal)) {
      if (diagnostic) { diagnostic->evaluation = TraceEvaluation::SKIPPED; diagnostic->reason = "path_tangent_invalid"; }
      if (!target_degenerate) {
        ++degenerate_targets;
      }
      continue;
    }
    (void)normal;

    const double target_speed =
        std::hypot(
            prediction.tail_velocity.x,
            prediction.tail_velocity.y);
    const double velocity_along_path =
        prediction.tail_velocity.x * tangent.x +
        prediction.tail_velocity.y * tangent.y;
    const bool same_direction =
        prediction.tail_fit_valid &&
        target_speed >= config.decision.stillSpeed &&
        velocity_along_path >=
            target_speed * same_direction_cosine;
    candidate.target_speed = target_speed;
    candidate.target_along_speed = velocity_along_path;
    candidate.same_direction = same_direction;
    if (diagnostic) diagnostic->same_direction = same_direction;

    // 同时满足横向走廊重叠和双方纵向包络重叠的采样计为冲突。
    bool collision = false;
    double collision_tau = std::numeric_limits<double>::infinity();
    double collision_gap = current_gap;
    Point2 collision_position;
    double collision_target_s = 0.0;
    double collision_ego_s = 0.0;
    double collision_lateral = 0.0;
    int seed_segment = current.segment;
    for (int sample = 0; sample <= sample_count; ++sample) {
      const double tau =
          std::min(horizon, static_cast<double>(sample) * time_step);
      const double ego_s =
          ego.s + EgoPredictedAdvance(input, config.decision, tau);
      if (ego_s > goal_s) {
        break;
      }

      const Point2 target_position =
          PositionAt(target, prediction, tau);
      if (diagnostic) { ++diagnostic->checked_samples; diagnostic->scanned_until = tau; }
      const Projection projected =
          path.project(
              target_position.x,
              target_position.y,
              seed_segment);
      if (!IsUsableProjection(projected, path)) {
        if (diagnostic) ++diagnostic->failed_projections;
        continue;
      }
      seed_segment = projected.segment;
      if (diagnostic) ++diagnostic->valid_projections;
      if (!OverlapsCorridor(projected, target_width, input)) {
        continue;
      }
      if (std::abs(projected.s - ego_s) > half_length_sum) {
        continue;
      }

      collision = true;
      collision_tau = tau;
      collision_gap = projected.s - ego_s - half_length_sum;
      collision_position = target_position;
      collision_target_s = projected.s;
      collision_ego_s = ego_s;
      collision_lateral = projected.lateral;
      break;
    }

    if (diagnostic) {
      diagnostic->has_collision = collision;
      diagnostic->first_collision_tau = collision ? collision_tau : 0.0;
      diagnostic->collision_target_position = collision_position;
      diagnostic->collision_target_s = collision_target_s;
      diagnostic->collision_ego_s = collision_ego_s;
      diagnostic->collision_lateral = collision_lateral;
      if (collision) pointAtArcLength(path, collision_ego_s, diagnostic->collision_ego_position);
      diagnostic->reason = "no_predicted_conflict";
      if (diagnostic->valid_projections == 0) {
        diagnostic->evaluation = TraceEvaluation::SKIPPED;
        diagnostic->reason = "prediction_projection_invalid";
      }
    }

    // 按同向、当前走廊、净距、预测冲突和速差依次判定动作。
    // 走廊外并入的STOP分支位于超车分支之后。
    if (!same_direction) {
      if (!collision) {
        continue;
      }
      candidate.action = Action::STOP;
      candidate.reason =
          input.ego_actual_speed > kEpsilon
              ? "intrusion_stop"
              : "intrusion_stop_ego_stopped";
      candidate.gap = collision_gap;
      candidate.tau = collision_tau;
    } else if (in_corridor && current_gap <= following_distance) {
      candidate.action = Action::FOLLOW;
      candidate.reason = "same_dir_close_follow";
      candidate.tau = collision_tau;
    } else if (
        collision &&
        current_gap >= config.decision.overtakeMinGap &&
        prediction_speed - velocity_along_path >=
            config.decision.overtakeSpeedDiff) {
      candidate.action = Action::OVERTAKE;
      candidate.reason = "same_dir_speed_diff_overtake";
      candidate.tau = collision_tau;
    } else if (collision && !in_corridor) {
      candidate.action = Action::STOP;
      candidate.reason = "same_dir_merge_yield_stop";
      candidate.gap = collision_gap;
      candidate.tau = collision_tau;
    } else if (collision) {
      candidate.action = Action::FOLLOW;
      candidate.reason = "same_dir_closing_follow";
      candidate.tau = collision_tau;
    } else {
      continue;
    }

    // 近距FOLLOW使用当前几何；其余冲突分支将首次冲突采样记录为判定依据。
    if (collision && candidate.reason != "same_dir_close_follow") {
      candidate.basis_tau = collision_tau;
      candidate.basis_position = collision_position;
      candidate.basis_target_s = collision_target_s;
      candidate.basis_ego_s = collision_ego_s;
      candidate.basis_lateral = collision_lateral;
      candidate.basis_gap = collision_gap;
      pointAtArcLength(path, collision_ego_s, candidate.ego_basis_position);
    }

    if (BetterCandidate(candidate, selected)) {
      selected = candidate;
    }
    capture_candidate();
  }

  if (trace) {
    trace->has_selected = selected.action != Action::KEEP;
    trace->selected_source_index = selected.source_index;
    if (trace->has_selected) trace->objects[selected.source_index].selected = true;
    FinishTrace(input, config, visual_predictions, trace);
  }

  // 将选中目标的动作、几何及拟合诊断写入输出。
  output.degenerate_targets = degenerate_targets;
  if (selected.action == Action::KEEP) {
    output.reason = "nominal";
  } else {
    output.action = selected.action;
    output.target_id = selected.target_id;
    output.reason = selected.reason;
    output.gap = selected.gap;
    output.tau = selected.tau;
    output.prediction_tail_fit_valid = selected.fit_valid;
    output.prediction_tail_vx = selected.fit_velocity.x;
    output.prediction_tail_vy = selected.fit_velocity.y;
  }

  if (log) {
    std::ostringstream line;
    line << std::fixed << std::setprecision(3)
         << "[动态绕障] [决策结果] 动作=" << ActionText(output.action)
         << '(' << actionName(output.action) << ')'
         << " 原因=" << ReasonText(output.reason)
         << " code=" << output.reason
         << " 轨迹时间戳=" << input.source_trajectory_stamp_ns;
    if (selected.action == Action::KEEP) {
      line << "；扫描目标数=" << input.obstacles.size()
           << " 跳过异常目标数=" << skipped_targets
           << " 预测时域=" << horizon << "秒";
    } else {
      // 最终日志记录选中目标及对应行为的判定量。
      line << "；目标ID=" << selected.target_id
           << " 类型=" << (selected.is_static ? "静态" : "动态")
           << "；判定时刻=t+" << selected.basis_tau << "秒"
           << " 目标位置map=(" << selected.basis_position.x << ','
           << selected.basis_position.y << ')'
           << " 自车位置map=(" << selected.ego_basis_position.x << ','
           << selected.ego_basis_position.y << ')'
           << " 当前净距=" << selected.current_gap << "米"
           << " 判定时净距=" << selected.basis_gap << "米"
           << " 目标横向偏距=" << selected.basis_lateral << "米"
           << " 计算用目标长宽=(" << selected.target_length << ','
           << selected.target_width << ")米"
           << " 走廊左右半宽=(" << input.half_left << ','
           << input.half_right << ")米";
      if (!selected.is_static) {
        line << " 感知位置map=(" << selected.observed_position.x << ','
             << selected.observed_position.y << ')'
             << " 预测起点map=(" << selected.current_position.x << ','
             << selected.current_position.y << ')'
             << " 预测点数=" << selected.used_prediction_points
             << " 方向拟合有效=" << selected.fit_valid;
      }
      if (output.reason == "static_obstacle_stop" ||
          output.reason == "static_obstacle_overtake") {
        line << "；依据=走廊内前方静态目标，当前净距与停车/绕障门限比较"
             << " 门限=" << config.static_overtake_min_gap << "米";
      } else if (output.reason == "same_dir_close_follow") {
        line << "；依据=同向目标当前净距不大于跟车门限"
             << " 跟车门限=" << following_distance << "米";
      } else if (output.reason == "same_dir_speed_diff_overtake") {
        line << "；依据=同向预测冲突，净距与速差满足超车门限"
             << " 净距门限=" << config.decision.overtakeMinGap << "米"
             << " 预测自车速度=" << prediction_speed << "米/秒"
             << " 目标沿路径速度=" << selected.target_along_speed << "米/秒"
             << " 速差门限=" << config.decision.overtakeSpeedDiff << "米/秒";
      } else {
        line << "；依据=预测时空冲突，目标包络与路径走廊及自车纵向包络重叠";
      }
      // 仅打印有限的冲突时刻。
      if (std::isfinite(output.tau)) {
        line << " 最早冲突时刻=t+" << output.tau << "秒";
      }
    }
    log(line.str());
  }

  if (counter_out != nullptr) {
    *counter_out = path.counter;
  }
  return output;
}


}  // namespace dynamic_decision
