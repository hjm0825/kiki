#include "local_decision/narrow_passage_detector.hpp"
#include "narrow_reference_geometry.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <string>
#include <utility>
#include <type_traits>

#include <glog/logging.h>

namespace local_decision {

namespace {

// Local reference-shape acceptance, independent of the vehicle execution
// verdict owned by the planner. Check actual adjacent geometry, not the 1 m
// diagnostic curvature average.
constexpr double kReferenceExitCurvatureLimit = 0.5;

// Exact route-station sampling; entrance endpoints need not lie on the
// detector's 0.2 m slice grid. No route geometry is extrapolated here.
bool ReferenceAtS(const std::vector<PathPoint>& route, double s,
                  PathPoint* result) {
  if (route.size() < 2 || s < route.front().s - 1e-6 ||
      s > route.back().s + 1e-6) return false;
  auto upper = std::upper_bound(route.begin(), route.end(), s,
      [](double station, const PathPoint& point) { return station < point.s; });
  size_t i = upper == route.begin() ? 0 :
      static_cast<size_t>(upper - route.begin() - 1);
  i = std::min(i, route.size() - 2);
  const auto& a = route[i];
  const auto& b = route[i + 1];
  const double ds = b.s - a.s;
  if (ds <= 1e-9) return false;
  const double t = std::max(0.0, std::min(1.0, (s - a.s) / ds));
  *result = a;
  result->s = s;
  result->x = a.x + t * (b.x - a.x);
  result->y = a.y + t * (b.y - a.y);
  result->yaw = std::atan2(b.y - a.y, b.x - a.x);
  result->l = 0.0;
  return true;
}

bool ProjectToReference(const std::vector<PathPoint>& route,
                        double x, double y, PathPoint* result, double* l,
                        bool extend_station = false) {
  double best = std::numeric_limits<double>::max();
  bool found = false;
  for (size_t i = 0; i + 1 < route.size(); ++i) {
    const auto& a = route[i];
    const auto& b = route[i + 1];
    const double dx = b.x - a.x, dy = b.y - a.y;
    const double length2 = dx * dx + dy * dy;
    if (length2 <= 1e-10 || b.s <= a.s) continue;
    const double t = std::max(0.0, std::min(1.0,
        ((x - a.x) * dx + (y - a.y) * dy) / length2));
    const double px = a.x + t * dx, py = a.y + t * dy;
    const double distance2 = (x - px) * (x - px) + (y - py) * (y - py);
    if (distance2 >= best) continue;
    best = distance2;
    *result = a;
    result->x = px; result->y = py;
    result->s = a.s + t * (b.s - a.s);
    result->yaw = std::atan2(dy, dx);
    *l = -std::sin(result->yaw) * (x - px) +
          std::cos(result->yaw) * (y - py);
    found = true;
  }
  if (found && extend_station) {
    const double u = std::cos(result->yaw) * (x - result->x) +
                     std::sin(result->yaw) * (y - result->y);
    if ((result->s <= route.front().s + 1e-6 && u < 0.0) ||
        (result->s >= route.back().s - 1e-6 && u > 0.0)) {
      // Only the station is extended for cached world geometry. This does
      // not generate new reference or obstacle-map samples.
      result->s += u;
      result->x += std::cos(result->yaw) * u;
      result->y += std::sin(result->yaw) * u;
    }
  }
  return found;
}

PathPoint OffsetReference(PathPoint reference, double l) {
  reference.x -= std::sin(reference.yaw) * l;
  reference.y += std::cos(reference.yaw) * l;
  reference.l = l;
  return reference;
}

// The final sample may be closer than slice_resolution after endpoint
// completion. Do not convert stations to indices by rounding a uniform grid.
template <class Points>
size_t NearestStationIndex(const Points& points, double station) {
  auto upper = std::lower_bound(points.begin(), points.end(), station,
      [](const auto& point, double s) { return point.s < s; });
  if (upper == points.begin()) return 0;
  if (upper == points.end()) return points.size() - 1;
  const size_t hi = static_cast<size_t>(upper - points.begin());
  return station - points[hi - 1].s <= points[hi].s - station ? hi - 1 : hi;
}

// 占用点：从障碍物地图（稠密栅格 / 稀疏 cell / 连通 region）统一提取出的世界坐标点。
struct OccupiedPoint {
  double x = 0.0;
  double y = 0.0;
  double anchor_x = 0.0;
  double anchor_y = 0.0;
  double anchor_yaw = 0.0;
  double anchor_half_width = 0.0;
  bool has_anchor = false;
  bool continuous_boundary = false;
};

// 计算栅格 cell 中心的世界坐标（与 obstacle_analyzer 中的实现保持一致）。
Pose ComputeCellCenter(const ObstacleMapContext& map, int row, int col) {
  Pose center;
  const double local_x = (static_cast<double>(col) + 0.5) * map.resolution;
  const double local_y = (static_cast<double>(row) + 0.5) * map.resolution;
  const double cos_yaw = std::cos(map.origin.yaw);
  const double sin_yaw = std::sin(map.origin.yaw);
  center.x = map.origin.x + cos_yaw * local_x - sin_yaw * local_y;
  center.y = map.origin.y + sin_yaw * local_x + cos_yaw * local_y;
  center.yaw = map.origin.yaw;
  return center;
}

// 计算连通 region 中心（优先用 boundary 多边形质心，否则用 region.center）。
Pose ComputeRegionCenter(const ObstacleMapRegion& region) {
  if (region.boundary.points.empty()) {
    return region.center;
  }
  Pose center;
  for (const auto& point : region.boundary.points) {
    center.x += point.x;
    center.y += point.y;
  }
  const double count = static_cast<double>(region.boundary.points.size());
  center.x /= count;
  center.y /= count;
  center.yaw = region.center.yaw;
  return center;
}

// 从障碍物地图统一提取占用点。支持 region / cell / dense grid 三种输入，
// 受 occupancy_threshold 阈值过滤，并受 max_map_points 数量护栏限制。
std::vector<OccupiedPoint> CollectOccupiedPoints(
    const ObstacleMapContext& map,
    double occupancy_threshold,
    int max_map_points) {
  std::vector<OccupiedPoint> points;
  if (!map.obstacle_map_valid) {
    return points;
  }

  const bool limit_enabled = max_map_points > 0;
  bool collected_region = false;
  auto reached_limit = [&]() {
    return limit_enabled && static_cast<int>(points.size()) >= max_map_points;
  };

  // 1) 连通 region
  for (const auto& region : map.occupied_regions) {
    if (reached_limit()) {
      return points;
    }
    if (!region.occupied ||
        region.occupancy_probability < occupancy_threshold) {
      continue;
    }
    collected_region = true;
    // Preserve rectangular region extent. Using only its centroid turns a
    // continuous row of 1.2 m barriers into isolated zero-length slices and
    // forces the road boundary to participate in recognition. Boundary
    // vertices provide the longitudinal start/end and inner obstacle face.
    if (!region.boundary.points.empty() ||
        (region.length > 1e-3 && region.width > 1e-3)) {
      const Pose center = ComputeRegionCenter(region);
      std::vector<std::pair<double, double>> vertices;
      if (!region.boundary.points.empty()) {
        vertices.reserve(region.boundary.points.size());
        for (const auto& point : region.boundary.points) {
          vertices.push_back({point.x, point.y});
        }
      } else {
        // Some upstream producers (including the closed-loop water-barrier
        // scenarios) provide an oriented box but leave boundary.points empty.
        // Reconstruct its physical rectangle before extracting the corridor.
        const double c = std::cos(region.center.yaw);
        const double s = std::sin(region.center.yaw);
        const double half_length = region.length * 0.5;
        const double half_width = region.width * 0.5;
        const double longitudinal[] = {
            half_length, half_length, -half_length, -half_length};
        const double lateral[] = {
            half_width, -half_width, -half_width, half_width};
        vertices.reserve(4);
        for (int corner = 0; corner < 4; ++corner) {
          vertices.push_back({
              region.center.x + longitudinal[corner] * c -
                  lateral[corner] * s,
              region.center.y + longitudinal[corner] * s +
                  lateral[corner] * c});
        }
      }
      // Densify polygon edges instead of using only rectangle corners. Sparse
      // corners leave most longitudinal slices unconstrained and make the
      // extracted boundary alternate between obstacle and road limits.
      constexpr double kBoundarySampleStep = 0.15;
      for (size_t edge = 0; edge < vertices.size(); ++edge) {
        const auto& a = vertices[edge];
        const auto& b = vertices[(edge + 1) % vertices.size()];
        const double edge_length =
            std::hypot(b.first - a.first, b.second - a.second);
        const int samples = std::max(
            1, static_cast<int>(std::ceil(edge_length /
                                         kBoundarySampleStep)));
        for (int sample = 0; sample < samples; ++sample) {
          if (reached_limit()) {
            return points;
          }
          const double ratio =
              static_cast<double>(sample) / static_cast<double>(samples);
          points.push_back({
              a.first + ratio * (b.first - a.first),
              a.second + ratio * (b.second - a.second),
              center.x,
              center.y,
              region.center.yaw,
              region.width * 0.5,
              true,
              true});
        }
      }
    } else {
      const Pose center = ComputeRegionCenter(region);
      points.push_back({center.x, center.y});
    }
  }

  // Regions are the connected/contour representation of the same underlying
  // occupied cells. Do not add their sparse/grid samples again, otherwise the
  // cell centres and inflation can pull a clean rectangle boundary inward and
  // reintroduce point-wise saw teeth. Cells/grid remain the fallback when no
  // valid region is available (for example the scattered-obstacle scenario).
  if (collected_region) {
    return points;
  }

  // 2) 稀疏 cell
  for (const auto& cell : map.occupied_cells) {
    if (reached_limit()) {
      return points;
    }
    if (cell.unknown) {
      continue;
    }
    if (!cell.occupied && cell.occupancy_probability < occupancy_threshold) {
      continue;
    }
    if (cell.has_world_position) {
      points.push_back({cell.x, cell.y});
    } else {
      const Pose center = ComputeCellCenter(map, cell.row, cell.col);
      points.push_back({center.x, center.y});
    }
  }

  // 3) 稠密栅格（OccupancyGrid 语义：-1 未知，0 空闲，100 占用）
  const size_t grid_size =
      (map.width > 0 && map.height > 0)
          ? static_cast<size_t>(map.width) * static_cast<size_t>(map.height)
          : 0;
  const bool dense_grid_ready =
      grid_size > 0 && map.resolution > 0.0 &&
      map.occupancy_grid.size() >= grid_size;

  if (dense_grid_ready) {
    for (int row = 0; row < map.height && !reached_limit(); ++row) {
      for (int col = 0; col < map.width && !reached_limit(); ++col) {
        const size_t index =
            static_cast<size_t>(row) * static_cast<size_t>(map.width) +
            static_cast<size_t>(col);
        const int value = map.occupancy_grid[index];
        if (value < 0) {
          continue;
        }
        const double prob =
            std::max(0.0, std::min(1.0, static_cast<double>(value) / 100.0));
        if (prob < occupancy_threshold) {
          continue;
        }
        const Pose center = ComputeCellCenter(map, row, col);
        points.push_back({center.x, center.y});
      }
    }
  }

  return points;
}

// 点到线段最短距离。
double DistancePointToSegment(double px, double py, double ax, double ay,
                              double bx, double by) {
  const double abx = bx - ax;
  const double aby = by - ay;
  const double apx = px - ax;
  const double apy = py - ay;
  const double ab_len2 = abx * abx + aby * aby;
  double t = ab_len2 > 1e-12 ? (apx * abx + apy * aby) / ab_len2 : 0.0;
  t = std::max(0.0, std::min(1.0, t));
  return std::hypot(ax + t * abx - px, ay + t * aby - py);
}

// 射线法判断点是否在多边形内。
bool PointInPolygon(double px, double py, const std::vector<Pose>& poly) {
  bool inside = false;
  const size_t n = poly.size();
  for (size_t i = 0, j = n - 1; i < n; j = i++) {
    const double xi = poly[i].x, yi = poly[i].y;
    const double xj = poly[j].x, yj = poly[j].y;
    if (((yi > py) != (yj > py)) &&
        (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi)) {
      inside = !inside;
    }
  }
  return inside;
}

// 占用 cell 与离散障碍物列表交叉校验：判断占用点 (px,py) 是否被任一
// 被跟踪的离散障碍物佐证——落在障碍物多边形内、或距多边形边/顶点/
// 质心不超过 threshold。未被任何障碍物佐证的点视为栅格噪点。
bool IsCorroboratedByObstacles(double px, double py,
                               const std::vector<ObstacleInfo>& obstacles,
                               double threshold) {
  for (const auto& obs : obstacles) {
    const std::vector<Pose>& poly = obs.obstacle_polygon.points;
    if (poly.size() >= 3) {
      if (PointInPolygon(px, py, poly)) {
        return true;
      }
      for (size_t i = 0; i < poly.size(); ++i) {
        const Pose& a = poly[i];
        const Pose& b = poly[(i + 1) % poly.size()];
        if (DistancePointToSegment(px, py, a.x, a.y, b.x, b.y) <= threshold) {
          return true;
        }
      }
    } else if (!poly.empty()) {
      for (const Pose& v : poly) {
        if (std::hypot(px - v.x, py - v.y) <= threshold) {
          return true;
        }
      }
    } else if (std::hypot(px - obs.obstacle_pose.x,
                          py - obs.obstacle_pose.y) <= threshold) {
      // 无多边形：退化到质心距离。
      return true;
    }
  }
  return false;
}

// 自车 footprint 剔除：判断世界坐标点 (px,py) 是否落在自车车体框内。
// 车辆参考点为后轴（wheelbase = length - front_overhang - rear_overhang）。
// 车体系下 u=纵向（车头为正）、v=横向（左正右负）；车体纵向范围
// [-rear_overhang, length - rear_overhang]，横向 [-width/2, width/2]，四周
// 外扩 margin 以覆盖近场地面反射。尺寸无效时返回 false（不剔除），
// 避免退化框误删。
bool IsInsideEgoFootprint(double px, double py, const VehicleState& vehicle,
                          double margin) {
  if (vehicle.vehicle_length <= 0.5 || vehicle.vehicle_width <= 0.2) {
    return false;
  }
  const double dx = px - vehicle.x;
  const double dy = py - vehicle.y;
  const double cos_yaw = std::cos(vehicle.yaw);
  const double sin_yaw = std::sin(vehicle.yaw);
  const double u = cos_yaw * dx + sin_yaw * dy;    // 纵向，车头为正
  const double v = -sin_yaw * dx + cos_yaw * dy;   // 横向，左正右负
  const double rear_overhang = std::max(0.0, vehicle.vehicle_rear_overhang);
  const double u_min = -rear_overhang - margin;
  const double u_max = (vehicle.vehicle_length - rear_overhang) + margin;
  const double v_max = vehicle.vehicle_width * 0.5 + margin;
  return u >= u_min && u <= u_max && std::abs(v) <= v_max;
}

}  // namespace

namespace detail {

double ReferenceHistoryWeight(const std::vector<PathPoint>& history,
                              double station, double transition_length) {
  if (history.size() < 2 || station <= history.front().s ||
      station >= history.back().s) return 0.0;
  const double t = std::clamp(std::min(station - history.front().s,
                                      history.back().s - station) /
                                 std::max(0.1, transition_length), 0.0, 1.0);
  return t*t*t*(10.0 + t*(-15.0 + 6.0*t));
}

bool SmoothConstrainedReferenceOffsets(
    const std::vector<double>& stations, const std::vector<double>& targets,
    const std::vector<double>& lower, const std::vector<double>& upper,
    const std::vector<bool>& fixed, std::vector<double>* offsets,
    double maximum_second_derivative, const std::vector<double>* initial,
    const char** failure, int projection_iterations) {
  if (failure) *failure = "none";
  const auto reject = [&](const char* reason) {
    if (failure) *failure = reason;
    return false;
  };
  const size_t n = stations.size();
  if (!offsets || n < 2 || targets.size() != n || lower.size() != n ||
      upper.size() != n || fixed.size() != n ||
      (initial && initial->size() != n) || projection_iterations <= 0)
    return reject("reference_solver_invalid_input");
  // Positive definite quadratic: data fidelity + squared second divided
  // differences. Fixed points are part of this solve, never overwritten later.
  std::vector<std::vector<double>> h(n, std::vector<double>(n, 0.0));
  constexpr double data_weight = 0.005;
  *offsets = targets;
  for (size_t i = 0; i < n; ++i) {
    if (!std::isfinite(stations[i]) || !std::isfinite(targets[i]) ||
        !std::isfinite(lower[i]) || !std::isfinite(upper[i]) ||
        (i && stations[i] <= stations[i-1])) return reject("reference_solver_invalid_input");
    if (lower[i] > upper[i]) return reject("reference_bounds_conflict");
    if (fixed[i] && (targets[i] < lower[i] - 1e-6 ||
                     targets[i] > upper[i] + 1e-6))
      return reject("reference_fixed_bounds_conflict");
    const double seed = initial && !fixed[i] ? (*initial)[i] : targets[i];
    if (!std::isfinite(seed)) return reject("reference_solver_invalid_input");
    (*offsets)[i] = std::clamp(seed, lower[i], upper[i]);
    h[i][i] = data_weight;
  }
  for (size_t i = 1; i + 1 < n; ++i) {
    const double a = stations[i] - stations[i-1];
    const double b = stations[i+1] - stations[i];
    // 0.2 m normalisation preserves the existing smoothing strength on the
    // usual grid, while short terminal intervals receive their true weight.
    const double scale = 0.04 / (0.5 * (a+b));
    const double c[3] = {scale/a, -scale*(1/a+1/b), scale/b};
    for (size_t j = 0; j < 3; ++j)
      for (size_t k = 0; k < 3; ++k) h[i+j-1][i+k-1] += c[j]*c[k];
  }
  // A retry starts from a validated historical/current feasible seed and
  // projects constraints directly; do not erase it by re-solving the same
  // soft objective that produced the unsuccessful first projection.
  bool converged = initial != nullptr;
  for (int iteration = 0; !initial && iteration < 20000; ++iteration) {
    double change = 0.0;
    for (size_t i = 0; i < n; ++i) {
      if (fixed[i]) continue;
      double rhs = data_weight * targets[i];
      for (size_t j = i > 2 ? i-2 : 0; j < std::min(n, i+3); ++j)
        if (j != i) rhs -= h[i][j] * (*offsets)[j];
      const double next = std::clamp(rhs/h[i][i], lower[i], upper[i]);
      change = std::max(change, std::abs(next-(*offsets)[i]));
      (*offsets)[i] = next;
    }
    if (change < 1e-7) { converged = true; break; }
  }
  if (!converged) return reject("reference_smoothing_not_converged");
  if (std::isinf(maximum_second_derivative) && maximum_second_derivative > 0) return true;
  if (!std::isfinite(maximum_second_derivative) || maximum_second_derivative <= 0.0)
    return reject("reference_solver_invalid_input");
  if (initial) {
    // Feasibility retry with scaled linear constraints and a banded ADMM
    // solve. Cyclic clipping can stall at box corners, especially at a short
    // last station interval; dual corrections retain the other constraints.
    struct Row { std::vector<size_t> index; std::vector<double> c; double lo, hi; };
    std::vector<int> free_index(n,-1);
    size_t count=0;
    for (size_t i=0; i<n; ++i) if (!fixed[i]) free_index[i]=count++;
    std::vector<Row> rows;
    for (size_t i=0; i<n; ++i) if (!fixed[i])
      rows.push_back({{static_cast<size_t>(free_index[i])},{1.0},lower[i],upper[i]});
    for (size_t i=1; i+1<n; ++i) {
      const double a=stations[i]-stations[i-1], b=stations[i+1]-stations[i];
      const double average=0.5*(a+b);
      const double c[3]={1/a/average,(-1/a-1/b)/average,1/b/average};
      Row row; double constant=0, norm2=0;
      for (size_t j=0; j<3; ++j) {
        const size_t k=i+j-1;
        if (fixed[k]) constant+=c[j]*targets[k];
        else { row.index.push_back(free_index[k]); row.c.push_back(c[j]); norm2+=c[j]*c[j]; }
      }
      if (norm2<1e-12) {
        if (std::abs(constant)>maximum_second_derivative+1e-6)
          return reject("reference_fixed_difference_conflict");
        continue;
      }
      const double norm=std::sqrt(norm2);
      for (auto& c : row.c) c/=norm;
      row.lo=(-maximum_second_derivative-constant)/norm;
      row.hi=(maximum_second_derivative-constant)/norm;
      rows.push_back(std::move(row));
    }
    if (!count) return true;
    constexpr double rho=10.0;
    std::vector<std::vector<double>> factor(count,std::vector<double>(count,0));
    for (size_t i=0; i<count; ++i) factor[i][i]=1;
    for (const auto& row : rows)
      for (size_t j=0; j<row.index.size(); ++j)
        for (size_t k=0; k<row.index.size(); ++k)
          factor[row.index[j]][row.index[k]]+=rho*row.c[j]*row.c[k];
    // Each row touches at most three adjacent free variables: bandwidth 2.
    for (size_t i=0; i<count; ++i) {
      for (size_t j=i>2?i-2:0; j<=i; ++j) {
        double value=factor[i][j];
        for (size_t k=i>2?i-2:0; k<j; ++k) value-=factor[i][k]*factor[j][k];
        factor[i][j]=i==j?std::sqrt(std::max(1e-12,value)):value/factor[j][j];
      }
    }
    std::vector<double> seed(count), x(count), z(rows.size()), dual(rows.size(),0), rhs(count);
    for (size_t i=0; i<n; ++i) if (!fixed[i]) seed[free_index[i]]=(*offsets)[i];
    x=seed;
    const auto evaluate=[&](const Row& row) {
      double value=0;
      for (size_t j=0; j<row.index.size(); ++j) value+=row.c[j]*x[row.index[j]];
      return value;
    };
    for (size_t i=0; i<rows.size(); ++i) z[i]=std::clamp(evaluate(rows[i]),rows[i].lo,rows[i].hi);
    for (int iteration=0; iteration<projection_iterations; ++iteration) {
      rhs=seed;
      for (size_t i=0; i<rows.size(); ++i)
        for (size_t j=0; j<rows[i].index.size(); ++j)
          rhs[rows[i].index[j]]+=rho*rows[i].c[j]*(z[i]-dual[i]);
      for (size_t i=0; i<count; ++i) {
        for (size_t j=i>2?i-2:0; j<i; ++j) rhs[i]-=factor[i][j]*rhs[j];
        rhs[i]/=factor[i][i];
      }
      for (size_t i=count; i-- >0;) {
        double value=rhs[i];
        for (size_t j=i+1; j<std::min(count,i+3); ++j) value-=factor[j][i]*x[j];
        x[i]=value/factor[i][i];
      }
      for (size_t i=0; i<rows.size(); ++i) {
        const double value=evaluate(rows[i]);
        z[i]=std::clamp(value+dual[i],rows[i].lo,rows[i].hi);
        dual[i]+=value-z[i];
      }
      for (size_t i=0; i<n; ++i) if (!fixed[i])
        (*offsets)[i]=std::clamp(x[free_index[i]],lower[i],upper[i]);
      bool feasible=true;
      for (size_t i=1; i+1<n; ++i) {
        const double a=stations[i]-stations[i-1], b=stations[i+1]-stations[i];
        const double second=(((*offsets)[i+1]-(*offsets)[i])/b-
            ((*offsets)[i]-(*offsets)[i-1])/a)/(0.5*(a+b));
        if (!std::isfinite(second) || std::abs(second)>maximum_second_derivative+1e-6) {
          feasible=false; break;
        }
      }
      if (feasible) return true;
    }
    return reject("reference_projection_not_converged");
  }
  // Project onto the intersection of the box/fixed-point constraints and
  // bounded divided differences. The soft objective alone cannot prevent a
  // kink where the first exit-hold point becomes fixed. World-space curvature
  // is still independently checked after reconstruction.
  for (int iteration = 0; iteration < projection_iterations; ++iteration) {
    double violation = 0.0;
    for (size_t i = 1; i + 1 < n; ++i) {
      const double a = stations[i]-stations[i-1];
      const double b = stations[i+1]-stations[i];
      const double c[3] = {1/a, -1/a-1/b, 1/b};
      double value = 0.0, denominator = 0.0;
      for (size_t j = 0; j < 3; ++j) {
        value += c[j]*(*offsets)[i+j-1];
        if (!fixed[i+j-1]) denominator += c[j]*c[j];
      }
      const double bound = maximum_second_derivative * 0.5*(a+b);
      const double excess = value-std::clamp(value, -bound, bound);
      violation = std::max(violation, std::abs(excess)/(0.5*(a+b)));
      if (std::abs(excess) <= 1e-9) continue;
      if (denominator < 1e-12) return reject("reference_fixed_difference_conflict");
      for (size_t j = 0; j < 3; ++j) {
        const size_t k = i+j-1;
        if (!fixed[k]) (*offsets)[k] = std::clamp(
            (*offsets)[k]-excess*c[j]/denominator, lower[k], upper[k]);
      }
    }
    if (violation <= 1e-6) return true;
  }
  return reject("reference_projection_not_converged");
}

const char* ValidateReferenceLocalCurvature(
    const std::vector<PathPoint>& points, double from_station,
    double curvature_limit) {
  for (size_t i = 1; i + 1 < points.size(); ++i) {
    if (points[i+1].s < from_station - 1e-6) continue;
    const auto& a = points[i-1];
    const auto& b = points[i];
    const auto& c = points[i+1];
    const double ab = std::hypot(b.x-a.x, b.y-a.y);
    const double bc = std::hypot(c.x-b.x, c.y-b.y);
    const double ac = std::hypot(c.x-a.x, c.y-a.y);
    const double denominator = ab*bc*ac;
    if (denominator < 1e-12) return "reference_degenerate_local_geometry";
    const double curvature = 2.0*((b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x)) /
                             denominator;
    if (!std::isfinite(curvature) || std::abs(curvature) > curvature_limit + 1e-6)
      return "reference_local_curvature_exceeded";
  }
  return "none";
}

bool InterpolateReferenceL(const std::vector<PathPoint>& points, double station,
                           double* lateral) {
  if (points.size() < 2 || !std::isfinite(station) ||
      station < points.front().s || station > points.back().s) return false;
  auto upper = std::lower_bound(points.begin(), points.end(), station,
      [](const PathPoint& point, double s) { return point.s < s; });
  if (upper == points.begin() || upper->s == station) {
    *lateral = upper->l;
  } else {
    const auto& a = *(upper - 1);
    const auto& b = *upper;
    const double ds = b.s - a.s;
    if (ds <= 1e-7) return false;
    *lateral = a.l + (station - a.s) / ds * (b.l - a.l);
  }
  return std::isfinite(*lateral);
}

const char* ProjectAndValidateReferenceGeometry(
    const std::vector<PathPoint>& points, const std::vector<PathPoint>& route,
    double slice_resolution, bool check_saved_coordinates,
    std::vector<PathPoint>* projected) {
  projected->clear();
  if (points.size() < 2) return "reference_insufficient_points";
  if (route.size() < 2) return "reference_projection_failed";
  for (size_t i = 0; i < points.size(); ++i) {
    auto point = points[i];
    if (!std::isfinite(point.x) || !std::isfinite(point.y) ||
        !std::isfinite(point.s) || !std::isfinite(point.l) ||
        !std::isfinite(point.yaw) || !std::isfinite(point.curvature))
      return "reference_nonfinite_coordinate";
    PathPoint reference;
    double lateral = 0.0;
    if (!ProjectToReference(route, point.x, point.y, &reference, &lateral, true))
      return "reference_projection_failed";
    if (reference.s > route.back().s + 1e-6)
      return "reference_route_coverage_unavailable";
    if (check_saved_coordinates &&
        (std::abs(reference.s - point.s) > 1e-5 ||
         std::abs(lateral - point.l) > 1e-5)) {
      const char* reason = std::abs(reference.s - point.s) > 1e-5
          ? "reference_station_mismatch" : "reference_lateral_mismatch";
      LOG(WARNING) << "[ReferenceGeometry] failure=" << reason
                   << " point_index=" << i << " saved_s=" << point.s
                   << " projected_s=" << reference.s << " saved_l=" << point.l
                   << " projected_l=" << lateral;
      return reason;
    }
    point.s = reference.s;
    point.l = lateral;
    if (!projected->empty()) {
      const auto& previous = projected->back();
      const double ds = point.s - previous.s;
      const double saved_ds = points[i].s - points[i - 1].s;
      if (ds <= 1e-7 || std::hypot(point.x - previous.x, point.y - previous.y) <= 1e-7 ||
          ds > std::max(0.1, 2.0 * slice_resolution) + 1e-5 ||
          std::abs(point.l - previous.l) > std::max(0.25, 2.0 * ds) ||
          (check_saved_coordinates &&
           (saved_ds <= 1e-7 || saved_ds > std::max(0.1, 2.0 * slice_resolution) + 1e-5 ||
            std::abs(points[i].l - points[i - 1].l) > std::max(0.25, 2.0 * saved_ds))))
        return "reference_discontinuous_or_unordered";
    }
    projected->push_back(point);
  }
  return "none";
}

}  // namespace detail

SliceBasedNarrowPassageDetector::SliceBasedNarrowPassageDetector(
    const NarrowPassageDetectorConfig& config)
    : config_(config) {
  config_.enter_confirm_frames = std::max(1, config_.enter_confirm_frames);
  config_.enter_max_missing_frames = std::max(0, config_.enter_max_missing_frames);
  config_.boundary_hold_frames = std::max(0, config_.boundary_hold_frames);
  config_.entry_confirm_frames = std::max(1, config_.entry_confirm_frames);
  config_.entry_min_connection_length =
      std::max(0.1, config_.entry_min_connection_length);
  config_.entry_degenerate_connection_length =
      std::max(0.05, config_.entry_degenerate_connection_length);
  config_.entry_pair_max_s_gap =
      std::max(config_.slice_resolution, config_.entry_pair_max_s_gap);
  LOG(INFO) << "[NarrowBridgeConfig]"
            << " enabled=" << config_.enable_sparse_gap_bridge
            << ", aggregation=" << config_.slice_aggregation_enabled
            << ", max_s_gap=" << config_.bridge_max_longitudinal_gap
            << ", max_l_jump=" << config_.bridge_max_lateral_jump
            << ", side_deadband=" << config_.bridge_side_deadband
            << ", max_virtual_ratio=" << config_.bridge_max_virtual_ratio
            << ", hold_frames=" << config_.boundary_hold_frames
            << ", enter_confirm=" << config_.enter_confirm_frames
            << ", enter_max_missing=" << config_.enter_max_missing_frames
            << ", kinematic_fail_confirm=" << config_.kinematic_fail_confirm_frames
            << ", kinematic_recover_confirm=" << config_.kinematic_recover_confirm_frames
            << ", road_boundary_filter=" << config_.enable_road_boundary_filter
            << ", road_boundary_margin=" << config_.road_boundary_margin
            << ", near_field_filter="
            << config_.enable_near_field_uncorroborated_filter
            << ", near_field_excl_dist="
            << config_.near_field_exclusion_distance
            << ", near_field_corroborate_dist="
            << config_.near_field_corroborate_distance
            << ", narrow_free_threshold_ratio="
            << config_.narrow_free_threshold_ratio
            << ", entry_approach=" << config_.narrow_approach_distance
            << ", entry_confirm_frames=" << config_.entry_confirm_frames
            << ", entry_min_connection=" << config_.entry_min_connection_length
            << ", entry_pair_gap=" << config_.entry_pair_max_s_gap;
}

double SliceBasedNarrowPassageDetector::LateralOffsetToSlice(
    const SlicePoint& slice, double x, double y) {
  const double dx = x - slice.x;
  const double dy = y - slice.y;
  // 左正右负：以切片航向的左法向为正方向。
  return -std::sin(slice.yaw) * dx + std::cos(slice.yaw) * dy;
}

std::vector<SliceBasedNarrowPassageDetector::SlicePoint>
SliceBasedNarrowPassageDetector::BuildSlices(
    const LocalRouteContext& route_context) const {
  std::vector<SlicePoint> slices;

  const auto& points = route_context.local_reference_points;
  if (points.size() < 2 || config_.slice_resolution <= 0.0) {
    return slices;
  }

  // 检测范围 s ∈ [matched_s, min(matched_s + lookahead, 参考线末端 s)]（文档 §6）。
  // Retain the corridor behind the reference match until the complete vehicle
  // footprint (including its rear) has cleared the exit.
  constexpr double kRearClearanceDistance = 5.0;
  const double start_s = std::max(route_context.matched_s -
                                      kRearClearanceDistance,
                                  points.front().s);
  const double end_s = std::min(
      route_context.matched_s + config_.lookahead_distance, points.back().s);
  if (end_s <= start_s) {
    return slices;
  }

  size_t seg = 0;
  for (double s = start_s; s <= end_s + 1e-6; s += config_.slice_resolution) {
    // 找到包含 s 的参考线段 [points[seg], points[seg + 1]]。
    while (seg + 1 < points.size() && points[seg + 1].s < s) {
      ++seg;
    }
    const auto& p_a = points[seg];
    const auto& p_b = points[std::min(seg + 1, points.size() - 1)];

    SlicePoint slice;
    slice.s = s;
    const double ds = p_b.s - p_a.s;
    if (ds > 1e-6) {
      const double t = std::max(0.0, std::min(1.0, (s - p_a.s) / ds));
      slice.x = p_a.x + t * (p_b.x - p_a.x);
      slice.y = p_a.y + t * (p_b.y - p_a.y);
      // 航向用相邻点连线方向，避免角度插值的环绕问题。
      slice.yaw = std::atan2(p_b.y - p_a.y, p_b.x - p_a.x);
    } else {
      slice.x = p_a.x;
      slice.y = p_a.y;
      slice.yaw = p_a.yaw;
    }
    slices.push_back(slice);
  }

  // Sample the actual covered end, not an extrapolated copy of the last
  // boundary. All road/occupancy queries below include this terminal slice.
  if (!slices.empty() && end_s - slices.back().s > 1e-6) {
    PathPoint endpoint;
    if (ReferenceAtS(points, end_s, &endpoint)) {
      SlicePoint slice;
      slice.s = endpoint.s;
      slice.x = endpoint.x;
      slice.y = endpoint.y;
      slice.yaw = endpoint.yaw;
      slices.push_back(slice);
    }
  }

  return slices;
}

void SliceBasedNarrowPassageDetector::QueryRoadBoundary(
    const RoadWidthContext& road_width_context,
    double* left_boundary_l,
    double* right_boundary_l) const {
  // v1：用 RoadWidthContext 的左右可用宽度作为道路可行驶半宽度。
  // 无有效道路宽度时退化为横向搜索范围（仅由障碍物决定可通行宽度）。
  if (road_width_context.road_width_valid) {
    *left_boundary_l = std::max(0.0, road_width_context.left_available_width);
    *right_boundary_l = -std::max(0.0, road_width_context.right_available_width);
  } else {
    *left_boundary_l = config_.lateral_search_range;
    *right_boundary_l = -config_.lateral_search_range;
  }
}

SliceBasedNarrowPassageDetector::SliceWidthInfo
SliceBasedNarrowPassageDetector::ComputeSliceWidth(
    double s,
    double road_width,
    double left_boundary_l,
    double right_boundary_l,
    double left_obstacle_min_l,
    double right_obstacle_max_l,
    bool has_obstacle,
    double vehicle_required_width,
    bool use_exit_hysteresis) const {
  SliceWidthInfo info;
  info.s = s;
  info.road_width = road_width;
  info.has_obstacle = has_obstacle;

  // 左侧可用宽度：道路左边界与最近左障碍物（膨胀后）取更小者（文档 §9）。
  double left_available = left_boundary_l;
  if (left_obstacle_min_l < std::numeric_limits<double>::max()) {
    left_available = std::min(left_boundary_l, left_obstacle_min_l);
  }
  // 右侧可用宽度：道路右边界与最近右障碍物（膨胀后）取更靠外者，再取绝对值。
  double right_available = right_boundary_l;
  if (right_obstacle_max_l > -std::numeric_limits<double>::max()) {
    right_available = std::max(right_boundary_l, right_obstacle_max_l);
  }

  info.left_available_width = std::max(0.0, left_available);
  info.right_available_width = std::max(0.0, -right_available);
  info.available_width =
      info.left_available_width + info.right_available_width;

  const bool left_limited_by_obstacle =
      left_obstacle_min_l < std::numeric_limits<double>::max() &&
      left_obstacle_min_l < left_boundary_l;
  const bool right_limited_by_obstacle =
      right_obstacle_max_l > -std::numeric_limits<double>::max() &&
      right_obstacle_max_l > right_boundary_l;

  // 是否由道路边界参与压缩：至少一侧可用空间由道路边界决定。
  info.boundary_limited =
      !left_limited_by_obstacle || !right_limited_by_obstacle;

  // 状态判定（文档 §11）。
  // 修复 §2：confirmed_narrow 时使用滞回阈值，避免单帧宽度略超阈值导致段整体消失。
  const double width_ratio =
      info.available_width / std::max(0.1, vehicle_required_width);
  const double free_threshold = use_exit_hysteresis
                                    ? config_.narrow_free_threshold_ratio *
                                          config_.narrow_exit_hysteresis_ratio
                                    : config_.narrow_free_threshold_ratio;
  if (width_ratio < 1.0) {
    info.state = SliceState::BLOCKED;
  } else if (width_ratio <= free_threshold) {
    info.state = SliceState::NARROW;
  } else {
    info.state = SliceState::FREE;
  }
  return info;
}

std::vector<SliceBasedNarrowPassageDetector::NarrowSegment>
SliceBasedNarrowPassageDetector::ExtractSegments(
    const std::vector<SliceWidthInfo>& width_infos) const {
  std::vector<NarrowSegment> segments;
  const int n = static_cast<int>(width_infos.size());
  if (n == 0) {
    return segments;
  }

  int i = 0;
  while (i < n) {
    if (width_infos[i].state == SliceState::FREE) {
      ++i;
      continue;
    }

    // 从第一个非 FREE 切片开始，向后扩展；期间遇到的 FREE 间隙若小于
    // gap_merge_threshold 则合并（文档 §10.2 零散障碍物处理）。
    const int start = i;
    int last_narrow = i;
    bool merged_scattered_gap = false;
    int k = i + 1;
    while (k < n) {
      if (width_infos[k].state != SliceState::FREE) {
        last_narrow = k;
        ++k;
        continue;
      }
      // 找到下一个非 FREE 切片，判断间隙是否可合并。
      int next = k;
      while (next < n && width_infos[next].state == SliceState::FREE) {
        ++next;
      }
      if (next >= n) {
        break;
      }
      const double gap =
          width_infos[next].s - width_infos[last_narrow].s;
      // A scattered corridor consists of several short obstacle pairs with
      // real traversable spaces between them. Keep all pairs in the current
      // observation window as one logical passage, but do not fill their
      // physical boundary values across those spaces. The smaller configured
      // threshold continues to handle sampling holes in continuous rows.
      constexpr double kScatteredGroupMergeDistance = 3.5;
      const bool obstacle_groups =
          width_infos[last_narrow].has_obstacle &&
          width_infos[next].has_obstacle;
      const double merge_threshold = obstacle_groups
          ? std::max(config_.gap_merge_threshold,
                     kScatteredGroupMergeDistance)
          : config_.gap_merge_threshold;
      if (gap <= merge_threshold) {
        // A physical opening of roughly one metre is a defining feature of a
        // scattered group. Do not let the 0.2 m slice phase move this test
        // above/below the ordinary gap-closing threshold from frame to frame.
        constexpr double kMinimumScatteredPhysicalGap = 0.75;
        merged_scattered_gap = merged_scattered_gap ||
                               (obstacle_groups &&
                                gap > kMinimumScatteredPhysicalGap);
        last_narrow = next;
        k = next + 1;
      } else {
        break;
      }
    }

    // 汇总 [start, last_narrow] 区间的窄通道段统计（仅统计非 FREE 切片）。
    // 修复 §1：用分位数代替纯 min，滤除单帧边缘切片对聚合值的拉偏。
    NarrowSegment segment;
    segment.start_s = width_infos[start].s;
    segment.end_s = width_infos[last_narrow].s;
    segment.length = segment.end_s - segment.start_s;
    segment.min_available_width = std::numeric_limits<double>::max();
    segment.passable = true;
    constexpr double kWidthEqualityTolerance = 1e-6;

    // 收集段内所有非 FREE 切片的宽度值，用于分位数计算。
    std::vector<double> left_values;
    std::vector<double> right_values;
    left_values.reserve(last_narrow - start + 1);
    right_values.reserve(last_narrow - start + 1);

    for (int j = start; j <= last_narrow; ++j) {
      const auto& w = width_infos[j];
      if (w.state == SliceState::FREE) {
        continue;
      }
      left_values.push_back(w.left_available_width);
      right_values.push_back(w.right_available_width);
      // 通道形成原因应由真正的瓶颈切片决定。
      if (w.available_width <
          segment.min_available_width - kWidthEqualityTolerance) {
        segment.min_available_width = w.available_width;
        segment.has_obstacle = w.has_obstacle;
        segment.boundary_limited = w.boundary_limited;
      } else if (std::abs(
                     w.available_width - segment.min_available_width) <=
                 kWidthEqualityTolerance) {
        segment.has_obstacle = segment.has_obstacle || w.has_obstacle;
        segment.boundary_limited =
            segment.boundary_limited || w.boundary_limited;
      }
      segment.road_width = std::max(segment.road_width, w.road_width);
      segment.passable = segment.passable && (w.state != SliceState::BLOCKED);
    }

    // 分位数聚合：percentile=0.0 等价于 min，0.1 = p10，0.5 = 中位数。
    auto percentile_value = [](std::vector<double>& values, double p) {
      if (values.empty()) return std::numeric_limits<double>::max();
      std::sort(values.begin(), values.end());
      const double idx = p * static_cast<double>(values.size() - 1);
      const size_t lo = static_cast<size_t>(std::floor(idx));
      const size_t hi = static_cast<size_t>(std::ceil(idx));
      if (lo == hi) return values[lo];
      const double frac = idx - static_cast<double>(lo);
      return values[lo] * (1.0 - frac) + values[hi] * frac;
    };
    const double pct = std::max(0.0, std::min(1.0, config_.segment_width_percentile));
    segment.min_left_width = percentile_value(left_values, pct);
    segment.min_right_width = percentile_value(right_values, pct);
    // available_width 保留纯 min 用于安全判定（geometry_passable），
    // 但 left/right 用分位数以稳定中心线偏移。
    if (segment.min_available_width == std::numeric_limits<double>::max()) {
      segment.min_available_width = 0.0;
    }

    // NarrowSegment intentionally stays a private compact POD. A negative
    // internal road-width value marks that this logical segment spans at
    // least one real scattered gap; consumers restore the physical magnitude
    // before publishing it.
    if (merged_scattered_gap) {
      segment.road_width = -std::abs(segment.road_width);
    }

    // Preserve pre-admission candidates, including isolated zero-length slices.
    // A confirmed passage uses positive support, not the entry length gate.
    segments.push_back(segment);

    i = std::max(last_narrow + 1, k);
  }

  return segments;
}

NarrowReason SliceBasedNarrowPassageDetector::ClassifyReason(
    const NarrowSegment& segment) const {
  if (segment.has_obstacle) {
    // 连续障碍物段（有一定长度）视为连续障碍物窄通道，否则视为零散障碍物。
    // A short obstacle-induced constriction is scattered even when its open
    // side is capped by the road boundary. Testing boundary_limited first
    // incorrectly classified every one-sided isolated obstacle as a mixed
    // road-boundary corridor.
    if (segment.road_width < 0.0 ||
        segment.length < config_.short_segment_classification_length) {
      return NarrowReason::SCATTERED_OBSTACLE_NARROW;
    }
    return segment.boundary_limited
               ? NarrowReason::ROAD_BOUNDARY_AND_OBSTACLE_NARROW
               : NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
  }
  return NarrowReason::ROAD_BOUNDARY_NARROW;
}

void SliceBasedNarrowPassageDetector::ResetPassageHistory(const char* reason) {
  LOG(INFO) << "[SceneCandidateReset] reason=" << reason;
  enter_count_ = enter_missing_count_ = exit_count_ = 0;
  confirmed_narrow_ = false;
  scene_candidate_ = SceneCandidate();
  pending_scene_candidate_ = SceneCandidate();
  pending_scene_frames_ = 0;
  last_confirmed_info_ = NarrowPassageInfo();
  entry_candidate_valid_ = entry_trajectory_locked_ = history_centerline_valid_ = false;
  entry_candidate_frames_ = history_hold_frames_ = 0;
  entry_candidate_source_ = EntrySource::None;
  locked_entry_centerline_.clear();
  history_centerline_.clear();
  boundary_observations_.clear();
}

const char* SliceBasedNarrowPassageDetector::ValidateReferenceHistory(
    const VehicleState& vehicle, const LocalRouteContext& route,
    const ObstacleMapContext& map, const std::vector<SliceWidthInfo>& widths,
    std::vector<PathPoint>* projected) const {
  projected->clear();
  if (!std::isfinite(vehicle.vehicle_width) || vehicle.vehicle_width <= 0.0 ||
      !std::isfinite(vehicle.vehicle_length) || vehicle.vehicle_length <= 0.0)
    return "reference_vehicle_geometry_invalid";
  if (!history_centerline_valid_ || history_centerline_.size() < 2 ||
      !entry_trajectory_locked_ || !scene_candidate_.valid ||
      entry_route_id_ != route.global_path_id) return "no_matching_reference_history";
  // Age requests a refresh when a positive-length candidate can generate a
  // replacement. It does not invalidate a currently verified reference here.
  if (!map.obstacle_map_valid || !std::isfinite(map.resolution) || map.resolution <= 0.0 ||
      map.width <= 0 || map.height <= 0 || !std::isfinite(map.origin.x) ||
      !std::isfinite(map.origin.y) || !std::isfinite(map.origin.yaw) || widths.empty())
    return "reference_map_coverage_unavailable";
  const size_t grid_size = static_cast<size_t>(map.width) * map.height;
  if (!map.occupancy_grid.empty() && map.occupancy_grid.size() != grid_size)
    return "reference_map_grid_invalid";
  PathPoint gate, end;
  double lateral = 0.0;
  if (!ProjectToReference(route.local_reference_points, locked_entry_world_.x,
          locked_entry_world_.y, &gate, &lateral, true) ||
      !ProjectToReference(route.local_reference_points, scene_candidate_.end.x,
          scene_candidate_.end.y, &end, &lateral, true)) return "reference_projection_failed";
  if (route.matched_s > end.s + vehicle.vehicle_length)
    return "reference_passage_already_passed";
  const char* geometry = detail::ProjectAndValidateReferenceGeometry(
      history_centerline_, route.local_reference_points, config_.slice_resolution,
      false, projected);
  if (std::string(geometry) != "none") return geometry;
  const char* shape = detail::ValidateReferenceLocalCurvature(
      *projected, end.s, kReferenceExitCurvatureLimit);
  if (std::string(shape) != "none") return shape;
  bool gate_found = false;
  for (const auto& point : *projected) {
    if (std::hypot(point.x - locked_entry_world_.x, point.y - locked_entry_world_.y) <= 1e-5) {
      if (std::abs(std::atan2(std::sin(point.yaw - gate.yaw),
                             std::cos(point.yaw - gate.yaw))) > 0.05)
        return "reference_entry_endpoint_constraint";
      gate_found = true;
    }
  }
  if (!gate_found) return "reference_entry_endpoint_constraint";
  const double clip_s = std::max(route.local_reference_points.front().s, widths.front().s);
  if (projected->front().s < clip_s - 1e-6) {
    // Only discard already passed points, retaining the rear overhang and
    // the same ego margin used by the detector. Required rear coverage must
    // never be silently discarded to make a reference pass validation.
    const double rear_required_s = route.matched_s -
        std::max(0.0, vehicle.vehicle_rear_overhang) -
        std::max(0.0, config_.ego_footprint_margin);
    if (clip_s > rear_required_s + 1e-6 || clip_s >= projected->back().s - 1e-6)
      return "reference_rear_coverage_unavailable";
    auto upper = std::upper_bound(projected->begin(), projected->end(), clip_s,
        [](double s, const PathPoint& point) { return s < point.s; });
    if (upper == projected->begin() || upper == projected->end())
      return "reference_clip_failed";
    const auto& a = *(upper - 1);
    const auto& b = *upper;
    const double t = (clip_s - a.s) / (b.s - a.s);
    PathPoint first = a;
    first.x += t * (b.x - a.x);
    first.y += t * (b.y - a.y);
    first.yaw += t * std::atan2(std::sin(b.yaw - a.yaw), std::cos(b.yaw - a.yaw));
    first.curvature += t * (b.curvature - a.curvature);
    PathPoint reference;
    if (!ProjectToReference(route.local_reference_points, first.x, first.y,
            &reference, &first.l, true) || std::abs(reference.s - clip_s) > 1e-5)
      return "reference_clip_failed";
    first.s = reference.s;
    std::vector<PathPoint> trimmed{first};
    for (auto it = upper; it != projected->end(); ++it)
      if (it->s > first.s + 1e-6) trimmed.push_back(*it);
    LOG(INFO) << "[ReferenceHistoryClip] old_start_s=" << projected->front().s
              << " new_start_s=" << first.s << " rear_required_s=" << rear_required_s
              << " point_count=" << trimmed.size();
    *projected = std::move(trimmed);
  }
  const double half_required = 0.5 * (vehicle.vehicle_width + 0.1);
  const double c = std::cos(map.origin.yaw), s = std::sin(map.origin.yaw);
  // Check the complete reference and lateral clearance against the CURRENT
  // slice bounds. Sparse maps provide coverage metadata and occupied returns,
  // not a free-space certificate. Dense unknown cells explicitly reject reuse.
  for (size_t i = 0; i + 1 < projected->size(); ++i) {
    const auto& a = (*projected)[i];
    const auto& b = (*projected)[i + 1];
    const int samples = std::max(1, static_cast<int>(std::ceil(
        (b.s - a.s) / std::max(0.02, std::min(0.1, map.resolution)))));
    for (int j = 0; j <= samples; ++j) {
      const double t = static_cast<double>(j) / samples;
      const double station = a.s + t * (b.s - a.s);
      const double l = a.l + t * (b.l - a.l);
      if (station < widths.front().s - 1e-6 || station > widths.back().s + 1e-6)
        return "reference_slice_coverage_unavailable";
      auto upper = std::lower_bound(widths.begin(), widths.end(), station,
          [](const SliceWidthInfo& width, double value) { return width.s < value; });
      const size_t hi = upper == widths.end() ? widths.size() - 1 : upper - widths.begin();
      const size_t lo = hi > 0 && widths[hi].s > station + 1e-6 ? hi - 1 : hi;
      const double left = std::min(widths[lo].left_available_width, widths[hi].left_available_width);
      const double right = std::min(widths[lo].right_available_width, widths[hi].right_available_width);
      if (!std::isfinite(l) || l + half_required > left + 1e-6 ||
          l - half_required < -right - 1e-6) return "reference_current_boundary_intrusion";
      PathPoint reference;
      if (!ReferenceAtS(route.local_reference_points, station, &reference))
        return "reference_projection_failed";
      const int lateral_samples = std::max(1, static_cast<int>(std::ceil(
          2.0 * half_required / std::max(0.02, map.resolution))));
      for (int k = 0; k <= lateral_samples; ++k) {
        const double offset = -half_required + 2.0 * half_required * k / lateral_samples;
        const auto point = OffsetReference(reference, l + offset);
        const double dx = point.x - map.origin.x, dy = point.y - map.origin.y;
        const double gx = (c * dx + s * dy) / map.resolution;
        const double gy = (-s * dx + c * dy) / map.resolution;
        if (gx < 0 || gy < 0 || gx >= map.width || gy >= map.height)
          return "reference_map_coverage_unavailable";
        if (!map.occupancy_grid.empty() &&
            map.occupancy_grid[static_cast<size_t>(gy) * map.width + static_cast<size_t>(gx)] < 0)
          return "reference_map_unknown";
      }
    }
  }
  return "none";
}

NarrowPassageInfo SliceBasedNarrowPassageDetector::ApplyTemporalFilter(
    const NarrowPassageInfo& raw_info, bool raw_is_narrow) {
  // Raw evidence for the associated world-space segment only. Missing frames
  // pause entry accumulation; boundary estimates never count as observations.
  if (raw_is_narrow) {
    ++enter_count_;
    enter_missing_count_ = 0;
    exit_count_ = 0;
    if (enter_count_ >= config_.enter_confirm_frames) {
      confirmed_narrow_ = true;
    }
  } else {
    ++exit_count_;
    ++enter_missing_count_;
    if (!entry_trajectory_locked_) entry_candidate_frames_ = 0;
    if ((confirmed_narrow_ && exit_count_ >= config_.exit_confirm_frames) ||
        (!confirmed_narrow_ && enter_missing_count_ > config_.enter_max_missing_frames)) {
      ResetPassageHistory(confirmed_narrow_ ? "confirmed_exit" : "entry_missing_limit");
    }
  }

  LOG(INFO) << "[TemporalFilter] raw_narrow=" << raw_is_narrow
            << ", scene_raw=" << raw_is_narrow
            << ", scene_confirmed=" << confirmed_narrow_
            << ", enter_count=" << enter_count_ << "/" << config_.enter_confirm_frames
            << ", missing_count=" << enter_missing_count_ << "/" << config_.enter_max_missing_frames
            << ", exit_count=" << exit_count_ << "/" << config_.exit_confirm_frames
            << ", confirmed=" << confirmed_narrow_;

  // Temporal confirmation may debounce a passable channel classification,
  // but a deterministic geometry/kinematic failure is safety critical and
  // must be visible to scene selection in the current frame.
  if (raw_is_narrow && !raw_info.passable) {
    NarrowPassageInfo unsafe_info = raw_info;
    unsafe_info.is_narrow_passage = true;
    last_confirmed_info_ = unsafe_info;
    return unsafe_info;
  }

  if (confirmed_narrow_) {
    if (raw_is_narrow) {
      NarrowPassageInfo stable_info = raw_info;
      // A continuous barrier corridor naturally becomes shorter than the
      // classification threshold when only its tail remains in front of the
      // vehicle.  Keep its established identity instead of reporting a false
      // SCATTERED_OBSTACLE_NARROW transition at the exit.
      if (stable_info.narrow_reason ==
              NarrowReason::SCATTERED_OBSTACLE_NARROW &&
          last_confirmed_info_.narrow_reason ==
              NarrowReason::CONTINUOUS_OBSTACLE_NARROW &&
          stable_info.narrow_passage_id ==
              last_confirmed_info_.narrow_passage_id) {
        stable_info.narrow_reason =
            NarrowReason::CONTINUOUS_OBSTACLE_NARROW;
      }
      // A scattered corridor is defined by several physical obstacle groups.
      // Slice phase and partial visibility at a rectangle end must not change
      // that established identity to a mixed/continuous corridor for one
      // frame. ROAD_BOUNDARY_NARROW is deliberately excluded because it is a
      // genuine change of the constraining source.
      if (last_confirmed_info_.narrow_reason ==
              NarrowReason::SCATTERED_OBSTACLE_NARROW &&
          stable_info.narrow_reason !=
              NarrowReason::ROAD_BOUNDARY_NARROW &&
          stable_info.narrow_passage_id ==
              last_confirmed_info_.narrow_passage_id) {
        stable_info.narrow_reason =
            NarrowReason::SCATTERED_OBSTACLE_NARROW;
      }
      last_confirmed_info_ = stable_info;
    }
    NarrowPassageInfo result = last_confirmed_info_;
    result.is_narrow_passage = true;
    if (!raw_is_narrow) {
      // Classification may be held briefly; a missing current observation
      // must not republish the previous frame's path as newly validated.
      result.generated_centerline.clear();
      result.entry_path_ready = false;
      result.entry_observation_frames = 0;
      LOG(INFO) << "[ReferenceGeneration] scene_raw=0 scene_confirmed=1"
                << " reference_path_generated=0 point_count=0"
                << " generation_failure_reason=missing_current_segment history_reused=0";
    }
    return result;
  }

  // 未确认进入窄通道：暴露本帧宽度等信息用于调试，但对外不置位窄通道。
  NarrowPassageInfo result = raw_info;
  result.is_narrow_passage = false;
  result.passable = true;
  result.need_stop = false;
  return result;
}

void SliceBasedNarrowPassageDetector::AggregateSliceBoundaries(
    const std::vector<std::vector<double>>& slice_left_l_values,
    const std::vector<std::vector<double>>& slice_right_l_values,
    std::vector<SliceBoundarySupport>* slice_supports) const {
  const size_t n = slice_left_l_values.size();
  slice_supports->resize(n);

  // 序统计量离群剔除：不再对单点取极值，而是忽略每侧最极端的 m 个孤立
  // 占用点后取剩余点的极值。m = min(slice_face_outlier_rejection,
  // count - slice_min_support_points)，保证剔除后支持点数仍 >= 最小支持点数，
  // 不会因剔除而丢失可靠性判定。0 或点数不足时退化为原纯极值行为。
  //   左侧 l > deadband：最极端 = 最靠近参考线 = 最小 l → 忽略 m 个最小值，
  //     取第 (m+1) 小（升序排序后索引 m），抑制侵入间隙的左侧噪点。
  //   右侧 l < -deadband：最极端 = 最靠近参考线 = 最大 l（绝对值最小）→
  //     忽略 m 个最大值，取第 (m+1) 大（降序排序后索引 m），抑制右侧噪点。
  const int max_reject = std::max(0, config_.slice_face_outlier_rejection);

  // 聚合统计（供 [AggSlice] 日志）：可靠切片数、实际发生剔除的切片数、
  // 剔除总点数。用于判断序统计量剔除是否真的生效（若 rejected_slices=0
  // 说明每侧点数不足 min_support+m，退化为纯极值）。
  int left_reliable_cnt = 0;
  int right_reliable_cnt = 0;
  int left_rejected_slices = 0;
  int right_rejected_slices = 0;
  int left_rejected_pts = 0;
  int right_rejected_pts = 0;

  for (size_t i = 0; i < n; ++i) {
    auto& support = (*slice_supports)[i];

    // ---- Left side ----
    std::vector<double> left_vals;
    left_vals.reserve(slice_left_l_values[i].size());
    for (const double l : slice_left_l_values[i]) {
      if (l > config_.bridge_side_deadband) left_vals.push_back(l);
    }
    support.left_support_count = static_cast<int>(left_vals.size());
    support.left_reliable =
        support.left_support_count >= config_.slice_min_support_points;
    if (support.left_reliable) {
      ++left_reliable_cnt;
      std::sort(left_vals.begin(), left_vals.end());  // 升序
      const int reject =
          std::min(max_reject,
                   support.left_support_count - config_.slice_min_support_points);
      const int idx = std::max(0, reject);
      support.left_boundary = left_vals[static_cast<size_t>(idx)];
      if (idx > 0) {
        ++left_rejected_slices;
        left_rejected_pts += idx;
      }
    } else {
      support.left_boundary = std::numeric_limits<double>::max();
    }

    // ---- Right side ----
    std::vector<double> right_vals;
    right_vals.reserve(slice_right_l_values[i].size());
    for (const double l : slice_right_l_values[i]) {
      if (l < -config_.bridge_side_deadband) right_vals.push_back(l);
    }
    support.right_support_count = static_cast<int>(right_vals.size());
    support.right_reliable =
        support.right_support_count >= config_.slice_min_support_points;
    if (support.right_reliable) {
      ++right_reliable_cnt;
      std::sort(right_vals.begin(), right_vals.end(),
                [](double a, double b) { return a > b; });  // 降序
      const int reject =
          std::min(max_reject,
                   support.right_support_count - config_.slice_min_support_points);
      const int idx = std::max(0, reject);
      support.right_boundary = right_vals[static_cast<size_t>(idx)];
      if (idx > 0) {
        ++right_rejected_slices;
        right_rejected_pts += idx;
      }
    } else {
      support.right_boundary = -std::numeric_limits<double>::max();
    }
  }

  LOG(INFO) << "[AggSlice] slices=" << n
            << " left_reliable=" << left_reliable_cnt
            << " right_reliable=" << right_reliable_cnt
            << " max_reject=" << max_reject
            << " min_support=" << config_.slice_min_support_points
            << " | left_rejected_slices=" << left_rejected_slices
            << " left_rejected_pts=" << left_rejected_pts
            << " right_rejected_slices=" << right_rejected_slices
            << " right_rejected_pts=" << right_rejected_pts;
}

int SliceBasedNarrowPassageDetector::BridgeSparseGaps(
    const std::vector<SlicePoint>& slices,
    const std::vector<SliceBoundarySupport>& slice_supports,
    std::vector<double>* left_boundary,
    std::vector<double>* right_boundary,
    std::vector<bool>* virtual_bridged) const {
  const size_t n = slices.size();
  int bridge_count = 0;

  // Bridge left side gaps.
  {
    int prev = -1;
    for (size_t i = 0; i < n; ++i) {
      if (!slice_supports[i].left_reliable) continue;
      if (prev >= 0 && static_cast<int>(i) > prev + 1) {
        const double delta_s = slices[i].s - slices[prev].s;
        const double delta_l =
            std::abs((*left_boundary)[i] - (*left_boundary)[prev]);
        if (delta_s > 0.0 &&
            delta_s <= config_.bridge_max_longitudinal_gap + 1e-6 &&
            delta_l <= config_.bridge_max_lateral_jump) {
          // Check interpolated points stay outside deadband.
          bool valid = true;
          for (size_t j = prev + 1; j < i; ++j) {
            const double ratio =
                (slices[j].s - slices[prev].s) / delta_s;
            const double interp_l =
                (*left_boundary)[prev] +
                ratio * ((*left_boundary)[i] - (*left_boundary)[prev]);
            if (interp_l <= config_.bridge_side_deadband) {
              valid = false;
              break;
            }
          }
          if (valid) {
            for (size_t j = prev + 1; j < i; ++j) {
              const double ratio =
                  (slices[j].s - slices[prev].s) / delta_s;
              (*left_boundary)[j] =
                  (*left_boundary)[prev] +
                  ratio * ((*left_boundary)[i] - (*left_boundary)[prev]);
              (*virtual_bridged)[j] = true;
              ++bridge_count;
            }
          }
        }
      }
      prev = static_cast<int>(i);
    }
  }

  // Bridge right side gaps.
  {
    int prev = -1;
    for (size_t i = 0; i < n; ++i) {
      if (!slice_supports[i].right_reliable) continue;
      if (prev >= 0 && static_cast<int>(i) > prev + 1) {
        const double delta_s = slices[i].s - slices[prev].s;
        const double delta_l =
            std::abs((*right_boundary)[i] - (*right_boundary)[prev]);
        if (delta_s > 0.0 &&
            delta_s <= config_.bridge_max_longitudinal_gap + 1e-6 &&
            delta_l <= config_.bridge_max_lateral_jump) {
          bool valid = true;
          for (size_t j = prev + 1; j < i; ++j) {
            const double ratio =
                (slices[j].s - slices[prev].s) / delta_s;
            const double interp_l =
                (*right_boundary)[prev] +
                ratio * ((*right_boundary)[i] - (*right_boundary)[prev]);
            if (interp_l >= -config_.bridge_side_deadband) {
              valid = false;
              break;
            }
          }
          if (valid) {
            for (size_t j = prev + 1; j < i; ++j) {
              const double ratio =
                  (slices[j].s - slices[prev].s) / delta_s;
              (*right_boundary)[j] =
                  (*right_boundary)[prev] +
                  ratio * ((*right_boundary)[i] - (*right_boundary)[prev]);
              (*virtual_bridged)[j] = true;
              ++bridge_count;
            }
          }
        }
      }
      prev = static_cast<int>(i);
    }
  }

  return bridge_count;
}

bool SliceBasedNarrowPassageDetector::ApplyKinematicDebounce(
    bool raw_kinematic_passable,
    double max_curvature,
    double curvature_limit) {
  // 修复 §3：滞回带判定（无 EMA，直接用当前帧曲率）。
  // 失败阈值 = curvature_limit，恢复阈值 = curvature_limit * recover_ratio。
  // 滞回带防止曲率在阈值附近微小抖动时反复翻转。
  const double abs_curvature = std::abs(max_curvature);
  const double recover_ratio = std::max(0.1, std::min(1.0, config_.curvature_recover_ratio));
  const double fail_threshold = curvature_limit;
  const double recover_threshold = curvature_limit * recover_ratio;
  bool effective_passable;
  if (kinematic_confirmed_fail_) {
    // 已失败状态：只有曲率降到恢复阈值以下才开始恢复计数。
    effective_passable = (abs_curvature <= recover_threshold);
  } else {
    // 正常状态：曲率超过失败阈值才开始失败计数。
    effective_passable = (abs_curvature <= fail_threshold);
  }

  // Curvature far above limit: immediate fail regardless of confirmation.
  if (!effective_passable &&
      abs_curvature > curvature_limit * config_.kinematic_immediate_fail_ratio) {
    kinematic_fail_count_ = 0;
    kinematic_recover_count_ = 0;
    kinematic_confirmed_fail_ = true;
    LOG(INFO) << "[NarrowKinematicFilter] IMMEDIATE_FAIL curvature=" << abs_curvature
              << ", limit=" << curvature_limit;
    return false;
  }

  if (!effective_passable) {
    ++kinematic_fail_count_;
    kinematic_recover_count_ = 0;
    if (kinematic_fail_count_ >= config_.kinematic_fail_confirm_frames) {
      kinematic_confirmed_fail_ = true;
    }
  } else {
    ++kinematic_recover_count_;
    kinematic_fail_count_ = 0;
    if (kinematic_recover_count_ >=
        config_.kinematic_recover_confirm_frames) {
      kinematic_confirmed_fail_ = false;
    }
  }

  LOG(INFO) << "[NarrowKinematicFilter] raw_passable=" << raw_kinematic_passable
            << ", effective_passable=" << effective_passable
            << ", stable_passable=" << !kinematic_confirmed_fail_
            << ", fail_count=" << kinematic_fail_count_ << "/"
            << config_.kinematic_fail_confirm_frames
            << ", recover_count=" << kinematic_recover_count_ << "/"
            << config_.kinematic_recover_confirm_frames
            << ", max_curvature=" << max_curvature
            << ", curvature_limit=" << curvature_limit
            << ", recover_threshold=" << recover_threshold;

  return !kinematic_confirmed_fail_;
}

NarrowPassageInfo SliceBasedNarrowPassageDetector::Detect(
    const VehicleState& vehicle_state,
    const LocalRouteContext& route_context,
    const RoadWidthContext& road_width_context,
    const MapElementContext& map_element_context,
    const ObstacleMapContext& obstacle_map_context,
    const std::vector<ObstacleInfo>& discrete_obstacles) {
  NarrowPassageInfo raw_info;
  if (entry_route_id_ != route_context.global_path_id) {
    ResetPassageHistory("route_id_changed");
    entry_route_id_ = route_context.global_path_id;
    entry_candidate_valid_ = false;
    entry_candidate_frames_ = 0;
    entry_trajectory_locked_ = false;
    locked_entry_centerline_.clear();
    history_centerline_valid_ = false;
    history_centerline_.clear();
    confirmed_narrow_ = false;
    enter_count_ = exit_count_ = 0;
    reference_station_anchor_valid_ = false;
    last_confirmed_info_ = NarrowPassageInfo();
  }
  constexpr double kRequiredSideMargin = 0.05;
  raw_info.vehicle_required_width =
      vehicle_state.vehicle_width + 2.0 * kRequiredSideMargin;
  // Age advances on every input frame, including missing observations and
  // rejected reuse. Only a newly generated reference resets it.
  if (history_centerline_valid_ && history_hold_frames_ < std::numeric_limits<int>::max())
    ++history_hold_frames_;

  // 参考线无效或过短：无法建立检测坐标系（对应异常用例 EC-01），
  // 输出非窄通道并继续走时间滤波（累计退出计数）。
  if (!route_context.path_match_valid) {
    ResetPassageHistory("route_invalid");
    LOG(INFO) << "[NarrowDetect] route invalid, skip detection";
    return ApplyTemporalFilter(raw_info, false);
  }

  const std::vector<SlicePoint> slices = BuildSlices(route_context);
  if (slices.size() < 2) {
    ResetPassageHistory("insufficient_reference");
    LOG(INFO) << "[NarrowDetect] insufficient slices (" << slices.size() << "), skip";
    return ApplyTemporalFilter(raw_info, false);
  }

  if (reference_station_anchor_valid_) {
    PathPoint anchor_now;
    double anchor_l = 0.0;
    const bool projected = ProjectToReference(route_context.local_reference_points,
            reference_station_anchor_.x, reference_station_anchor_.y,
            &anchor_now, &anchor_l, true);
    if (!projected || std::abs(anchor_l) > config_.entry_candidate_max_drift ||
        std::abs(std::atan2(std::sin(anchor_now.yaw - reference_station_anchor_.yaw),
                           std::cos(anchor_now.yaw - reference_station_anchor_.yaw))) >
            config_.bridge_max_heading_error) {
      ResetPassageHistory("reference_anchor_incompatible");
    } else if (std::abs(anchor_now.s - reference_station_anchor_.s) > 0.25) {
      // Width profiles use station indices, but reference history and the
      // locked gate are world-based. Validate/reproject history on reuse.
      last_confirmed_info_.channel_profile_s.clear();
      LOG(INFO) << "[EntryRoute] station origin changed; world gate retained";
    }
  }
  reference_station_anchor_ = route_context.local_reference_points.front();
  reference_station_anchor_valid_ = true;

  // Association is in world coordinates so rolling station origins do not
  // accumulate unrelated obstacles or retain a candidate on a different road.
  if (scene_candidate_.valid) {
    PathPoint start, end;
    double start_l = 0.0, end_l = 0.0;
    const bool compatible = ProjectToReference(route_context.local_reference_points,
        scene_candidate_.start.x, scene_candidate_.start.y, &start, &start_l, true) &&
        ProjectToReference(route_context.local_reference_points,
        scene_candidate_.end.x, scene_candidate_.end.y, &end, &end_l, true) &&
        std::max(std::abs(start_l), std::abs(end_l)) <= config_.entry_candidate_max_drift &&
        std::abs(std::atan2(std::sin(start.yaw - scene_candidate_.start.yaw),
                           std::cos(start.yaw - scene_candidate_.start.yaw))) <=
            config_.bridge_max_heading_error;
    if (!compatible) ResetPassageHistory("reference_geometry_changed");
  }

  double left_boundary_l = 0.0;
  double right_boundary_l = 0.0;
  QueryRoadBoundary(road_width_context, &left_boundary_l, &right_boundary_l);
  const double road_width = left_boundary_l - right_boundary_l;

  // 每个切片的左右最近障碍物横向位置（左侧取最小正值、右侧取最靠近 0 的负值）。
  const size_t slice_count = slices.size();
  // Width/search defaults constrain detection but are not observations of a
  // physical road edge. All explicit, valid road geometry can confirm a gate.
  std::vector<BoundaryEvidence> road_left(slice_count), road_right(slice_count);
  std::vector<std::string> road_left_ids(slice_count), road_right_ids(slice_count);
  for (size_t i = 0; i < slice_count; ++i) {
    road_left[i] = {left_boundary_l, left_boundary_l,
                    BoundarySource::WidthFallback, 0, false};
    road_right[i] = {right_boundary_l, right_boundary_l,
                     BoundarySource::WidthFallback, 0, false};
    if (!map_element_context.map_element_valid) continue;
    const auto intersect = [&](const LineString& line, bool left, bool trusted,
                               const std::string& road_id,
                               BoundaryEvidence* result, std::string* selected_id) {
      double nearest = left ? config_.lateral_search_range
                            : -config_.lateral_search_range;
      bool found = false;
      for (size_t k = 1; k < line.points.size(); ++k) {
        const auto& a = line.points[k - 1];
        const auto& b = line.points[k];
        if (!std::isfinite(a.x) || !std::isfinite(a.y) ||
            !std::isfinite(b.x) || !std::isfinite(b.y)) continue;
        const auto& slice = slices[i];
        const double tx = std::cos(slice.yaw), ty = std::sin(slice.yaw);
        const double u0 = tx * (a.x - slice.x) + ty * (a.y - slice.y);
        const double u1 = tx * (b.x - slice.x) + ty * (b.y - slice.y);
        // No extrapolation and no degenerate/tangential edge intersections.
        if (std::abs(u1 - u0) < 1e-6) continue;
        const double t = -u0 / (u1 - u0);
        if (t < -1e-6 || t > 1.0 + 1e-6) continue;
        const double l = -ty * (a.x + t * (b.x - a.x) - slice.x) +
                          tx * (a.y + t * (b.y - a.y) - slice.y);
        if ((left && l > 0.0 && l < nearest) ||
            (!left && l < 0.0 && l > nearest)) {
          nearest = l;
          found = true;
        }
      }
      if (found && (result->source != BoundarySource::RoadGeometry ||
          (left ? nearest < result->physical : nearest > result->physical))) {
        *result = {nearest, nearest, BoundarySource::RoadGeometry, 1, trusted};
        *selected_id = road_id;
      }
    };
    for (const auto& boundary : map_element_context.road_boundaries) {
      const bool trusted = true;
      intersect(boundary.left_road_boundary, true, trusted, boundary.road_id,
                &road_left[i], &road_left_ids[i]);
      intersect(boundary.right_road_boundary, false, trusted, boundary.road_id,
                &road_right[i], &road_right_ids[i]);
    }
  }
  std::vector<double> left_obstacle_min_l(
      slice_count, std::numeric_limits<double>::max());
  std::vector<double> right_obstacle_max_l(
      slice_count, -std::numeric_limits<double>::max());
  std::vector<bool> slice_has_obstacle(slice_count, false);
  std::vector<bool> left_continuous_boundary(slice_count, false);
  std::vector<bool> right_continuous_boundary(slice_count, false);

  // 切片级横向聚合收集器（方案文档 §6.3）：收集每个切片上所有投影
  // cell 的横向值，用于聚合出稳定的切片级边界估计。
  std::vector<std::vector<double>> slice_left_l_values(slice_count);
  std::vector<std::vector<double>> slice_right_l_values(slice_count);

  bool has_valid_regions = false;
  for (const auto& region : obstacle_map_context.occupied_regions) {
    if (obstacle_map_context.obstacle_map_valid && region.occupied &&
        region.occupancy_probability >= config_.occupancy_threshold) {
      has_valid_regions = true;
      break;
    }
  }

  // 帧输入总览：定位“中心线/宽度异常”时先看这一行，确认输入是否合理
  // （车辆位姿、参考线匹配、道路边界、障碍物地图来源与数量）。
  LOG(INFO) << "[NarrowInput] vehicle=(" << vehicle_state.x << ","
            << vehicle_state.y << ") yaw=" << vehicle_state.yaw
            << " vel=" << vehicle_state.velocity
            << " vwidth=" << vehicle_state.vehicle_width
            << " vlen=" << vehicle_state.vehicle_length
            << " | matched_s=" << route_context.matched_s
            << " lat_off=" << route_context.lateral_offset_to_global_path
            << " head_err=" << route_context.heading_error_to_global_path
            << " slices=" << slice_count << " s_range=[" << slices.front().s
            << "," << slices.back().s << "]"
            << " | roadL=" << left_boundary_l << " roadR=" << right_boundary_l
            << " road_width=" << road_width
            << " road_valid=" << (road_width_context.road_width_valid ? 1 : 0)
            << " matched_rw=" << road_width_context.matched_road_width
            << " | map_valid=" << (obstacle_map_context.obstacle_map_valid ? 1 : 0)
            << " regions=" << obstacle_map_context.occupied_regions.size()
            << " cells=" << obstacle_map_context.occupied_cells.size()
            << " has_valid_regions=" << (has_valid_regions ? 1 : 0)
            << " discrete_obstacles=" << discrete_obstacles.size()
            << " confirmed_narrow=" << (confirmed_narrow_ ? 1 : 0);

  if (has_valid_regions) {
    // Region path: each slice actively intersects its normal line with the
    // obstacle polygon. This avoids assigning sampled rectangle corners to a
    // Euclidean-nearest but topologically wrong slice on an S bend.
    const auto cross = [](double ax, double ay, double bx, double by) {
      return ax * by - ay * bx;
    };
    for (const auto& region : obstacle_map_context.occupied_regions) {
      if (!region.occupied ||
          region.occupancy_probability < config_.occupancy_threshold) {
        continue;
      }

      std::vector<std::pair<double, double>> vertices;
      if (!region.boundary.points.empty()) {
        vertices.reserve(region.boundary.points.size());
        for (const auto& point : region.boundary.points) {
          vertices.push_back({point.x, point.y});
        }
      } else if (region.length > 1e-3 && region.width > 1e-3) {
        const double c = std::cos(region.center.yaw);
        const double s = std::sin(region.center.yaw);
        const double half_length = region.length * 0.5;
        const double half_width = region.width * 0.5;
        const double longitudinal[] = {
            half_length, half_length, -half_length, -half_length};
        const double lateral[] = {
            half_width, -half_width, -half_width, half_width};
        vertices.reserve(4);
        for (int corner = 0; corner < 4; ++corner) {
          vertices.push_back({
              region.center.x + longitudinal[corner] * c -
                  lateral[corner] * s,
              region.center.y + longitudinal[corner] * s +
                  lateral[corner] * c});
        }
      } else {
        continue;
      }

      // Bind this polygon to one continuous longitudinal interval before
      // intersecting slice normals.  An infinite normal on an S bend can
      // otherwise cross a rectangle that belongs to a different arc and
      // produce a mathematically valid but topologically false small width
      // (the observed 0.13 m left boundary).
      const Pose region_center = ComputeRegionCenter(region);
      size_t anchor_index = 0;
      double anchor_score = std::numeric_limits<double>::max();
      for (size_t index = 0; index < slice_count; ++index) {
        const double dx = region_center.x - slices[index].x;
        const double dy = region_center.y - slices[index].y;
        const double longitudinal =
            std::cos(slices[index].yaw) * dx +
            std::sin(slices[index].yaw) * dy;
        double heading_error = std::atan2(
            std::sin(region_center.yaw - slices[index].yaw),
            std::cos(region_center.yaw - slices[index].yaw));
        heading_error = std::min(
            std::abs(heading_error),
            std::abs(3.14159265358979323846 - std::abs(heading_error)));
        const double score = dx * dx + dy * dy +
                             100.0 * longitudinal * longitudinal +
                             4.0 * heading_error * heading_error;
        if (score < anchor_score) {
          anchor_score = score;
          anchor_index = index;
        }
      }

      const auto& anchor = slices[anchor_index];
      const double anchor_tx = std::cos(anchor.yaw);
      const double anchor_ty = std::sin(anchor.yaw);
      double region_s_min = anchor.s;
      double region_s_max = anchor.s;
      for (const auto& vertex : vertices) {
        const double longitudinal =
            anchor_tx * (vertex.first - region_center.x) +
            anchor_ty * (vertex.second - region_center.y);
        region_s_min = std::min(region_s_min, anchor.s + longitudinal);
        region_s_max = std::max(region_s_max, anchor.s + longitudinal);
      }
      const double longitudinal_padding =
          std::max(0.5 * config_.slice_resolution, 0.05);
      region_s_min -= longitudinal_padding;
      region_s_max += longitudinal_padding;

      for (size_t slice_index = 0;
           slice_index < slice_count; ++slice_index) {
        const auto& slice = slices[slice_index];
        if (slice.s < region_s_min || slice.s > region_s_max) {
          continue;
        }
        const double nx = -std::sin(slice.yaw);
        const double ny = std::cos(slice.yaw);
        for (size_t edge = 0; edge < vertices.size(); ++edge) {
          const auto& a = vertices[edge];
          const auto& b = vertices[(edge + 1) % vertices.size()];
          const double ex = b.first - a.first;
          const double ey = b.second - a.second;
          const double denominator = cross(nx, ny, ex, ey);
          if (std::abs(denominator) < 1e-9) {
            continue;
          }
          const double apx = a.first - slice.x;
          const double apy = a.second - slice.y;
          const double edge_ratio =
              cross(apx, apy, nx, ny) / denominator;
          if (edge_ratio < -1e-6 || edge_ratio > 1.0 + 1e-6) {
            continue;
          }
          const double lateral =
              cross(apx, apy, ex, ey) / denominator;
          if (std::abs(lateral) > config_.lateral_search_range) {
            continue;
          }
          // 道路边界外过滤：剔除横向偏移超出道路边界的 region 顶点，
          // 避免路外障碍物（树木、建筑等）压缩可通行宽度。
          if (config_.enable_road_boundary_filter &&
              road_width_context.road_width_valid) {
            const double filter_left =
                road_left[slice_index].physical + config_.road_boundary_margin;
            const double filter_right =
                road_right[slice_index].physical - config_.road_boundary_margin;
            if (lateral > filter_left || lateral < filter_right) {
              continue;
            }
          }
          slice_has_obstacle[slice_index] = true;
          if (lateral >= 0.0) {
            slice_left_l_values[slice_index].push_back(lateral);
            left_obstacle_min_l[slice_index] = std::min(
                left_obstacle_min_l[slice_index], lateral);
            left_continuous_boundary[slice_index] = true;
          } else {
            slice_right_l_values[slice_index].push_back(lateral);
            right_obstacle_max_l[slice_index] = std::max(
                right_obstacle_max_l[slice_index], lateral);
            right_continuous_boundary[slice_index] = true;
          }
        }
      }
    }
  } else {
    // Sparse/grid fallback: no polygon is available, so retain point-to-slice
    // projection for scattered occupancy cells.
    std::vector<OccupiedPoint> occupied_points = CollectOccupiedPoints(
        obstacle_map_context, config_.occupancy_threshold,
        config_.max_map_points);
    // 自车 footprint 剔除：占用栅格常把自车车体（及近场地面反射）标为
    // 占用，在车辆所处切片形成对称假夹心，把通道中心钉在参考线并压低可用
    // 宽度（实测：s=[0,2.4]、±0.6m、285 帧稳定）。按自车几何剔除车体框内
    // 占用点，远处真实结构不受影响。与已证伪的 cross-check 不同：后者用
    // 离散障碍物列表全量过滤会误删真实静态结构，本剔除仅限定在车体框内。
    if (config_.enable_ego_footprint_filter && !occupied_points.empty()) {
      const size_t before = occupied_points.size();
      std::vector<OccupiedPoint> kept;
      kept.reserve(before);
      for (const auto& point : occupied_points) {
        if (!IsInsideEgoFootprint(point.x, point.y, vehicle_state,
                                  config_.ego_footprint_margin)) {
          kept.push_back(point);
        }
      }
      const size_t dropped = before - kept.size();
      LOG(INFO) << "[EgoFilter] occupied_total=" << before
                << ", dropped=" << dropped << ", kept=" << kept.size()
                << " | ego=(" << vehicle_state.x << "," << vehicle_state.y
                << ") yaw=" << vehicle_state.yaw
                << " len=" << vehicle_state.vehicle_length
                << " wid=" << vehicle_state.vehicle_width
                << " rear_oh=" << vehicle_state.vehicle_rear_overhang
                << " margin=" << config_.ego_footprint_margin;
      if (dropped == before && before > 0) {
        // 全部被剔除属异常：车体框不可能覆盖所有占用点，多为自车位姿
        // 与 obstacle_map 坐标系不一致。显式告警以便回放时快速区分。
        LOG(WARNING) << "[EgoFilter] all occupied points dropped as ego "
                     << "(check vehicle pose/dims vs obstacle_map frame)";
      }
      occupied_points.swap(kept);
    }
    // 道路边界外障碍物过滤：将每个占用点投影到最近切片计算横向偏移，
    // 剔除超出道路边界 + margin 的路外点（树木、建筑、围墙等），
    // 避免其压缩可通行宽度并偏移通道中心。
    // 实测 rosbag2_2026_10_19-16_55_58：8 个离散障碍物横向偏移 3.6~6.1m，
    // 全部在道路边界（±2m）外，导致入口中点被错误拉到车辆当前位置。
    if (config_.enable_road_boundary_filter &&
        road_width_context.road_width_valid &&
        !occupied_points.empty() && !slices.empty()) {
      const size_t before = occupied_points.size();
      const double filter_left =
          left_boundary_l + config_.road_boundary_margin;
      const double filter_right =
          right_boundary_l - config_.road_boundary_margin;
      std::vector<OccupiedPoint> in_road_kept;
      in_road_kept.reserve(before);
      for (const auto& point : occupied_points) {
        // 找最近切片。
        size_t nearest = 0;
        double nearest_dist2 = std::numeric_limits<double>::max();
        for (size_t j = 0; j < slices.size(); ++j) {
          const double dx = point.x - slices[j].x;
          const double dy = point.y - slices[j].y;
          const double dist2 = dx * dx + dy * dy;
          if (dist2 < nearest_dist2) {
            nearest_dist2 = dist2;
            nearest = j;
          }
        }
        const double l = LateralOffsetToSlice(
            slices[nearest], point.x, point.y);
        if (l > road_left[nearest].physical + config_.road_boundary_margin ||
            l < road_right[nearest].physical - config_.road_boundary_margin) {
          continue;  // 路外障碍物，剔除。
        }
        in_road_kept.push_back(point);
      }
      const size_t dropped = before - in_road_kept.size();
      LOG(INFO) << "[RoadBoundaryFilter] occupied_total=" << before
                << ", dropped=" << dropped
                << ", kept=" << in_road_kept.size()
                << " | roadL=" << left_boundary_l
                << " roadR=" << right_boundary_l
                << " margin=" << config_.road_boundary_margin
                << " filter_left=" << filter_left
                << " filter_right=" << filter_right;
      occupied_points.swap(in_road_kept);
    }
    // 近场无佐证占用点过滤：剔除车辆前方 near_field_exclusion_distance 范围内
    // 且无离散障碍物佐证的占用 cell。这些 cell 通常是栅格噪点、路面反射或
    // 道路边界特征（路沿、护栏起始段），会在车辆位置形成假窄 corridor，
    // 导致入口中点被错误拉到车辆当前位置、轨迹初始偏移。
    if (config_.enable_near_field_uncorroborated_filter &&
        !discrete_obstacles.empty() &&
        !occupied_points.empty() && !slices.empty()) {
      const size_t before = occupied_points.size();
      std::vector<OccupiedPoint> near_field_kept;
      near_field_kept.reserve(before);
      struct PhysicalFaceAnchor { double s; double l; bool left; };
      std::vector<PhysicalFaceAnchor> face_anchors;
      PathPoint passage_start, passage_end;
      double lateral = 0.0;
      const bool associated = confirmed_narrow_ && scene_candidate_.valid &&
          obstacle_map_context.obstacle_map_valid &&
          ProjectToReference(route_context.local_reference_points,
              scene_candidate_.start.x, scene_candidate_.start.y, &passage_start, &lateral, true) &&
          ProjectToReference(route_context.local_reference_points,
              scene_candidate_.end.x, scene_candidate_.end.y, &passage_end, &lateral, true);
      if (associated) {
        for (const auto& observation : boundary_observations_) {
          if (!observation.trusted_limiting_face ||
              observation.age >= std::max(1, config_.boundary_hold_frames)) continue;
          PathPoint reference;
          double l = 0.0;
          if (!ProjectToReference(route_context.local_reference_points,
                  observation.world.x, observation.world.y, &reference, &l, true) ||
              std::abs(std::atan2(std::sin(reference.yaw - observation.world.yaw),
                                 std::cos(reference.yaw - observation.world.yaw))) >
                  config_.bridge_max_heading_error) continue;
          face_anchors.push_back({reference.s, l, observation.left});
        }
      }
      // History only associates a real face. The minimum support count below
      // is obtained exclusively from THIS frame's road/ego-filtered returns.
      std::vector<int> left_support(slice_count, 0), right_support(slice_count, 0);
      std::vector<int> matched_slice(before, -1);
      std::vector<bool> matched_left(before, false);
      for (size_t n = 0; n < before && !face_anchors.empty(); ++n) {
        const auto& point = occupied_points[n];
        PathPoint reference;
        double l = 0.0;
        if (!ProjectToReference(route_context.local_reference_points, point.x, point.y,
                &reference, &l, true) ||
            reference.s < passage_start.s - 0.5 * config_.slice_resolution - 1e-6 ||
            reference.s > passage_end.s + 0.5 * config_.slice_resolution + 1e-6 ||
            reference.s < slices.front().s || reference.s > slices.back().s) continue;
        const size_t i = NearestStationIndex(slices, reference.s);
        const bool left = l > 0.0;
        if (left ? l >= road_left[i].physical - 1e-3
                 : l >= 0.0 || l <= road_right[i].physical + 1e-3) continue;
        for (const auto& anchor : face_anchors) {
          if (anchor.left != left ||
              std::abs(anchor.s - reference.s) > config_.slice_resolution + 1e-6 ||
              std::abs(anchor.l - l) > config_.bridge_max_lateral_jump) continue;
          matched_slice[n] = static_cast<int>(i);
          matched_left[n] = left;
          ++(left ? left_support[i] : right_support[i]);
          break;
        }
      }
      const int min_support = std::max(1, config_.slice_min_support_points);
      int confirmed_face_kept = 0;
      for (size_t n = 0; n < before; ++n) {
        const auto& point = occupied_points[n];
        // 计算占用点到车辆的纵向距离（沿参考线方向）。
        const double dx = point.x - vehicle_state.x;
        const double dy = point.y - vehicle_state.y;
        const double longitudinal =
            std::cos(vehicle_state.yaw) * dx +
            std::sin(vehicle_state.yaw) * dy;
        // 仅在车辆前方近场范围内检查佐证。
        if (longitudinal >= -0.5 &&
            longitudinal < config_.near_field_exclusion_distance) {
          // 近场点需离散障碍物佐证。
          if (!IsCorroboratedByObstacles(
                  point.x, point.y, discrete_obstacles,
                  config_.near_field_corroborate_distance)) {
            const int index = matched_slice[n];
            if (index < 0 ||
                (matched_left[n] ? left_support[index] : right_support[index]) < min_support)
              continue;
            ++confirmed_face_kept;
          }
        }
        near_field_kept.push_back(point);
      }
      const size_t dropped = before - near_field_kept.size();
      LOG(INFO) << "[NearFieldFilter] occupied_in=" << before
                << ", dropped=" << dropped
                << ", kept=" << near_field_kept.size()
                << ", confirmed_face_kept=" << confirmed_face_kept
                << " | excl_dist=" << config_.near_field_exclusion_distance
                << " corroborate_dist="
                << config_.near_field_corroborate_distance
                << " discrete_obs=" << discrete_obstacles.size();
      occupied_points.swap(near_field_kept);
    }
    // 占用 cell 与离散障碍物列表交叉校验：剔除无任一被跟踪离散障碍物佐证的
    // 栅格点，避免贴近车辆的栅格噪点/地面反射虚构出对称窄间隙，把通道中心
    // 钉在参考线上（实测该场景离散障碍物均在 3.6m 外，而栅格面却在 ±0.7m）。
    // 安全护栏：列表为空（感知未跟踪到任何障碍物）时不剔除，保持原有行为，
    // 防止误删真实障碍物。
    if (config_.enable_obstacle_list_cross_check &&
        !discrete_obstacles.empty() && !occupied_points.empty()) {
      const size_t before = occupied_points.size();
      std::vector<OccupiedPoint> corroborated;
      corroborated.reserve(before);
      for (const auto& point : occupied_points) {
        if (IsCorroboratedByObstacles(point.x, point.y, discrete_obstacles,
                                      config_.obstacle_cross_check_distance)) {
          corroborated.push_back(point);
        }
      }
      LOG(INFO) << "[CrossCheck] occupied_total=" << before
                << ", corroborated=" << corroborated.size()
                << ", dropped=" << (before - corroborated.size())
                << ", discrete_obstacles=" << discrete_obstacles.size()
                << ", dist_thresh=" << config_.obstacle_cross_check_distance;
      if (corroborated.empty()) {
        // 全部被剔除：要么确为噪点（期望结果），要么障碍物与栅格坐标系
        // 不一致（会使检测器完全失明）。显式告警以便回放时快速区分。
        LOG(WARNING) << "[CrossCheck] all occupied points dropped "
                     << "(possible frame mismatch or all-noise grid)";
      }
      occupied_points.swap(corroborated);
    }
    for (const auto& point : occupied_points) {
    if (!std::isfinite(point.x) || !std::isfinite(point.y)) continue;
    // 找到欧氏距离最近的切片作为该占用点的纵向归属。
    size_t search_begin = 0;
    size_t search_end = slice_count - 1;
    double anchor_l = 0.0;
    if (point.has_anchor) {
      size_t anchor_nearest = 0;
      double anchor_dist2 = std::numeric_limits<double>::max();
      for (size_t j = 0; j < slice_count; ++j) {
        const double dx = point.anchor_x - slices[j].x;
        const double dy = point.anchor_y - slices[j].y;
        const double longitudinal =
            std::cos(slices[j].yaw) * dx +
            std::sin(slices[j].yaw) * dy;
        double heading_error = std::atan2(
            std::sin(point.anchor_yaw - slices[j].yaw),
            std::cos(point.anchor_yaw - slices[j].yaw));
        // A rectangle has the same longitudinal axis at yaw and yaw + pi.
        heading_error = std::min(std::abs(heading_error),
                                 std::abs(3.14159265358979323846 -
                                          std::abs(heading_error)));
        // A region generated from a path-aligned rectangle should lie close
        // to the candidate slice's normal line. Strongly penalize candidates
        // that are Euclidean-close on the inside of a bend but longitudinally
        // displaced; those candidates produced the false 0.13 m side width.
        const double score = dx * dx + dy * dy +
                             100.0 * longitudinal * longitudinal +
                             4.0 * heading_error * heading_error;
        if (score < anchor_dist2) {
          anchor_dist2 = score;
          anchor_nearest = j;
        }
      }
      constexpr size_t kRegionProjectionWindow = 3;
      search_begin = anchor_nearest > kRegionProjectionWindow
                         ? anchor_nearest - kRegionProjectionWindow
                         : 0;
      search_end = std::min(slice_count - 1,
                            anchor_nearest + kRegionProjectionWindow);
      anchor_l = LateralOffsetToSlice(
          slices[anchor_nearest], point.anchor_x, point.anchor_y);
    }
    size_t nearest = search_begin;
    double nearest_dist2 = std::numeric_limits<double>::max();
    for (size_t j = search_begin; j <= search_end; ++j) {
      const double dx = point.x - slices[j].x;
      const double dy = point.y - slices[j].y;
      const double dist2 = dx * dx + dy * dy;
      if (dist2 < nearest_dist2) {
        nearest_dist2 = dist2;
        nearest = j;
      }
    }

    // Do not fold points behind/ahead of the available route into its first
    // or last slice. Such endpoint pile-ups previously fabricated a gate at s=0.
    const double longitudinal_residual =
        std::cos(slices[nearest].yaw) * (point.x - slices[nearest].x) +
        std::sin(slices[nearest].yaw) * (point.y - slices[nearest].y);
    if (std::abs(longitudinal_residual) >
        std::max(config_.slice_resolution, 0.10) + 1e-6) continue;
    const double l = LateralOffsetToSlice(slices[nearest], point.x, point.y);
    if (std::abs(l) > config_.lateral_search_range) {
      continue;  // 超出横向搜索范围，忽略（文档 §20：限定在可行驶区域附近）
    }
    // 道路边界外过滤（双重保险：预过滤后再次检查精确投影的横向偏移）。
    if (config_.enable_road_boundary_filter &&
        road_width_context.road_width_valid) {
      const double filter_left =
          road_left[nearest].physical + config_.road_boundary_margin;
      const double filter_right =
          road_right[nearest].physical - config_.road_boundary_margin;
      if (l > filter_left || l < filter_right) {
        continue;
      }
    }

    if (point.has_anchor) {
      constexpr double kRegionLateralConsistencyTolerance = 0.20;
      const double minimum_abs_l = std::max(
          0.0, std::abs(anchor_l) - point.anchor_half_width -
                   kRegionLateralConsistencyTolerance);
      const bool crossed_reference_side =
          std::abs(anchor_l) >
              point.anchor_half_width +
                  kRegionLateralConsistencyTolerance &&
          l * anchor_l <= 0.0;
      if (crossed_reference_side || std::abs(l) < minimum_abs_l) {
        continue;
      }
    }

    slice_has_obstacle[nearest] = true;
    if (l >= 0.0) {
      left_obstacle_min_l[nearest] =
          std::min(left_obstacle_min_l[nearest], l);
      left_continuous_boundary[nearest] =
          left_continuous_boundary[nearest] || point.continuous_boundary;
      slice_left_l_values[nearest].push_back(l);
    } else {
      right_obstacle_max_l[nearest] =
          std::max(right_obstacle_max_l[nearest], l);
      right_continuous_boundary[nearest] =
          right_continuous_boundary[nearest] || point.continuous_boundary;
      slice_right_l_values[nearest].push_back(l);
    }
    }
  }

  // Preserve physical support before closing sampling/short gaps. Segment
  // identity must use this vector; otherwise a gap filled for boundary
  // continuity is later mistaken for continuous obstacle occupancy.
  const std::vector<bool> physical_slice_has_obstacle = slice_has_obstacle;
  std::vector<bool> physical_left_support(slice_count, false);
  std::vector<bool> physical_right_support(slice_count, false);
  for (size_t i = 0; i < slice_count; ++i) {
    physical_left_support[i] =
        left_obstacle_min_l[i] < std::numeric_limits<double>::max();
    physical_right_support[i] =
        right_obstacle_max_l[i] > -std::numeric_limits<double>::max();
  }

  // 原始物理面支持统计（聚合/补齐之前）：多少切片有左/右真实障碍物面，
  // 以及面的横向范围。left face 范围与 right face 范围不对称时，中心才会偏离参考线。
  {
    int left_sup = 0, right_sup = 0;
    double lmin = 1e30, lmax = -1e30, rmin = 1e30, rmax = -1e30;
    for (size_t i = 0; i < slice_count; ++i) {
      if (physical_left_support[i]) {
        ++left_sup;
        lmin = std::min(lmin, left_obstacle_min_l[i]);
        lmax = std::max(lmax, left_obstacle_min_l[i]);
      }
      if (physical_right_support[i]) {
        ++right_sup;
        rmin = std::min(rmin, right_obstacle_max_l[i]);
        rmax = std::max(rmax, right_obstacle_max_l[i]);
      }
    }
    LOG(INFO) << "[FaceSupport] path=" << (has_valid_regions ? "region" : "sparse")
              << " slices=" << slice_count
              << " left_sup=" << left_sup << " right_sup=" << right_sup
              << " | left_face_l=[" << (left_sup ? lmin : 0.0) << ","
              << (left_sup ? lmax : 0.0) << "]"
              << " right_face_l=[" << (right_sup ? rmin : 0.0) << ","
              << (right_sup ? rmax : 0.0) << "]";
  }

  // ---- 切片级横向聚合 + 同侧短间隙补齐（方案文档 §6.3 / §7-8） ----
  std::vector<SliceBoundarySupport> slice_supports(slice_count);
  // Frozen current-frame physical observations, before any interpolation.
  std::vector<double> observed_left_faces = left_obstacle_min_l;
  std::vector<double> observed_right_faces = right_obstacle_max_l;
  int bridge_count = 0;
  std::vector<bool> virtual_bridged_slice(slice_count, false);
  if (config_.enable_sparse_gap_bridge && !has_valid_regions) {
    // Step 1: Aggregate per-slice lateral values into stable boundaries.
    if (config_.slice_aggregation_enabled) {
      AggregateSliceBoundaries(slice_left_l_values, slice_right_l_values,
                               &slice_supports);
      // Use aggregated boundaries to override raw per-cell min/max where
      // aggregation provides more reliable estimates.
      for (size_t idx = 0; idx < slice_count; ++idx) {
        if (slice_supports[idx].left_reliable) {
          left_obstacle_min_l[idx] = slice_supports[idx].left_boundary;
          left_continuous_boundary[idx] = true;
        }
        if (slice_supports[idx].right_reliable) {
          right_obstacle_max_l[idx] = slice_supports[idx].right_boundary;
          right_continuous_boundary[idx] = true;
        }
      }
    }

    observed_left_faces = left_obstacle_min_l;
    observed_right_faces = right_obstacle_max_l;
    // Step 2: Bridge short gaps between reliable same-side supports.
    bridge_count = BridgeSparseGaps(slices, slice_supports,
                                    &left_obstacle_min_l,
                                    &right_obstacle_max_l,
                                    &virtual_bridged_slice);
    // Mark bridged slices as having obstacle support.
    for (size_t idx = 0; idx < slice_count; ++idx) {
      if (virtual_bridged_slice[idx]) {
        slice_has_obstacle[idx] = true;
      }
    }

    // Check virtual ratio limit.
    int total_narrow_slices = 0;
    for (size_t idx = 0; idx < slice_count; ++idx) {
      if (slice_has_obstacle[idx]) ++total_narrow_slices;
    }
    const double virtual_ratio =
        total_narrow_slices > 0
            ? static_cast<double>(bridge_count) /
                  static_cast<double>(total_narrow_slices)
            : 0.0;
    if (virtual_ratio > config_.bridge_max_virtual_ratio) {
      LOG(WARNING) << "[NarrowBridge] virtual_ratio=" << virtual_ratio
                   << " exceeds limit=" << config_.bridge_max_virtual_ratio
                   << ", rejecting bridges";
      // Revert bridged slices.
      for (size_t idx = 0; idx < slice_count; ++idx) {
        if (virtual_bridged_slice[idx]) {
          virtual_bridged_slice[idx] = false;
          slice_has_obstacle[idx] = physical_slice_has_obstacle[idx];
          if (!physical_left_support[idx]) {
            left_obstacle_min_l[idx] = std::numeric_limits<double>::max();
            left_continuous_boundary[idx] = false;
          }
          if (!physical_right_support[idx]) {
            right_obstacle_max_l[idx] = -std::numeric_limits<double>::max();
            right_continuous_boundary[idx] = false;
          }
        }
      }
      bridge_count = 0;
    }

    LOG(INFO) << "[NarrowBridgeSummary] physical_slices="
              << std::count(physical_slice_has_obstacle.begin(),
                            physical_slice_has_obstacle.end(), true)
              << ", virtual_slices=" << bridge_count
              << ", left_bridges=" << std::count(virtual_bridged_slice.begin(),
                                                  virtual_bridged_slice.end(), true)
              << ", total_slices=" << slice_count;
  }

  // Build continuous left/right inner-boundary functions before calculating
  // slice widths. Segment classification alone is not enough: without
  // filling the values themselves, short spaces between adjacent barriers
  // alternate between obstacle limits and the outer road boundary.
  const auto close_short_gaps =
      [&](std::vector<double>* boundary,
          std::vector<bool>* continuous_boundary,
          bool left_side) {
        const auto valid = [&](double value) {
          return left_side
                     ? value < std::numeric_limits<double>::max()
                     : value > -std::numeric_limits<double>::max();
        };
        size_t previous = 0;
        bool has_previous = false;
        for (size_t i = 0; i < boundary->size(); ++i) {
          if (!valid((*boundary)[i])) {
            continue;
          }
          if (has_previous && i > previous + 1 &&
              (*continuous_boundary)[previous] &&
              (*continuous_boundary)[i]) {
            const double gap = slices[i].s - slices[previous].s;
            if (gap <= config_.gap_merge_threshold +
                           config_.slice_resolution + 1e-6) {
              for (size_t j = previous + 1; j < i; ++j) {
                const double ratio = static_cast<double>(j - previous) /
                                     static_cast<double>(i - previous);
                (*boundary)[j] =
                    (*boundary)[previous] +
                    ratio * ((*boundary)[i] - (*boundary)[previous]);
                slice_has_obstacle[j] = true;
                (*continuous_boundary)[j] = true;
              }
            }
          }
          previous = i;
          has_previous = true;
        }
      };
  close_short_gaps(&left_obstacle_min_l, &left_continuous_boundary, true);
  close_short_gaps(&right_obstacle_max_l, &right_continuous_boundary, false);

  // Fill only nearby, laterally consistent observations. Long unobserved
  // gaps must not become walls across the open entrance connection.
  if (config_.enable_sparse_gap_bridge && !has_valid_regions) {
    const auto fill_remaining_gaps =
        [&](std::vector<double>* boundary,
            std::vector<bool>* continuous_boundary,
            bool left_side) {
          const auto valid = [&](double value) {
            return left_side
                       ? value < std::numeric_limits<double>::max()
                       : value > -std::numeric_limits<double>::max();
          };
          size_t prev = 0;
          bool has_prev = false;
          for (size_t i = 0; i < boundary->size(); ++i) {
            if (!valid((*boundary)[i])) continue;
            if (has_prev && i > prev + 1 &&
                slices[i].s - slices[prev].s <=
                    config_.bridge_max_longitudinal_gap +
                    config_.slice_resolution + 1e-6 &&
                std::abs((*boundary)[i] - (*boundary)[prev]) <=
                    config_.bridge_max_lateral_jump) {
              for (size_t j = prev + 1; j < i; ++j) {
                const double ratio =
                    static_cast<double>(j - prev) /
                    static_cast<double>(i - prev);
                (*boundary)[j] =
                    (*boundary)[prev] +
                    ratio * ((*boundary)[i] - (*boundary)[prev]);
                (*continuous_boundary)[j] = true;
                slice_has_obstacle[j] = true;
              }
            }
            prev = i;
            has_prev = true;
          }
        };
    fill_remaining_gaps(&left_obstacle_min_l, &left_continuous_boundary, true);
    fill_remaining_gaps(
        &right_obstacle_max_l, &right_continuous_boundary, false);
  }

  // Remove cell/corner quantisation while retaining real longitudinal starts
  // and ends. A five-slice median is robust to a single inward/outward spike
  // and does not round a straight barrier row into a saw-tooth boundary.
  const auto smooth_boundary =
      [&](std::vector<double>* boundary, bool left_side) {
        const auto valid = [&](double value) {
          return left_side
                     ? value < std::numeric_limits<double>::max()
                     : value > -std::numeric_limits<double>::max();
        };
        std::vector<double> smoothed = *boundary;
        for (size_t i = 0; i < boundary->size(); ++i) {
          if (!valid((*boundary)[i])) {
            continue;
          }
          std::vector<double> window;
          const size_t begin = i > 2 ? i - 2 : 0;
          const size_t end = std::min(boundary->size() - 1, i + 2);
          for (size_t j = begin; j <= end; ++j) {
            if (valid((*boundary)[j])) {
              window.push_back((*boundary)[j]);
            }
          }
          if (window.size() >= 3) {
            std::sort(window.begin(), window.end());
            smoothed[i] = window[window.size() / 2];
          }
        }
        boundary->swap(smoothed);
      };
  smooth_boundary(&left_obstacle_min_l, true);
  smooth_boundary(&right_obstacle_max_l, false);

  // Freeze current-frame estimates separately from history. The scene/entry
  // counters below use this frame only, even when a held face constrains a path.
  const auto current_left_faces = left_obstacle_min_l;
  const auto current_right_faces = right_obstacle_max_l;
  std::vector<bool> history_left(slice_count, false), history_right(slice_count, false);
  std::vector<BoundaryObservation> next_observations;
  if (obstacle_map_context.obstacle_map_valid) {
    for (auto observation : boundary_observations_) {
      if (++observation.age > config_.boundary_hold_frames) continue;
      PathPoint reference;
      double l = 0.0;
      if (!ProjectToReference(route_context.local_reference_points,
              observation.world.x, observation.world.y, &reference, &l) ||
          reference.s < slices.front().s || reference.s > slices.back().s ||
          std::abs(l) > config_.lateral_search_range ||
          (observation.left ? l <= 0.0 : l >= 0.0) ||
          std::abs(std::atan2(std::sin(reference.yaw - observation.world.yaw),
                             std::cos(reference.yaw - observation.world.yaw))) >
              config_.bridge_max_heading_error) continue;
      const size_t i = NearestStationIndex(slices, reference.s);
      if (i >= slice_count) continue;
      // A new observation, including a tighter obstacle, always wins.
      if (observation.left ? physical_left_support[i] : physical_right_support[i]) continue;
      auto& face = observation.left ? left_obstacle_min_l[i] : right_obstacle_max_l[i];
      const bool missing = observation.left ? face > 1e30 : face < -1e30;
      if (missing) {
        face = l;
        (observation.left ? history_left : history_right)[i] = true;
        LOG(INFO) << "[BoundaryHold] source=History s=" << slices[i].s
                  << " left=" << observation.left << " physical=" << l
                  << " age=" << observation.age << "/" << config_.boundary_hold_frames;
      }
      next_observations.push_back(observation);  // Age is never refreshed by reuse.
    }
    for (size_t i = 0; i < slice_count; ++i) {
      for (bool left : {true, false}) {
        if (!(left ? physical_left_support[i] : physical_right_support[i])) continue;
        const double l = left ? observed_left_faces[i] : observed_right_faces[i];
        BoundaryObservation observation;
        observation.world.x = slices[i].x - std::sin(slices[i].yaw) * l;
        observation.world.y = slices[i].y + std::cos(slices[i].yaw) * l;
        observation.world.yaw = slices[i].yaw;
        observation.left = left;
        const auto& samples = left ? slice_left_l_values[i] : slice_right_l_values[i];
        observation.trusted_limiting_face =
            samples.size() >= static_cast<size_t>(std::max(1, config_.slice_min_support_points)) &&
            (left ? l > 0.0 && l < road_left[i].physical - 1e-3
                  : l < 0.0 && l > road_right[i].physical + 1e-3);
        next_observations.push_back(observation);
      }
    }
  }
  boundary_observations_.swap(next_observations);

  // All aggregation, gap filling and smoothing above use physical metres.
  // Apply the same safety inflation exactly once to every obstacle source.
  std::vector<BoundaryEvidence> left_evidence(slice_count), right_evidence(slice_count);
  const double safety_buffer = std::max(0.0, config_.obstacle_buffer);
  for (size_t i = 0; i < slice_count; ++i) {
    const auto make_evidence = [&](bool left, double observed, double* face,
                                   const std::vector<double>& samples) {
      BoundaryEvidence evidence;
      const bool present = left ? *face < 1e30 : *face > -1e30;
      if (!present) return evidence;
      evidence.physical = observed;
      evidence.observation_count = static_cast<int>(samples.size());
      evidence.trusted = evidence.observation_count >=
          (has_valid_regions || !config_.slice_aggregation_enabled
               ? 1 : std::max(1, config_.slice_min_support_points));
      evidence.source = (left ? physical_left_support[i] : physical_right_support[i])
          ? BoundarySource::ObservedObstacle : BoundarySource::BridgedObstacle;
      if ((left ? history_left : history_right)[i]) evidence.source = BoundarySource::History;
      *face += left ? -safety_buffer : safety_buffer;
      evidence.safe = *face;
      return evidence;
    };
    left_evidence[i] = make_evidence(true, observed_left_faces[i],
        &left_obstacle_min_l[i], slice_left_l_values[i]);
    right_evidence[i] = make_evidence(false, observed_right_faces[i],
        &right_obstacle_max_l[i], slice_right_l_values[i]);
    if (physical_left_support[i] || physical_right_support[i])
      LOG(INFO) << "[BoundaryEvidence] s=" << slices[i].s
                << " raw_left=" << (slice_left_l_values[i].empty() ? 999.0 :
                    *std::min_element(slice_left_l_values[i].begin(), slice_left_l_values[i].end()))
                << " raw_right=" << (slice_right_l_values[i].empty() ? -999.0 :
                    *std::max_element(slice_right_l_values[i].begin(), slice_right_l_values[i].end()))
                << " physical_left=" << (physical_left_support[i] ? observed_left_faces[i] : 999.0)
                << " physical_right=" << (physical_right_support[i] ? observed_right_faces[i] : -999.0)
                << " safe_left=" << (left_obstacle_min_l[i] < 1e30 ? left_obstacle_min_l[i] : 999.0)
                << " safe_right=" << (right_obstacle_max_l[i] > -1e30 ? right_obstacle_max_l[i] : -999.0)
                << " buffer=" << safety_buffer
                << " left_source=" << static_cast<int>(left_evidence[i].source)
                << " right_source=" << static_cast<int>(right_evidence[i].source)
                << " road_boundary_trusted=" << road_left[i].trusted << "," << road_right[i].trusted;
  }

  // 逐切片计算可通行宽度与状态。
  // 修复 §2：confirmed_narrow_ 或正在进入（enter_count>0）时启用滞回阈值，防止段整体消失。
  const bool use_hysteresis = confirmed_narrow_ || (enter_count_ > 0);
  std::vector<SliceWidthInfo> width_infos;
  std::vector<SliceWidthInfo> current_width_infos;
  width_infos.reserve(slice_count);
  for (size_t j = 0; j < slice_count; ++j) {
    const double current_left = current_left_faces[j] < 1e30
        ? current_left_faces[j] - safety_buffer : current_left_faces[j];
    const double current_right = current_right_faces[j] > -1e30
        ? current_right_faces[j] + safety_buffer : current_right_faces[j];
    current_width_infos.push_back(ComputeSliceWidth(slices[j].s,
        road_left[j].safe - road_right[j].safe, road_left[j].safe, road_right[j].safe,
        current_left, current_right, slice_has_obstacle[j], raw_info.vehicle_required_width,
        use_hysteresis));
    width_infos.push_back(ComputeSliceWidth(
        slices[j].s,
        road_left[j].safe - road_right[j].safe,
        road_left[j].safe,
        road_right[j].safe,
        left_obstacle_min_l[j],
        right_obstacle_max_l[j],
        slice_has_obstacle[j],
        raw_info.vehicle_required_width,
        /*use_exit_hysteresis=*/use_hysteresis));
  }
  // Preserve the current-frame physical measurements. Temporal stabilization
  // below is useful for a continuous corridor, but for separated rectangles
  // it can combine the left minimum from one obstacle with the right minimum
  // from another longitudinal position and manufacture a zig-zag corridor.
  const std::vector<SliceWidthInfo> measured_width_infos = current_width_infos;

  // 连续段提取。
  // Stabilize the measured width and centre before segment extraction and
  // centreline generation. A truly blocked slice bypasses this filter so a
  // safety-critical loss of geometric passability is still immediate.
  if (confirmed_narrow_ &&
      !last_confirmed_info_.channel_profile_s.empty()) {
    const auto interpolate_previous = [&](const std::vector<double>& values,
                                          double s,
                                          double* value) {
      const auto& previous_s = last_confirmed_info_.channel_profile_s;
      if (values.size() != previous_s.size() || previous_s.empty() ||
          s < previous_s.front() - 1e-6 || s > previous_s.back() + 1e-6) {
        return false;
      }
      size_t index = 0;
      while (index + 1 < previous_s.size() && previous_s[index + 1] < s) {
        ++index;
      }
      if (index + 1 >= previous_s.size()) {
        *value = values.back();
        return true;
      }
      const double ds = previous_s[index + 1] - previous_s[index];
      const double ratio = ds > 1e-6
                               ? std::max(0.0, std::min(
                                     1.0, (s - previous_s[index]) / ds))
                               : 0.0;
      *value = values[index] +
               ratio * (values[index + 1] - values[index]);
      return true;
    };

    constexpr double kMaximumWidthContractionPerFrame = 0.15;
    constexpr double kMaximumWidthExpansionPerFrame = 0.10;
    constexpr double kMaximumCenterShiftPerFrame = 0.05;
    for (auto& width : width_infos) {
      if (width.available_width < raw_info.vehicle_required_width) {
        continue;
      }
      double previous_width = 0.0;
      double previous_offset = 0.0;
      if (!interpolate_previous(
              last_confirmed_info_.channel_profile_available_width,
              width.s, &previous_width) ||
          !interpolate_previous(
              last_confirmed_info_.channel_profile_center_offset,
              width.s, &previous_offset)) {
        continue;
      }
      const double filtered_width = std::max(
          previous_width - kMaximumWidthContractionPerFrame,
          std::min(previous_width + kMaximumWidthExpansionPerFrame,
                   width.available_width));
      const double measured_offset =
          0.5 * (width.left_available_width - width.right_available_width);
      const double filtered_offset = std::max(
          previous_offset - kMaximumCenterShiftPerFrame,
          std::min(previous_offset + kMaximumCenterShiftPerFrame,
                   measured_offset));
      width.available_width = filtered_width;
      width.left_available_width = std::max(
          0.0, 0.5 * filtered_width + filtered_offset);
      width.right_available_width = std::max(
          0.0, 0.5 * filtered_width - filtered_offset);
      const double ratio = filtered_width /
                           std::max(0.1, raw_info.vehicle_required_width);
      width.state = ratio < 1.0
                        ? SliceState::BLOCKED
                        : (ratio <= config_.narrow_free_threshold_ratio
                               ? SliceState::NARROW
                               : SliceState::FREE);
    }
  }

  // Extract logical segments from physical obstacle support, not from the
  // gap-filled display/planning boundary. On a genuinely wide road, restore
  // unsupported slices to FREE so scattered groups retain their identity.
  std::vector<SliceWidthInfo> classification_width_infos = current_width_infos;
  const bool road_itself_is_wide =
      road_width / std::max(0.1, raw_info.vehicle_required_width) >
      config_.narrow_free_threshold_ratio;
  if (road_itself_is_wide) {
    for (size_t i = 0; i < classification_width_infos.size(); ++i) {
      if (!physical_slice_has_obstacle[i] &&
          classification_width_infos[i].road_width /
              std::max(0.1, raw_info.vehicle_required_width) >
                  config_.narrow_free_threshold_ratio) {
        classification_width_infos[i].state = SliceState::FREE;
        classification_width_infos[i].has_obstacle = false;
      }
    }
  }
  // Missing sparse returns are not proof of free space. Reset immediately
  // only when a valid dense map explicitly observes the previous corridor
  // (including its old obstacle faces) as free and the road is wide there.
  if (scene_candidate_.valid && obstacle_map_context.obstacle_map_valid &&
      obstacle_map_context.resolution > 0.0 && obstacle_map_context.width > 0 &&
      obstacle_map_context.height > 0 &&
      obstacle_map_context.occupancy_grid.size() ==
          static_cast<size_t>(obstacle_map_context.width) * obstacle_map_context.height) {
    PathPoint start, end;
    double l = 0.0;
    bool observed_open = ProjectToReference(route_context.local_reference_points,
        scene_candidate_.start.x, scene_candidate_.start.y, &start, &l) &&
        ProjectToReference(route_context.local_reference_points,
        scene_candidate_.end.x, scene_candidate_.end.y, &end, &l);
    const auto& map = obstacle_map_context;
    const double step = std::max(0.02, std::min(config_.slice_resolution, map.resolution));
    for (double s = start.s; observed_open && s <= end.s + 1e-6; s += step) {
      PathPoint reference;
      if (!ReferenceAtS(route_context.local_reference_points, s, &reference)) {
        observed_open = false;
        break;
      }
      const long index = static_cast<long>(NearestStationIndex(slices, s));
      if (index < 0 || static_cast<size_t>(index) >= slice_count ||
          road_left[index].safe - road_right[index].safe <=
              raw_info.vehicle_required_width * config_.narrow_free_threshold_ratio) {
        observed_open = false;
        break;
      }
      for (double lateral = -scene_candidate_.right_width - safety_buffer;
           observed_open && lateral <= scene_candidate_.left_width + safety_buffer + 1e-6;
           lateral += step) {
        const auto point = OffsetReference(reference, lateral);
        const double dx = point.x - map.origin.x, dy = point.y - map.origin.y;
        const int col = static_cast<int>(std::floor(
            (std::cos(map.origin.yaw) * dx + std::sin(map.origin.yaw) * dy) / map.resolution));
        const int row = static_cast<int>(std::floor(
            (-std::sin(map.origin.yaw) * dx + std::cos(map.origin.yaw) * dy) / map.resolution));
        if (col < 0 || row < 0 || col >= map.width || row >= map.height) {
          observed_open = false;
          break;
        }
        const int value = map.occupancy_grid[static_cast<size_t>(row) * map.width + col];
        if (value < 0 || value / 100.0 >= config_.occupancy_threshold) observed_open = false;
      }
    }
    // Sparse/region occupancy is another current observation of the same
    // map: do not let an inconsistent free grid override its candidate.
    bool current_narrow = false;
    for (const auto& width : classification_width_infos)
      if (width.s >= start.s - 1e-6 && width.s <= end.s + 1e-6 &&
          width.state != SliceState::FREE) current_narrow = true;
    if (observed_open && !current_narrow) {
      boundary_observations_.clear();
      if (!confirmed_narrow_) ResetPassageHistory("observed_open_space");
      // Once confirmed, ordinary exit_confirm_frames still governs exit.
    }
  }

  const std::vector<NarrowSegment> candidates =
      ExtractSegments(classification_width_infos);
  constexpr double kCandidateLengthTolerance = 1e-6;
  PathPoint associated_start, associated_end;
  double association_lateral = 0.0;
  const bool association_projected = scene_candidate_.valid &&
      ProjectToReference(route_context.local_reference_points, scene_candidate_.start.x,
          scene_candidate_.start.y, &associated_start, &association_lateral, true) &&
      ProjectToReference(route_context.local_reference_points, scene_candidate_.end.x,
          scene_candidate_.end.y, &associated_end, &association_lateral, true);
  const auto current_support = [&](const NarrowSegment& segment) {
    for (size_t i=0; i<slice_count; ++i) {
      if (slices[i].s < segment.start_s-1e-6 || slices[i].s > segment.end_s+1e-6) continue;
      const bool left = physical_left_support[i] && left_evidence[i].trusted &&
          observed_left_faces[i]-safety_buffer < road_left[i].safe;
      const bool right = physical_right_support[i] && right_evidence[i].trusted &&
          observed_right_faces[i]+safety_buffer > road_right[i].safe;
      if (left || right || (!segment.has_obstacle && road_left[i].trusted &&
                           road_right[i].trusted)) return true;
    }
    return false;
  };
  const bool current_passage_unpassed = association_projected &&
      route_context.matched_s <= associated_end.s+vehicle_state.vehicle_length;
  const NarrowSegment* associated_observation = nullptr;
  if (current_passage_unpassed) {
    for (const auto& candidate : candidates) {
      if (candidate.end_s < associated_start.s-1e-6 ||
          candidate.start_s > associated_end.s+1e-6 || !current_support(candidate)) continue;
      if (!associated_observation || candidate.start_s < associated_observation->start_s)
        associated_observation = &candidate;
    }
  }
  std::vector<NarrowSegment> segments;
  for (const auto& candidate : candidates) {
    const bool positive_length = std::isfinite(candidate.length) &&
        candidate.length > kCandidateLengthTolerance;
    const bool entry_length_qualified = positive_length &&
        candidate.length + kCandidateLengthTolerance >= config_.min_narrow_length;
    LOG(INFO) << "[CandidateLength] candidate_length=" << candidate.length
              << " entry_length_qualified=" << entry_length_qualified
              << " scene_confirmed=" << confirmed_narrow_
              << " positive_length=" << positive_length;
    if (positive_length && (confirmed_narrow_ || entry_length_qualified)) {
      segments.push_back(candidate);
    }
  }
  // 段提取结果：列出所有候选窄通道段的几何与宽度，便于判断为何选中某段。
  LOG(INFO) << "[Segments] count=" << segments.size();
  for (size_t si = 0; si < segments.size(); ++si) {
    const auto& seg = segments[si];
    LOG(INFO) << "[Segment#" << si << "] s=[" << seg.start_s << "," << seg.end_s
              << "] len=" << seg.length
              << " min_avail=" << seg.min_available_width
              << " min_left=" << seg.min_left_width
              << " min_right=" << seg.min_right_width
              << " road_w=" << seg.road_width
              << " passable=" << (seg.passable ? 1 : 0)
              << " has_obstacle=" << (seg.has_obstacle ? 1 : 0)
              << " boundary_limited=" << (seg.boundary_limited ? 1 : 0);
  }
  if (segments.empty() || (associated_observation &&
      std::abs(associated_observation->length) <= kCandidateLengthTolerance)) {
    // A single currently observed pinch can maintain an established passage,
    // but cannot establish its longitudinal extent or generate a new path.
    // Keep the last positive-length association rather than shrinking it to
    // a point. No age limit applies while real matching evidence continues.
    if (confirmed_narrow_ && scene_candidate_.valid) {
      PathPoint old_start, old_end;
      double lateral = 0.0;
      const bool projected = ProjectToReference(route_context.local_reference_points,
          scene_candidate_.start.x, scene_candidate_.start.y, &old_start, &lateral, true) &&
          ProjectToReference(route_context.local_reference_points,
          scene_candidate_.end.x, scene_candidate_.end.y, &old_end, &lateral, true);
      for (const auto& candidate : candidates) {
        if (associated_observation && &candidate != associated_observation) continue;
        if (!projected || !std::isfinite(candidate.length) ||
            std::abs(candidate.length) > kCandidateLengthTolerance ||
            candidate.start_s < old_start.s - kCandidateLengthTolerance ||
            candidate.start_s > old_end.s + kCandidateLengthTolerance) continue;
        const long index = static_cast<long>(NearestStationIndex(slices, candidate.start_s));
        if (index < 0 || static_cast<size_t>(index) >= slice_count) continue;
        const size_t i = static_cast<size_t>(index);
        const bool real_left = physical_left_support[i] && left_evidence[i].trusted &&
            observed_left_faces[i] - safety_buffer < road_left[i].safe;
        const bool real_right = physical_right_support[i] && right_evidence[i].trusted &&
            observed_right_faces[i] + safety_buffer > road_right[i].safe;
        // Neither a bridge nor a historical face may provide the pinch.
        if (!(real_left && (real_right || road_right[i].trusted)) &&
            !(real_right && road_left[i].trusted)) continue;
        const auto observed_width = ComputeSliceWidth(candidate.start_s,
            road_left[i].safe - road_right[i].safe, road_left[i].safe, road_right[i].safe,
            real_left ? observed_left_faces[i] - safety_buffer
                      : std::numeric_limits<double>::max(),
            real_right ? observed_right_faces[i] + safety_buffer
                       : -std::numeric_limits<double>::max(),
            true, raw_info.vehicle_required_width, true);
        const double boundary_drift = std::max(
            std::abs(observed_width.left_available_width - scene_candidate_.left_width),
            std::abs(observed_width.right_available_width - scene_candidate_.right_width));
        // Identity follows the same observed world-space pinch. Width changes
        // are checked for safety below, not used to erase its association.
        if (observed_width.state == SliceState::FREE) continue;
        pending_scene_candidate_ = SceneCandidate();
        pending_scene_frames_ = 0;
        NarrowPassageInfo held = last_confirmed_info_;
        held.generated_centerline.clear();
        held.entry_path_ready = false;
        held.entry_observation_frames = 0;
        // Current blocking evidence must not be hidden by a held scene.
        if (observed_width.state == SliceState::BLOCKED) {
          held.available_width = observed_width.available_width;
          held.passage_width = observed_width.available_width;
          held.geometry_passable = held.passable = false;
          held.need_stop = true;
        }
        std::vector<PathPoint> reference_history;
        const char* validation = observed_width.state == SliceState::BLOCKED || !held.passable
            ? "reference_passage_blocked"
            : ValidateReferenceHistory(vehicle_state, route_context, obstacle_map_context,
                                       current_width_infos, &reference_history);
        const bool reused = std::string(validation) == "none";
        if (reused) {
          held.generated_centerline = std::move(reference_history);
          held.entry_path_ready = true;
          held.entry_path_start_s = held.generated_centerline.front().s;
          PathPoint gate;
          double gate_l = 0.0;
          ProjectToReference(route_context.local_reference_points, locked_entry_world_.x,
              locked_entry_world_.y, &gate, &gate_l, true);
          held.entry_s = gate.s;
          held.entry_distance = gate.s - route_context.matched_s;
          held.narrow_start_s = old_start.s;
          held.narrow_end_s = old_end.s;
          held.narrow_length = old_end.s - old_start.s;
          held.vehicle_required_width = held.geometry_required_width =
              vehicle_state.vehicle_width + 0.1;
          held.channel_profile_s.clear();
          held.channel_profile_left_width.clear();
          held.channel_profile_right_width.clear();
          held.channel_profile_available_width.clear();
          held.channel_profile_center_offset.clear();
          for (auto& point : held.generated_centerline) {
            const long sample = static_cast<long>(NearestStationIndex(current_width_infos, point.s));
            const auto& width = current_width_infos[std::min(current_width_infos.size() - 1,
                static_cast<size_t>(std::max(0L, sample)))];
            held.channel_profile_s.push_back(point.s);
            held.channel_profile_left_width.push_back(width.left_available_width);
            held.channel_profile_right_width.push_back(width.right_available_width);
            held.channel_profile_available_width.push_back(width.available_width);
            held.channel_profile_center_offset.push_back(point.l);
            point.velocity = held.recommended_speed;
          }
        }
        LOG(INFO) << "[ZeroLengthBottleneck] candidate_s=" << candidate.start_s
                  << " candidate_matches_current_passage=1 real_left=" << real_left
                  << " real_right=" << real_right << " boundary_drift=" << boundary_drift
                  << " scene_confirmed=1 exit_count_reset=1";
        LOG(INFO) << "[ReferenceGeneration] reference_path_generated=" << reused
                  << " point_count=" << held.generated_centerline.size()
                  << " reference_source=" << (reused ? "history" : "none")
                  << " history_reused=" << reused << " history_age_frames=" << history_hold_frames_
                  << " reference_validation_result=" << validation
                  << " generation_failure_reason=" << validation << " execution_checked=0";
        return ApplyTemporalFilter(held, true);
      }
    }
    const auto min_width = std::min_element(
        width_infos.begin(), width_infos.end(),
        [](const SliceWidthInfo& lhs, const SliceWidthInfo& rhs) {
          return lhs.available_width < rhs.available_width;
        });
    if (min_width != width_infos.end()) {
      raw_info.channel_width_class = ChannelWidthClass::WIDE;
      raw_info.width_ratio = min_width->available_width /
                             std::max(0.1, vehicle_state.vehicle_width);
      raw_info.road_width = min_width->road_width;
      raw_info.available_width = min_width->available_width;
      raw_info.passage_width = min_width->available_width;
      raw_info.geometry_required_width =
          vehicle_state.vehicle_width + 0.1;
      raw_info.geometry_passable = true;
      raw_info.kinematic_passable = true;
    }
    LOG(INFO) << "[NarrowDetect] no eligible segments found, candidates=" << candidates.size()
              << ", slices=" << slice_count
              << ", min_width=" << (min_width != width_infos.end() ? min_width->available_width : -1.0)
              << ", confirmed_narrow=" << confirmed_narrow_;
    return ApplyTemporalFilter(raw_info, false);
  }

  // Select the segment that contains the current match, otherwise the first
  // segment ahead. BuildSlices intentionally retains several metres behind
  // the vehicle for rear-clearance handling; selecting the globally smallest
  // start_s made a passed obstacle remain the primary corridor while geometry
  // validation examined only forward slices.
  const NarrowSegment* nearest_segment = nullptr;
  if (associated_observation && associated_observation->length > kCandidateLengthTolerance)
    nearest_segment = associated_observation;
  for (const auto& segment : segments) {
    if (nearest_segment) break;
    if (segment.start_s <= route_context.matched_s + 1e-6 &&
        segment.end_s >= route_context.matched_s - 1e-6) {
      nearest_segment = &segment;
      break;
    }
  }
  if (nearest_segment == nullptr) {
    for (const auto& segment : segments) {
      if (segment.end_s < route_context.matched_s - 1e-6) {
        continue;
      }
      if (nearest_segment == nullptr ||
          segment.start_s < nearest_segment->start_s) {
        nearest_segment = &segment;
      }
    }
  }
  if (nearest_segment == nullptr) {
    // Only a rear corridor remains. Keep the closest rear segment available
    // for the decision-layer rear-clearance state, not the oldest one.
    nearest_segment = &segments.front();
    for (const auto& segment : segments) {
      if (segment.end_s > nearest_segment->end_s) {
        nearest_segment = &segment;
      }
    }
  }

  PathPoint candidate_start, candidate_end;
  if (!ReferenceAtS(route_context.local_reference_points, nearest_segment->start_s,
                    &candidate_start) ||
      !ReferenceAtS(route_context.local_reference_points, nearest_segment->end_s,
                    &candidate_end)) {
    ResetPassageHistory("candidate_projection_failed");
    return ApplyTemporalFilter(raw_info, false);
  }
  bool candidate_matches_current_passage = false;
  if (scene_candidate_.valid) {
    PathPoint old_start, old_end;
    double lateral = 0.0;
    const bool projected = ProjectToReference(route_context.local_reference_points,
        scene_candidate_.start.x, scene_candidate_.start.y, &old_start, &lateral, true) &&
        ProjectToReference(route_context.local_reference_points,
        scene_candidate_.end.x, scene_candidate_.end.y, &old_end, &lateral, true);
    const double gap = std::max(nearest_segment->start_s, old_start.s) -
                       std::min(nearest_segment->end_s, old_end.s);
    candidate_matches_current_passage = current_passage_unpassed && projected &&
        gap <= 1e-6 && current_support(*nearest_segment);
    if (!candidate_matches_current_passage) {
      if (confirmed_narrow_) {
        PathPoint pending_start, pending_end;
        const bool pending_projected = pending_scene_candidate_.valid &&
            ProjectToReference(route_context.local_reference_points,
                pending_scene_candidate_.start.x, pending_scene_candidate_.start.y,
                &pending_start, &lateral, true) &&
            ProjectToReference(route_context.local_reference_points,
                pending_scene_candidate_.end.x, pending_scene_candidate_.end.y,
                &pending_end, &lateral, true);
        const bool stable_pending = pending_projected &&
            std::max(pending_start.s, nearest_segment->start_s) <=
                std::min(pending_end.s, nearest_segment->end_s)+1e-6 &&
            std::hypot(candidate_start.x-pending_scene_candidate_.start.x,
                       candidate_start.y-pending_scene_candidate_.start.y) <=
                config_.entry_candidate_max_drift;
        pending_scene_frames_ = stable_pending ? pending_scene_frames_+1 : 1;
        pending_scene_candidate_ = {true,candidate_start,candidate_end,
            nearest_segment->min_left_width,nearest_segment->min_right_width};
        const bool qualified = nearest_segment->length+1e-6 >= config_.min_narrow_length;
        const bool old_lost = !current_passage_unpassed ||
            exit_count_+1 >= config_.exit_confirm_frames;
        if (!qualified || !old_lost || pending_scene_frames_ < config_.enter_confirm_frames) {
          LOG(INFO) << "[CandidateSwitch] pending_frames=" << pending_scene_frames_
                    << " old_lost=" << old_lost << " gap=" << gap;
          return ApplyTemporalFilter(raw_info, false);
        }
        ResetPassageHistory("confirmed_candidate_switch");
      } else {
        ResetPassageHistory("different_unconfirmed_candidate");
      }
    } else {
      pending_scene_candidate_ = SceneCandidate();
      pending_scene_frames_ = 0;
    }
  }
  const bool entry_length_qualified = nearest_segment->length +
      kCandidateLengthTolerance >= config_.min_narrow_length;
  LOG(INFO) << "[CandidateAdmission] candidate_length=" << nearest_segment->length
            << " candidate_matches_current_passage=" << candidate_matches_current_passage
            << " entry_length_qualified=" << entry_length_qualified
            << " scene_confirmed=" << confirmed_narrow_;
  // Association may have reset confirmation. An unrelated short candidate
  // must never inherit the old passage's relaxed length gate or entry lock.
  if (!confirmed_narrow_ && !entry_length_qualified) {
    return ApplyTemporalFilter(raw_info, false);
  }
  // Keep the identity's observed world-space extent while it is unpassed.
  // A transiently visible suffix must not move the entrance to a far group.
  const PathPoint identity_start = candidate_matches_current_passage &&
      associated_start.s < nearest_segment->start_s ? scene_candidate_.start : candidate_start;
  const PathPoint identity_end = candidate_matches_current_passage &&
      associated_end.s > nearest_segment->end_s ? scene_candidate_.end : candidate_end;
  scene_candidate_ = {true, identity_start, identity_end,
      nearest_segment->min_left_width, nearest_segment->min_right_width};
  LOG(INFO) << "[SceneCandidate] start_world=(" << candidate_start.x << "," << candidate_start.y
            << ") end_world=(" << candidate_end.x << "," << candidate_end.y
            << ") observed=1 enter_count_before=" << enter_count_;

  // 选中段详情（包含当前匹配点或前方最近段）。
  LOG(INFO) << "[SegmentSel] matched_s=" << route_context.matched_s
            << " selected s=[" << nearest_segment->start_s << ","
            << nearest_segment->end_s << "] len=" << nearest_segment->length
            << " min_avail=" << nearest_segment->min_available_width
            << " min_left=" << nearest_segment->min_left_width
            << " min_right=" << nearest_segment->min_right_width;

  // 填充输出（文档 §13/§15）。
  raw_info.is_narrow_passage = true;
  raw_info.road_width = std::abs(nearest_segment->road_width);
  raw_info.available_width = nearest_segment->min_available_width;
  raw_info.left_available_width = nearest_segment->min_left_width;
  raw_info.right_available_width = nearest_segment->min_right_width;

  // 修复 §1 一致性约束：p10 分位数可能使 left+right 超过实际瓶颈宽度。
  // 按比例缩放到 available_width 的 1.2 倍以内，保证中心线偏移不会超出物理走廊。
  {
    const double sum = raw_info.left_available_width + raw_info.right_available_width;
    const double max_allowed = raw_info.available_width * 1.2;
    if (sum > max_allowed && sum > 1e-6) {
      const double scale = max_allowed / sum;
      raw_info.left_available_width *= scale;
      raw_info.right_available_width *= scale;
    }
  }

  raw_info.narrow_start_s = nearest_segment->start_s;
  raw_info.narrow_end_s = nearest_segment->end_s;
  raw_info.narrow_length = nearest_segment->length;
  raw_info.safety_margin =
      raw_info.available_width - vehicle_state.vehicle_width;
  raw_info.narrow_reason = ClassifyReason(*nearest_segment);

  // Scattered rectangles remain independent collision objects, but all
  // obstacle pairs belonging to one logical passage need one continuous
  // planning corridor. A rectangle end often intersects only one side of a
  // slice; using that one-sided sample as an interpolation anchor creates the
  // large zig-zag boundary seen in RViz. Use only samples whose left and right
  // sides are both physically obstacle-limited, then interpolate those inner
  // faces across the gaps between them. The interpolation must stop at the
  // outermost anchor: holding a tight face over the rest of the logical
  // segment projects one short obstacle pair across metres of open road, and
  // because the published profile is fed back as the temporal stabilizer's
  // previous value, that fabricated corridor then latches and never widens.
  // Collision validation still uses the original rectangles, so this is only
  // a conservative planning corridor and does not fabricate collision
  // occupancy.
  std::vector<SliceWidthInfo> connected_scattered_width_infos =
      measured_width_infos;
  // Guide-line target for a scattered passage: the free-space centre of the
  // connected corridor, held across the whole logical segment and not just
  // between the outermost anchors. Only the pinch itself is bilaterally
  // constrained, but the vehicle has to be lined up with it before arriving,
  // so the target has to start early enough for a steering-feasible ramp.
  std::vector<double> scattered_center_target(measured_width_infos.size(), 0.0);
  std::vector<char> scattered_center_valid(measured_width_infos.size(), 0);
  if (raw_info.narrow_reason ==
      NarrowReason::SCATTERED_OBSTACLE_NARROW) {
    constexpr double kObstacleLimitedTolerance = 0.10;
    std::vector<size_t> bilateral_anchors;
    for (size_t i = 0; i < measured_width_infos.size(); ++i) {
      const auto& measured = measured_width_infos[i];
      if (measured.s < nearest_segment->start_s - 1e-6 ||
          measured.s > nearest_segment->end_s + 1e-6) {
        continue;
      }
      const bool left_obstacle_limited =
          physical_left_support[i] &&
          measured.left_available_width <
          left_boundary_l - kObstacleLimitedTolerance;
      const bool right_obstacle_limited =
          physical_right_support[i] &&
          measured.right_available_width <
          -right_boundary_l - kObstacleLimitedTolerance;
      if (measured.has_obstacle && left_obstacle_limited &&
          right_obstacle_limited) {
        bilateral_anchors.push_back(i);
      }
    }

    // 零散通道双侧锚点：只有左右两面都被障碍物限制的切片才能作为
    // 插值锚点。anchor=0 时 scattered_center 全部无效，中心会回退到路网中心。
    LOG(INFO) << "[ScatterAnchor] reason=SCATTERED bilateral_anchors="
              << bilateral_anchors.size()
              << (bilateral_anchors.empty()
                      ? ""
                      : " anchor_s=[" +
                            std::to_string(
                                measured_width_infos[bilateral_anchors.front()].s) +
                            "," +
                            std::to_string(
                                measured_width_infos[bilateral_anchors.back()].s) +
                            "]");

    if (!bilateral_anchors.empty()) {
      const size_t anchor_begin = bilateral_anchors.front();
      const size_t anchor_end = bilateral_anchors.back();
      size_t upper_anchor = 0;
      // 修复：循环扩展到所有切片（而非仅到 anchor_end），使单锚点的物理中心
      // 传播到整个段。当 bilateral_anchors=1（仅 s=0）时，原逻辑只在 j=0 设置
      // scattered_center_valid=true，其余切片回退到 0.0（参考线），导致中心线
      // 不在物理中心。现在所有 j 都拿到锚点的物理中心，保证中心线跟随障碍物。
      for (size_t j = 0; j < measured_width_infos.size(); ++j) {
        // Hold the first anchor's face backwards over the whole approach: the
        // vehicle has to be lined up with the pinch before it arrives, and a
        // target that only starts at the segment boundary leaves no room for a
        // steering-feasible ramp. Past the last anchor, hold the last anchor's
        // face forward so the centerline stays at the physical center (not 0).
        const size_t clamped = std::max(anchor_begin, std::min(anchor_end, j));
        while (upper_anchor + 1 < bilateral_anchors.size() &&
               bilateral_anchors[upper_anchor] < clamped) {
          ++upper_anchor;
        }
        const size_t upper = bilateral_anchors[upper_anchor];
        const size_t lower =
            upper_anchor == 0 ? upper : bilateral_anchors[upper_anchor - 1];
        double ratio = 0.0;
        if (upper != lower) {
          ratio = static_cast<double>(clamped - lower) /
                  static_cast<double>(upper - lower);
          ratio = std::max(0.0, std::min(1.0, ratio));
        }
        const double held_left =
            measured_width_infos[lower].left_available_width +
            ratio * (measured_width_infos[upper].left_available_width -
                     measured_width_infos[lower].left_available_width);
        const double held_right =
            measured_width_infos[lower].right_available_width +
            ratio * (measured_width_infos[upper].right_available_width -
                     measured_width_infos[lower].right_available_width);
        scattered_center_target[j] = 0.5 * (held_left - held_right);
        scattered_center_valid[j] = 1;
        if (j < anchor_begin || j > anchor_end) {
          continue;
        }
        auto& connected = connected_scattered_width_infos[j];
        connected.left_available_width = held_left;
        connected.right_available_width = held_right;
        connected.available_width = held_left + held_right;
        connected.has_obstacle = true;
        connected.state = connected.available_width + 1e-6 <
                                  raw_info.vehicle_required_width
                              ? SliceState::BLOCKED
                              : SliceState::NARROW;
      }

      // Neither end of the held corridor may arrive in a single slice: the
      // profile is consumed as a continuous planning wall, so jumping from the
      // measured road width straight onto a held inner face reads as a wall
      // appearing out of nowhere. Walk outwards from each end of the anchor
      // span and reopen towards the measured width by at most a fixed amount
      // per slice. That keeps the boundary continuous while still stopping the
      // extrapolation: the ramp reopens completely, so open road is published
      // as open and the temporal stabilizer is never fed a corridor it can
      // never widen out of again.
      constexpr double kMaximumCorridorReopenPerSlice = 0.15;
      const auto reopen_towards = [](double held, double measured_value) {
        const double delta = measured_value - held;
        if (std::abs(delta) <= kMaximumCorridorReopenPerSlice) {
          return measured_value;
        }
        return held + (delta > 0.0 ? kMaximumCorridorReopenPerSlice
                                   : -kMaximumCorridorReopenPerSlice);
      };
      const auto reopen_side = [&](size_t start, int direction) {
        for (size_t j = start; j < measured_width_infos.size();
             j = static_cast<size_t>(static_cast<ptrdiff_t>(j) + direction)) {
          const size_t inner = static_cast<size_t>(
              static_cast<ptrdiff_t>(j) - direction);
          const auto& measured = measured_width_infos[j];
          const double left = reopen_towards(
              connected_scattered_width_infos[inner].left_available_width,
              measured.left_available_width);
          const double right = reopen_towards(
              connected_scattered_width_infos[inner].right_available_width,
              measured.right_available_width);
          const bool fully_reopened =
              std::abs(left - measured.left_available_width) < 1e-6 &&
              std::abs(right - measured.right_available_width) < 1e-6;
          if (fully_reopened) {
            return;
          }
          auto& connected = connected_scattered_width_infos[j];
          connected.left_available_width = left;
          connected.right_available_width = right;
          connected.available_width = left + right;
          connected.has_obstacle = true;
          connected.state = connected.available_width + 1e-6 <
                                    raw_info.vehicle_required_width
                                ? SliceState::BLOCKED
                                : SliceState::NARROW;
        }
      };
      if (anchor_begin > 0) {
        reopen_side(anchor_begin - 1, -1);
      }
      reopen_side(anchor_end + 1, +1);
    }
  }
  const std::vector<SliceWidthInfo>& profile_width_infos =
      raw_info.narrow_reason == NarrowReason::SCATTERED_OBSTACLE_NARROW
          ? connected_scattered_width_infos
          : width_infos;

  raw_info.width_ratio = raw_info.available_width /
                         std::max(0.1, vehicle_state.vehicle_width);
  if (raw_info.width_ratio >= 2.0) {
    raw_info.channel_width_class = ChannelWidthClass::MEDIUM;
  } else if (raw_info.width_ratio >= 1.2) {
    raw_info.channel_width_class = ChannelWidthClass::NARROW;
  } else {
    raw_info.channel_width_class = ChannelWidthClass::EXTREME_NARROW;
  }

  // Stage 2: form the feasible lateral interval at every slice, then create
  // a smoothed center reference inside that interval.  Geometry uses the real
  // vehicle width plus 0.05 m on each side; the later final safety acceptance
  // remains responsible for the exact vehicle rectangle.
  constexpr double kGeometrySideMargin = 0.05;
  raw_info.geometry_required_width =
      vehicle_state.vehicle_width + 2.0 * kGeometrySideMargin;
  raw_info.geometry_passable = true;
  std::vector<size_t> profile_indices;
  std::vector<double> raw_offsets;
  std::vector<double> offset_lower_bounds;
  std::vector<double> offset_upper_bounds;
  // The reference match is not the rear of the vehicle. Retain measured
  // corridor slices behind it until the complete body has cleared them;
  // otherwise the previous scattered obstacle pair disappears exactly when
  // the vehicle reaches the next pair. BuildSlices already provides the same
  // rear observation window, this bound controls the published profile.
  const double profile_retain_start_s = std::min(
      std::max(nearest_segment->start_s,
               route_context.matched_s -
                   std::max(0.0, vehicle_state.vehicle_length)),
      route_context.matched_s);
  // Straightening back out of a shifted corridor takes as much room as
  // entering it. Ending the guide line at the segment boundary forces that
  // return into whatever few slices are left and blows the curvature budget,
  // so keep solving past the boundary until the line is back on the centre.
  // 修复 §6：延伸长度改为可配置参数，保证出窄通道后有足够引导。
  const double centerline_return_length =
      std::max(2.0, config_.centerline_return_length);
  // 修复 §11：出口保持段 = max(配置值, 车长)，保证车尾完全通过窄通道末端
  // 后才开始回归全局路径，避免车尾与窄通道碰撞。
  const double exit_hold_length =
      std::max(config_.centerline_exit_hold_length,
               std::max(0.0, vehicle_state.vehicle_length));
  // Sampling holes may shorten the current observation without proving that
  // the previously observed end is clear. Plan through that world-space end
  // while the same passage is unpassed; retain current measured widths and
  // all safety checks, and never extrapolate beyond today's route/slices.
  const double planning_exit_s = candidate_matches_current_passage && confirmed_narrow_
      ? std::max(nearest_segment->end_s,associated_end.s) : nearest_segment->end_s;
  const double profile_end_s =
      std::min(planning_exit_s + exit_hold_length +
                   centerline_return_length,
               slices.empty() ? nearest_segment->end_s : slices.back().s);
  for (size_t i = 0; i < profile_width_infos.size(); ++i) {
    if (profile_width_infos[i].s + 1e-6 < profile_retain_start_s ||
        profile_width_infos[i].s - 1e-6 > profile_end_s) {
      continue;
    }
    const auto& width = profile_width_infos[i];
    profile_indices.push_back(i);
    raw_info.channel_profile_s.push_back(width.s);
    raw_info.channel_profile_left_width.push_back(width.left_available_width);
    raw_info.channel_profile_right_width.push_back(width.right_available_width);
    raw_info.channel_profile_available_width.push_back(width.available_width);

    const double half_required = 0.5 * raw_info.geometry_required_width;
    const double lower = -width.right_available_width + half_required;
    const double upper = width.left_available_width - half_required;
    if (scattered_center_valid[i]) {
      // Both faces of the connected corridor are physically obstacle-limited
      // somewhere in this passage, so pass midway between them. Clamping to
      // the road-network centre here would hug the limiting obstacle with
      // only the geometry margin while the other side stays metres clear.
      raw_offsets.push_back(lower <= upper
                                ? std::max(lower, std::min(upper, scattered_center_target[i]))
                                : 0.5 * (lower + upper));
    } else if (raw_info.narrow_reason ==
               NarrowReason::SCATTERED_OBSTACLE_NARROW) {
      // No bilateral anchor at all: every face in this segment comes from one
      // side only, so its midpoint swings roughly a metre toward the open
      // road. Preserve the road-network centre whenever it is feasible and
      // move only by the minimum amount required for clearance.
      raw_offsets.push_back(lower <= upper
                                ? std::max(lower, std::min(upper, 0.0))
                                : 0.5 * (lower + upper));
    } else {
      // A continuous narrow corridor uses its physical free-space centre,
      // including deliberately shifted corridors in S06/S07.
      raw_offsets.push_back(0.5 * (lower + upper));
    }
    offset_lower_bounds.push_back(lower);
    offset_upper_bounds.push_back(upper);
    if (lower > upper && raw_info.geometry_passable) {
      raw_info.geometry_passable = false;
      raw_info.geometry_failure_s = width.s;
      raw_info.geometry_failure_x = slices[i].x;
      raw_info.geometry_failure_y = slices[i].y;
    }
  }

  // ======== 诊断：逐切片面来源明细（定位中心线不在障碍物中间的根因）========
  // 每帧仅对选中段的 profile 切片输出，可用单一时间戳 grep。
  //   obsL/obsR = 聚合+补齐+平滑后的障碍物面横向位置（左正右负，已含 buffer）；
  //   roadL/roadR = 道路边界；physL/physR = 该切片是否有真实障碍物支持（1=测量，0=插值）；
  //   finL/finR = ComputeSliceWidth 输出的最终可用宽度；center = 0.5*(finL-finR)。
  // 若 physL/physR 大量为 0，说明面主要来自插值而非真实障碍物，中心自然被拉向路网中心。
  for (size_t j = 0; j < profile_indices.size(); ++j) {
    const size_t i = profile_indices[j];
    const auto& width = profile_width_infos[i];
    const double obsL = left_obstacle_min_l[i];
    const double obsR = right_obstacle_max_l[i];
    LOG(INFO) << "[SliceFace] s=" << width.s
              << " obsL=" << (obsL < 1e30 ? obsL : 999.0)
              << " obsR=" << (obsR > -1e30 ? obsR : -999.0)
              << " roadL=" << road_left[i].safe
              << " roadR=" << road_right[i].safe
              << " left_source=" << static_cast<int>(obsL < road_left[i].safe ?
                    left_evidence[i].source : road_left[i].source)
              << " right_source=" << static_cast<int>(obsR > road_right[i].safe ?
                    right_evidence[i].source : road_right[i].source)
              << " road_boundary_trusted=" << road_left[i].trusted << "," << road_right[i].trusted
              << " physL=" << (physical_left_support[i] ? 1 : 0)
              << " physR=" << (physical_right_support[i] ? 1 : 0)
              << " finL=" << width.left_available_width
              << " finR=" << width.right_available_width
              << " center=" << 0.5 * (width.left_available_width -
                                      width.right_available_width);
  }

  // Entrance geometry is observed independently of the path publication gate.
  // It is expressed in world coordinates so a rolling route's s=0 cannot move
  // an already accepted entrance.
  PathPoint entry_reference, start_reference;
  double entry_offset = 0.0, vehicle_l = 0.0;
  const auto& reference_points = route_context.local_reference_points;
  const bool have_start = ProjectToReference(reference_points, vehicle_state.x,
      vehicle_state.y, &start_reference, &vehicle_l);
  bool have_observed_entry = false;
  EntrySource observed_entry_source = EntrySource::None;
  double observed_entry_s = 0.0, observed_entry_l = 0.0;
  const double pair_gap = std::max(config_.slice_resolution,
                                   config_.entry_pair_max_s_gap);
  // Staggered left/right returns may occupy adjacent slices. Pair real
  // observations locally; neither gap-filled faces nor road-width fallback
  // can masquerade as a measured opposing cargo boundary.
  for (size_t i = 0; i < slices.size() && !have_observed_entry; ++i) {
    if (!physical_left_support[i] ||
        !left_evidence[i].trusted ||
        !std::isfinite(observed_left_faces[i]) ||
        observed_left_faces[i] <= 0.0 ||
        observed_left_faces[i] >= road_left[i].physical - 1e-3 ||
        slices[i].s < nearest_segment->start_s - pair_gap ||
        slices[i].s > nearest_segment->end_s + 1e-6) continue;
    for (size_t k = 0; k < slices.size(); ++k) {
      if (!physical_right_support[k] ||
          !right_evidence[k].trusted ||
          !std::isfinite(observed_right_faces[k]) ||
          observed_right_faces[k] >= 0.0 ||
          observed_right_faces[k] <= road_right[k].physical + 1e-3 ||
          std::abs(slices[k].s - slices[i].s) > pair_gap + 1e-6 ||
          slices[k].s < nearest_segment->start_s - pair_gap ||
          slices[k].s > nearest_segment->end_s + 1e-6) continue;
      observed_entry_s = std::max(slices[i].s, slices[k].s);
      if (observed_entry_s < nearest_segment->start_s - 1e-6) continue;
      std::vector<double> left_faces, right_faces;
      for (size_t n = 0; n < slices.size(); ++n) {
        if (std::abs(slices[n].s - observed_entry_s) > pair_gap + 1e-6)
          continue;
        if (physical_left_support[n] && left_evidence[n].trusted && observed_left_faces[n] > 0.0 &&
            observed_left_faces[n] < road_left[n].physical - 1e-3)
          left_faces.push_back(observed_left_faces[n]);
        if (physical_right_support[n] && right_evidence[n].trusted && observed_right_faces[n] < 0.0 &&
            observed_right_faces[n] > road_right[n].physical + 1e-3)
          right_faces.push_back(observed_right_faces[n]);
      }
      std::sort(left_faces.begin(), left_faces.end());
      std::sort(right_faces.begin(), right_faces.end());
      if (left_faces.empty() || right_faces.empty()) continue;
      observed_entry_l = 0.5 * (left_faces[left_faces.size() / 2] +
                                right_faces[right_faces.size() / 2]);
      have_observed_entry = ReferenceAtS(reference_points, observed_entry_s,
                                        &entry_reference);
      if (have_observed_entry) observed_entry_source = EntrySource::BilateralObstacles;
      if (have_observed_entry) break;
    }
  }
  // Mixed gates need explicit road geometry on the open side. A scalar width
  // or search range cannot establish a physical entrance, even if valid.
  for (size_t i = 0; i < slice_count && !have_observed_entry; ++i) {
    if (slices[i].s < nearest_segment->start_s - 1e-6 ||
        slices[i].s > nearest_segment->end_s + 1e-6) continue;
    const bool left_observed = physical_left_support[i] && left_evidence[i].trusted &&
        observed_left_faces[i] > 0.0 &&
        observed_left_faces[i] < road_left[i].physical - 1e-3;
    const bool right_observed = physical_right_support[i] && right_evidence[i].trusted &&
        observed_right_faces[i] < 0.0 &&
        observed_right_faces[i] > road_right[i].physical + 1e-3;
    const bool mixed_left = left_observed && !right_observed && road_right[i].trusted;
    const bool mixed_right = right_observed && !left_observed && road_left[i].trusted;
    if (!mixed_left && !mixed_right) continue;
    // Require a second genuine same-side observation with a longitudinal
    // extent; one isolated cell cannot define a new physical gate.
    bool supported_extent = false;
    for (size_t k = i + 1; k < slice_count && slices[k].s - slices[i].s <= pair_gap + 1e-6; ++k) {
      const auto& evidence = mixed_left ? left_evidence[k] : right_evidence[k];
      const bool measured = mixed_left ? physical_left_support[k] : physical_right_support[k];
      if (measured && evidence.trusted &&
          std::abs(evidence.physical - (mixed_left ? observed_left_faces[i] : observed_right_faces[i])) <=
              config_.bridge_max_lateral_jump &&
          (mixed_left ? road_right[k].trusted : road_left[k].trusted) &&
          (mixed_left ? road_right_ids[k] == road_right_ids[i] :
                        road_left_ids[k] == road_left_ids[i])) supported_extent = true;
    }
    if (!supported_extent) continue;
    observed_entry_s = slices[i].s;
    observed_entry_l = 0.5 * ((mixed_left ? observed_left_faces[i] : road_left[i].physical) +
                              (mixed_right ? observed_right_faces[i] : road_right[i].physical));
    have_observed_entry = ReferenceAtS(reference_points, observed_entry_s, &entry_reference);
    if (have_observed_entry) observed_entry_source = EntrySource::MixedBoundary;
  }
  // A narrow road already present at the first visible slice has no observed
  // longitudinal entrance. Require an explicit wide -> narrow transition.
  for (size_t i = 1; i < slice_count && !have_observed_entry; ++i) {
    if (!road_left[i].trusted || !road_right[i].trusted ||
        !road_left[i - 1].trusted || !road_right[i - 1].trusted ||
        road_left_ids[i] != road_right_ids[i] ||
        road_left_ids[i - 1] != road_right_ids[i - 1] ||
        road_left_ids[i] != road_left_ids[i - 1]) continue;
    const double threshold = raw_info.vehicle_required_width * config_.narrow_free_threshold_ratio;
    if (road_left[i - 1].physical - road_right[i - 1].physical <= threshold ||
        road_left[i].physical - road_right[i].physical > threshold ||
        slices[i].s < nearest_segment->start_s - 1e-6 ||
        slices[i].s > nearest_segment->end_s + 1e-6) continue;
    observed_entry_s = slices[i].s;
    observed_entry_l = 0.5 * (road_left[i].physical + road_right[i].physical);
    have_observed_entry = ReferenceAtS(reference_points, observed_entry_s, &entry_reference);
    if (have_observed_entry) observed_entry_source = EntrySource::RoadNarrowing;
  }
  if (have_observed_entry && !entry_trajectory_locked_) {
    const auto candidate = OffsetReference(entry_reference, observed_entry_l);
    const bool stable = entry_candidate_valid_ &&
        entry_candidate_source_ == observed_entry_source &&
        std::hypot(candidate.x - entry_candidate_world_.x,
                   candidate.y - entry_candidate_world_.y) <=
            std::max(0.0, config_.entry_candidate_max_drift);
    entry_candidate_frames_ = stable ? entry_candidate_frames_ + 1 : 1;
    entry_candidate_valid_ = true;
    entry_candidate_source_ = observed_entry_source;
    // This cache is an observed gate, not a minimum-clearance guide offset.
    entry_candidate_world_.x = candidate.x;
    entry_candidate_world_.y = candidate.y;
    entry_candidate_world_.yaw = candidate.yaw;
  } else if (!have_observed_entry && !entry_trajectory_locked_) {
    entry_candidate_frames_ = 0;
  }
  const Pose& gate_world = entry_trajectory_locked_
                              ? locked_entry_world_ : entry_candidate_world_;
  bool have_gate = (entry_candidate_valid_ || entry_trajectory_locked_) &&
      ProjectToReference(reference_points, gate_world.x, gate_world.y,
                         &entry_reference, &entry_offset, true);
  if (have_gate) {
    raw_info.entry_center_valid = true;
    raw_info.entry_s = entry_reference.s;
    raw_info.entry_distance = entry_reference.s - route_context.matched_s;
    raw_info.entry_center_x = gate_world.x;
    raw_info.entry_center_y = gate_world.y;
    raw_info.entry_center_yaw = entry_reference.yaw;
    raw_info.entry_observation_frames = entry_candidate_frames_;
  }
  LOG(INFO) << "[EntryCandidate] observed=" << have_observed_entry
            << " source=" << static_cast<int>(observed_entry_source)
            << " valid=" << have_gate << " frames=" << entry_candidate_frames_
            << " matched_s=" << route_context.matched_s
            << " gate_s=" << raw_info.entry_s
            << " distance=" << raw_info.entry_distance
            << " midpoint_l=" << entry_offset
            << " world=(" << gate_world.x << "," << gate_world.y << ")"
            << " yaw=" << raw_info.entry_center_yaw;

  // Properties are still returned outside the approach range. No guide path
  // is published or copied out of history until the range/observation gates pass.
  const bool outside_approach = have_gate &&
      raw_info.entry_distance > config_.narrow_approach_distance + 1e-6;
  const bool observations_ready = entry_trajectory_locked_ ||
      (have_observed_entry && entry_candidate_frames_ >=
          std::max(1, config_.entry_confirm_frames));
  const bool connection_too_short = !entry_trajectory_locked_ && have_start &&
      have_gate && entry_reference.s - start_reference.s + 1e-6 <
          config_.entry_degenerate_connection_length;
  const bool properties_only = !have_gate || !have_start || outside_approach ||
      !observations_ready || connection_too_short;
  if (properties_only) {
    raw_info.generated_centerline.clear();
    raw_info.entry_path_ready = false;
    raw_info.passable = raw_info.geometry_passable;
    raw_info.kinematic_passable = true;  // No entrance path was evaluated.
    raw_info.recommended_speed = raw_info.passable ? 0.3 : 0.0;
    raw_info.need_stop = !raw_info.passable;
    raw_info.need_slow_down = raw_info.passable;
    raw_info.passage_width = raw_info.available_width;
    raw_info.single_vehicle_passable = raw_info.passable;
    raw_info.narrow_passage_id =
        raw_info.narrow_reason == NarrowReason::ROAD_BOUNDARY_NARROW
            ? "road_boundary_narrow_passage" : "obstacle_map_narrow_passage";
    history_centerline_valid_ = false;
    history_centerline_.clear();
    LOG(INFO) << "[EntryGate] ATTRIBUTES_ONLY far=" << outside_approach
              << " observed_ready=" << observations_ready
              << " short_connection=" << connection_too_short
              << " distance=" << raw_info.entry_distance
              << " approach=" << config_.narrow_approach_distance
              << " generation_failure_reason=" << (!have_gate ? "no_trusted_entry" :
                  !have_start ? "no_start_projection" : outside_approach ? "outside_approach" :
                  !observations_ready ? "entry_not_confirmed" : "degenerate_connection")
              << " reference_path_generated=0 point_count=0 history_reused=0";
    return ApplyTemporalFilter(raw_info, true);
  }

  bool new_entry_connection = !entry_trajectory_locked_;
  LOG(INFO) << "[EntryGeneration] vehicle_s=" << start_reference.s
            << " entry_s=" << entry_reference.s
            << " connection_length=" << entry_reference.s - start_reference.s
            << " recommended_length=" << config_.entry_min_connection_length
            << " minimum_length=" << config_.entry_degenerate_connection_length
            << " history_reused=" << !new_entry_connection;
  std::vector<PathPoint> constrained_entry_path = locked_entry_centerline_;
  if (new_entry_connection) {
    const double start_s = start_reference.s;
    const double gate_s = entry_reference.s;
    const double alignment = std::max(0.0, std::min(
        config_.entry_alignment_distance, 0.5 * (gate_s - start_s)));
    const double control_s = gate_s - alignment;
    std::vector<double> stations;
    const double step = std::max(0.05, config_.slice_resolution);
    for (double s = start_s; s < gate_s - 1e-6; s += step)
      stations.push_back(s);
    stations.push_back(control_s);
    stations.push_back(gate_s);
    std::sort(stations.begin(), stations.end());
    stations.erase(std::unique(stations.begin(), stations.end(),
        [](double a, double b) { return std::abs(a - b) < 1e-6; }),
        stations.end());
    for (double s : stations) {
      PathPoint reference;
      if (!ReferenceAtS(reference_points, s, &reference)) continue;
      const double length = control_s - start_s;
      const double t = length > 1e-6
          ? std::max(0.0, std::min(1.0, (s - start_s) / length)) : 1.0;
      const double blend = t*t*t*(10.0 + t*(-15.0 + 6.0*t));
      const double dl = length > 1e-6
          ? entry_offset * 30.0*t*t*(1.0-t)*(1.0-t) / length : 0.0;
      auto point = OffsetReference(reference, entry_offset * blend);
      point.yaw = reference.yaw + std::atan2(dl,
          std::max(0.1, 1.0 - reference.curvature * point.l));
      constrained_entry_path.push_back(point);
    }
  }
  // The gate is held through the initial interior segment. The approach
  // itself is spliced back AFTER both smoothing and history reuse.
  double exit_offset = entry_offset;
  const char* exit_source = "entry_continuation";
  if (nearest_segment->end_s > entry_reference.s +
                                   config_.entry_center_hold_distance) {
    for (size_t j = 0; j < profile_indices.size(); ++j) {
      const auto& width = profile_width_infos[profile_indices[j]];
      if (width.s > nearest_segment->end_s + 1e-6) break;
      const size_t index = profile_indices[j];
      // Only a physically bilateral corridor may move the exit centre.
      // A single obstacle face constrains clearance; its midpoint with a
      // road-width fallback does not define a new passage centre.
      if (scattered_center_valid[index]) {
        exit_offset = scattered_center_target[index];
        exit_source = "bilateral_corridor";
      } else if (physical_left_support[index] && physical_right_support[index] &&
                 left_evidence[index].trusted && right_evidence[index].trusted) {
        exit_offset = 0.5 * (width.left_available_width-width.right_available_width);
        exit_source = "bilateral_faces";
      }
    }
  }
  const double exit_hold_end_s = planning_exit_s + exit_hold_length;
  double exit_lower = -std::numeric_limits<double>::infinity();
  double exit_upper = std::numeric_limits<double>::infinity();
  for (const auto& width : measured_width_infos) {
    if (width.s < planning_exit_s-1e-6 ||
        width.s > exit_hold_end_s+1e-6) continue;
    exit_lower = std::max(exit_lower,
        -width.right_available_width+0.5*raw_info.geometry_required_width);
    exit_upper = std::min(exit_upper,
        width.left_available_width-0.5*raw_info.geometry_required_width);
  }
  const bool exit_interval_valid = exit_lower <= exit_upper;
  if (exit_interval_valid) exit_offset = std::clamp(exit_offset, exit_lower, exit_upper);
  LOG(INFO) << "[ExitTarget] source=" << exit_source << " offset=" << exit_offset
            << " feasible=" << exit_interval_valid << " bounds=" << exit_lower
            << "," << exit_upper << " observed_exit_s=" << nearest_segment->end_s
            << " planning_exit_s=" << planning_exit_s;
  for (size_t j = 0; j < raw_offsets.size(); ++j) {
    const double s = profile_width_infos[profile_indices[j]].s;
    if (s >= entry_reference.s - 1e-6 &&
        s <= entry_reference.s + config_.entry_center_hold_distance + 1e-6)
      raw_offsets[j] = entry_offset;
    else if (s > planning_exit_s + 1e-6) {
      const double t = std::max(0.0, std::min(1.0,
          (s - exit_hold_end_s) / centerline_return_length));
      raw_offsets[j] = exit_offset *
          (1.0 - t*t*t*(10.0 + t*(-15.0 + 6.0*t)));
    }
  }

  // Keep the public width, classification and geometry decision on exactly
  // the same forward slice set. The segment may include retained rear slices
  // for vehicle-tail clearance, but those must not overwrite the current
  // forward corridor width shown to decision/RViz.
  if (!profile_indices.empty()) {
    // Keep the segment's aggregated min_left_width, min_right_width and
    // min_available_width (set earlier from nearest_segment).  These represent
    // the most restrictive constraints across ALL slices and are stable
    // frame-to-frame.  The per-slice bottleneck information is preserved in
    // the channel_profile arrays for downstream consumers.
    raw_info.passage_width = raw_info.available_width;
    raw_info.safety_margin =
        raw_info.available_width - vehicle_state.vehicle_width;
    raw_info.width_ratio = raw_info.available_width /
                           std::max(0.1, vehicle_state.vehicle_width);
    if (raw_info.width_ratio > config_.narrow_free_threshold_ratio) {
      raw_info.channel_width_class = ChannelWidthClass::WIDE;
    } else if (raw_info.width_ratio >= 2.0) {
      raw_info.channel_width_class = ChannelWidthClass::MEDIUM;
    } else if (raw_info.width_ratio >= 1.2) {
      raw_info.channel_width_class = ChannelWidthClass::NARROW;
    } else {
      raw_info.channel_width_class = ChannelWidthClass::EXTREME_NARROW;
    }
  }

  // Occupancy points and water-barrier centres are longitudinally discrete.
  // Directly joining their slice midpoints creates a saw-tooth guide line on
  // an otherwise straight road and produces false Ackermann failures. Solve a
  // small constrained smoothing problem instead: penalise curvature while
  // projecting every iteration back into each slice's feasible interval.
  //
  // The penalty has to be on the second difference, not the first. Diffusing
  // the offset charges for holding any lateral position at all, so with the
  // end slices never rewritten the interior is decided by those two ends alone
  // and the measured corridor centre decays back onto the road-network
  // centre, hugging the limiting obstacle. Curvature is what a steering
  // limited vehicle actually pays for, so this lets the guide line ramp early
  // over an open approach and then hold the corridor centre through the
  // pinch. The per-slice centre is kept as a data term for the same reason.
  // Weight of the per-slice centre against curvature. Tuned so the ramp into
  // a pinch stays inside the kinematic curvature budget while the held centre
  // is still reached well before the obstacle pair.
  constexpr double kCenterWeight = 0.05;
  std::vector<double> smoothed_offsets = raw_offsets;
  const size_t offset_count = smoothed_offsets.size();
  for (int iteration = 0; iteration < 400 && offset_count >= 5; ++iteration) {
    for (size_t i = 2; i + 2 < offset_count; ++i) {
      double candidate =
          (-smoothed_offsets[i - 2] + 4.0 * smoothed_offsets[i - 1] +
           4.0 * smoothed_offsets[i + 1] - smoothed_offsets[i + 2] +
           kCenterWeight * raw_offsets[i]) /
          (6.0 + kCenterWeight);
      if (offset_lower_bounds[i] <= offset_upper_bounds[i]) {
        candidate = std::max(offset_lower_bounds[i],
                             std::min(offset_upper_bounds[i], candidate));
      }
      smoothed_offsets[i] = candidate;
    }
  }

  // 平滑效果：对比 raw_offsets 与 smoothed_offsets 的最大偏差，判断平滑
  // 是否过度拉直（max_delta 很大）或几乎未生效（max_delta≈0）。
  {
    double max_delta = 0.0;
    size_t max_idx = 0;
    for (size_t i = 0; i < smoothed_offsets.size(); ++i) {
      const double delta = std::abs(smoothed_offsets[i] - raw_offsets[i]);
      if (delta > max_delta) {
        max_delta = delta;
        max_idx = i;
      }
    }
    LOG(INFO) << "[Smooth] points=" << smoothed_offsets.size()
              << " iters=400 kCenterWeight=" << kCenterWeight
              << " max_delta=" << max_delta << "@i=" << max_idx
              << " raw_front=" << (raw_offsets.empty() ? 0.0 : raw_offsets.front())
              << " smth_front="
              << (smoothed_offsets.empty() ? 0.0 : smoothed_offsets.front());
  }

  // Preserve the measured physical profile while constructing an approach
  // connection. The former implementation started generated_centerline at
  // the first narrow slice, so a shifted straight corridor reported zero
  // curvature and MPC had to create the missing lateral connection itself.
  const std::vector<double> physical_profile_s = raw_info.channel_profile_s;
  const std::vector<double> physical_profile_left =
      raw_info.channel_profile_left_width;
  const std::vector<double> physical_profile_right =
      raw_info.channel_profile_right_width;
  const std::vector<double> physical_profile_width =
      raw_info.channel_profile_available_width;
  raw_info.channel_profile_s.clear();
  raw_info.channel_profile_left_width.clear();
  raw_info.channel_profile_right_width.clear();
  raw_info.channel_profile_available_width.clear();

  if (!profile_indices.empty() && !smoothed_offsets.empty() &&
      route_context.matched_s + config_.slice_resolution <
          slices[profile_indices.front()].s) {
    const double transition_start_s = route_context.matched_s;
    const double transition_end_s = slices[profile_indices.front()].s;
    const double transition_length = transition_end_s - transition_start_s;
    const double target_offset = smoothed_offsets.front();

    // Compute the vehicle's current lateral displacement from the road-network
    // reference. This makes replanning continuous when entry begins after the
    // vehicle has already performed part of the lateral shift.
    double start_offset = 0.0;
    size_t matched_index = 0;
    while (matched_index + 1 < slices.size() &&
           slices[matched_index + 1].s < route_context.matched_s) {
      ++matched_index;
    }
    if (matched_index < slices.size()) {
      const auto& matched_slice = slices[matched_index];
      start_offset = -std::sin(matched_slice.yaw) *
                         (vehicle_state.x - matched_slice.x) +
                     std::cos(matched_slice.yaw) *
                         (vehicle_state.y - matched_slice.y);
    }

    for (size_t i = 0; i < profile_indices.front(); ++i) {
      const auto& slice = slices[i];
      if (slice.s + 1e-6 < transition_start_s ||
          slice.s >= transition_end_s - 1e-6) {
        continue;
      }
      const double t = std::max(
          0.0, std::min(1.0,
                        (slice.s - transition_start_s) / transition_length));
      // Quintic smoothstep: zero lateral slope and acceleration at both ends.
      const double blend = t * t * t *
                           (10.0 + t * (-15.0 + 6.0 * t));
      const double offset = start_offset +
                            blend * (target_offset - start_offset);
      raw_info.channel_profile_s.push_back(slice.s);
      raw_info.channel_profile_left_width.push_back(
          measured_width_infos[i].left_available_width);
      raw_info.channel_profile_right_width.push_back(
          measured_width_infos[i].right_available_width);
      raw_info.channel_profile_available_width.push_back(
          measured_width_infos[i].available_width);
      raw_info.channel_profile_center_offset.push_back(offset);

      PathPoint point;
      point.x = slice.x - std::sin(slice.yaw) * offset;
      point.y = slice.y + std::cos(slice.yaw) * offset;
      point.yaw = slice.yaw;
      point.s = slice.s;
      point.l = offset;
      raw_info.generated_centerline.push_back(point);
    }
  }

  for (size_t i = 0; i < profile_indices.size(); ++i) {
    double offset = smoothed_offsets[i];
    if (offset_lower_bounds[i] <= offset_upper_bounds[i]) {
      offset = std::max(offset_lower_bounds[i],
                        std::min(offset_upper_bounds[i], offset));
    }
    raw_info.channel_profile_s.push_back(physical_profile_s[i]);
    raw_info.channel_profile_left_width.push_back(physical_profile_left[i]);
    raw_info.channel_profile_right_width.push_back(physical_profile_right[i]);
    raw_info.channel_profile_available_width.push_back(
        physical_profile_width[i]);
    raw_info.channel_profile_center_offset.push_back(offset);

    const auto& slice = slices[profile_indices[i]];
    PathPoint point;
    point.x = slice.x - std::sin(slice.yaw) * offset;
    point.y = slice.y + std::cos(slice.yaw) * offset;
    point.yaw = slice.yaw;
    point.s = slice.s;
    point.l = offset;
    raw_info.generated_centerline.push_back(point);
  }

  // 中心线输出概览（历史保持之前）：点数、s 范围、首末横向偏移。
  if (!raw_info.generated_centerline.empty()) {
    const auto& cl = raw_info.generated_centerline;
    LOG(INFO) << "[CenterlineRaw] pts=" << cl.size() << " s=[" << cl.front().s
              << "," << cl.back().s << "] l_front=" << cl.front().l
              << " l_back=" << cl.back().l
              << " world_front=(" << cl.front().x << "," << cl.front().y
              << ") world_back=(" << cl.back().x << "," << cl.back().y << ")";
  }

  // ======== 修复 §5/§7/§8：历史中心线保持逻辑 ========
  // 目标：无碰撞时沿用历史中心线，防止逐帧抖动；偏差过大时渐进过渡。
  bool reference_history_reused = false;
  bool history_rejected_by_intrusion = false;
  const bool reference_refresh_due = history_centerline_valid_ &&
      history_hold_frames_ >= std::max(1, config_.centerline_history_max_hold_frames);
  if (!raw_info.generated_centerline.empty()) {
    const double keep_threshold =
        std::max(0.01, config_.centerline_history_keep_threshold);
    const double blend_alpha =
        std::max(0.0, std::min(1.0, config_.centerline_history_blend_alpha));
    std::vector<PathPoint> projected_history;
    const char* history_validation = ValidateReferenceHistory(
        vehicle_state, route_context, obstacle_map_context, current_width_infos,
        &projected_history);
    const bool history_collision = std::string(history_validation) != "none";
    history_rejected_by_intrusion =
        std::string(history_validation) == "reference_current_boundary_intrusion";
    double max_deviation = 0.0;
    LOG(INFO) << "[HistCollision] reference_validation_result=" << history_validation
              << " history_age_frames=" << history_hold_frames_
              << " collision=" << history_collision;
    if (!history_collision) {
      // 计算新中心线与历史中心线的最大横向偏差。
      for (const auto& new_pt : raw_info.generated_centerline) {
        double hist_l = 0.0;
        if (!detail::InterpolateReferenceL(projected_history, new_pt.s, &hist_l)) continue;
        max_deviation = std::max(max_deviation, std::abs(new_pt.l - hist_l));
      }
    }

    if (history_centerline_valid_ && !history_centerline_.empty() &&
        !history_collision && !reference_refresh_due) {
      reference_history_reused = true;
      const bool keep_history = max_deviation < keep_threshold;
      for (auto& pt : raw_info.generated_centerline) {
        double hist_l = 0.0;
        PathPoint reference;
        // Use the actual station, including the short terminal interval.
        // Outside history coverage retain the current generated point.
        if (!detail::InterpolateReferenceL(projected_history, pt.s, &hist_l) ||
            !ReferenceAtS(reference_points, pt.s, &reference)) continue;
        // A shortened/extended exit must not splice an old return directly
        // into a new one. Taper coverage and disagreement before the final
        // constrained solve; KEEP/BLEND remain the only history mechanism.
        const double coverage = detail::ReferenceHistoryWeight(
            projected_history, pt.s, std::max(1.0, centerline_return_length));
        const double agreement = pt.s > nearest_segment->end_s
            ? 1.0 / (1.0 + std::pow((pt.l-hist_l) / keep_threshold, 2)) : 1.0;
        const double history_weight = coverage * agreement *
            (keep_history ? 1.0 : 1.0-blend_alpha);
        const double lateral = pt.l + history_weight * (hist_l-pt.l);
        const auto offset = OffsetReference(reference, lateral);
        pt.x = offset.x;
        pt.y = offset.y;
        pt.yaw = offset.yaw;
        pt.l = lateral;
      }
      if (keep_history) {
        LOG(INFO) << "[NarrowCenterline] HISTORY_KEEP deviation=" << max_deviation
                  << ", hold_frames=" << history_hold_frames_;
      } else {
        LOG(INFO) << "[NarrowCenterline] HISTORY_BLEND deviation=" << max_deviation
                  << ", alpha=" << blend_alpha
                  << ", hold_frames=" << history_hold_frames_;
      }
    } else {
      // Invalid/missing history or refresh age: try the current reference.
      // Reset its age only after final endpoint and geometry checks succeed.
      LOG(INFO) << "[NarrowCenterline] HISTORY_REFRESH requested"
                << " history_refresh_due=" << reference_refresh_due
                << " reference_validation_result=" << history_validation
                << " history_age_frames=" << history_hold_frames_;
    }

    // Cache only after final endpoint and geometry checks below.
  } else {
    history_centerline_valid_ = false;
    history_hold_frames_ = 0;
  }
  // ======== 历史中心线保持逻辑结束 ========

  // Restore the accepted world-space approach AFTER all smoothing/history.
  // No stage may silently move its endpoints back towards the route centre.
  const auto widths_at_s = [&](double s) {
    auto upper = std::lower_bound(measured_width_infos.begin(),
        measured_width_infos.end(), s,
        [](const SliceWidthInfo& width, double station) {
          return width.s < station;
        });
    if (upper == measured_width_infos.begin()) return *upper;
    if (upper == measured_width_infos.end()) return measured_width_infos.back();
    const auto& b = *upper;
    const auto& a = *(upper - 1);
    const double t = std::max(0.0, std::min(1.0,
        (s - a.s) / std::max(1e-6, b.s - a.s)));
    SliceWidthInfo width = a;
    width.s = s;
    width.left_available_width += t *
        (b.left_available_width - a.left_available_width);
    width.right_available_width += t *
        (b.right_available_width - a.right_available_width);
    width.available_width = width.left_available_width +
                            width.right_available_width;
    return width;
  };
  std::vector<PathPoint> final_centerline;
  for (auto point : constrained_entry_path) {
    PathPoint projection;
    double l = 0.0;
    if (!ProjectToReference(reference_points, point.x, point.y,
                            &projection, &l, true)) continue;
    if (projection.s < reference_points.front().s - 1e-6) continue;
    point.s = projection.s;
    point.l = l;
    if (!final_centerline.empty() &&
        point.s <= final_centerline.back().s + 1e-6) continue;
    final_centerline.push_back(point);
  }
  const size_t fixed_entry_count = final_centerline.size();
  std::vector<bool> fixed_reference(fixed_entry_count, true);
  for (auto point : raw_info.generated_centerline) {
    if (point.s <= entry_reference.s + 1e-6) continue;
    bool fixed = false;
    if (point.s <= entry_reference.s +
                       config_.entry_center_hold_distance + 1e-6) {
      PathPoint reference;
      if (ReferenceAtS(reference_points, point.s, &reference))
        point = OffsetReference(reference, entry_offset);
      fixed = true;
    } else if (point.s > planning_exit_s &&
               point.s <= exit_hold_end_s + 1e-6) {
      PathPoint reference;
      if (ReferenceAtS(reference_points, point.s, &reference))
        point = OffsetReference(reference, exit_offset);
      fixed = true;
    }
    if (final_centerline.empty() ||
        point.s > final_centerline.back().s + 1e-6) {
      final_centerline.push_back(point);
      fixed_reference.push_back(fixed);
    }
  }
  // Pin the incoming sample to the same lateral value as the first hold
  // sample: the sampled tangent at the hold boundary is exactly parallel to
  // the route. The bounded-difference solve distributes the necessary shift
  // upstream; it cannot move the locked entry to manufacture a connection.
  bool exit_tangent_compatible = true;
  for (size_t i = fixed_entry_count; i < final_centerline.size(); ++i) {
    if (final_centerline[i].s <= planning_exit_s+1e-6 ||
        final_centerline[i].s > exit_hold_end_s+1e-6) continue;
    if (i > 0) {
      if (fixed_reference[i-1] &&
          std::abs(final_centerline[i-1].l-exit_offset) > 1e-6) {
        exit_tangent_compatible = false;
      } else if (!fixed_reference[i-1]) {
        PathPoint reference;
        if (ReferenceAtS(reference_points, final_centerline[i-1].s, &reference)) {
          final_centerline[i-1] = OffsetReference(reference, exit_offset);
          fixed_reference[i-1] = true;
        }
      }
    }
    break;
  }
  // All final constraints enter ONE solve. In particular, no hard hold-point
  // overwrite follows smoothing/history. Preserve the current analytic tail,
  // including a non-zero tail when observation coverage truncates the return.
  std::vector<double> stations, targets, lower, upper, solved;
  for (size_t i = 0; i < final_centerline.size(); ++i) {
    auto& point = final_centerline[i];
    const auto width = widths_at_s(point.s);
    stations.push_back(point.s);
    double target = point.l;
    if (i + 2 >= final_centerline.size() && point.s > exit_hold_end_s &&
        !fixed_reference[i]) {
      const double t = std::clamp((point.s-exit_hold_end_s) /
                                      centerline_return_length, 0.0, 1.0);
      target = exit_offset * (1.0-t*t*t*(10.0+t*(-15.0+6.0*t)));
      fixed_reference[i] = true;
    }
    targets.push_back(target);
    // Locked entry was already independently validated in world coordinates.
    // Keep its exact geometry; the rest must fit the currently measured bounds.
    lower.push_back(i < fixed_entry_count ? target :
        -width.right_available_width + 0.5*raw_info.geometry_required_width);
    upper.push_back(i < fixed_entry_count ? target :
        width.left_available_width - 0.5*raw_info.geometry_required_width);
  }
  // Entry connection retains its own exact analytic geometry. Constrain the
  // internal/exit suffix, including the last two fixed entry samples so the
  // transition into the free variables is covered too.
  const size_t solve_begin = fixed_entry_count > 2 ? fixed_entry_count-2 : 0;
  const auto suffix = [solve_begin](const auto& values) {
    return std::decay_t<decltype(values)>(values.begin()+solve_begin, values.end());
  };
  const char* solve_failure = !exit_interval_valid ? "reference_exit_interval_conflict" :
      !exit_tangent_compatible ? "reference_exit_tangent_conflict" : "none";
  bool continuous_reference = exit_interval_valid && exit_tangent_compatible &&
      detail::SmoothConstrainedReferenceOffsets(suffix(stations), suffix(targets),
          suffix(lower), suffix(upper), suffix(fixed_reference), &solved, 0.35,
          nullptr, &solve_failure, 10000);
  const bool retryable = std::string(solve_failure) == "reference_projection_not_converged" ||
      std::string(solve_failure) == "reference_smoothing_not_converged";
  if (!continuous_reference && retryable) {
    std::vector<double> seed = targets;
    // Interpolate a current continuous seed between fixed constraints. Safe
    // history, when available, supplies the initial shape at covered stations.
    size_t left = 0;
    for (size_t right=1; right<seed.size(); ++right) {
      if (!fixed_reference[right]) continue;
      const double span = stations[right]-stations[left];
      for (size_t i=left+1; i<right; ++i)
        seed[i] = targets[left] + (targets[right]-targets[left]) *
            (stations[i]-stations[left])/std::max(1e-6,span);
      left = right;
    }
    std::vector<PathPoint> validated;
    const char* seed_validation = ValidateReferenceHistory(vehicle_state, route_context,
        obstacle_map_context, current_width_infos, &validated);
    if (std::string(seed_validation) == "none") {
      for (size_t i=0; i<seed.size(); ++i) {
        double historical = 0.0;
        if (!fixed_reference[i] && detail::InterpolateReferenceL(validated,stations[i],&historical))
          seed[i] = historical;
      }
    }
    const auto initial = suffix(seed);
    const std::string first_failure = solve_failure;
    continuous_reference = detail::SmoothConstrainedReferenceOffsets(
        suffix(stations),suffix(targets),suffix(lower),suffix(upper),
        suffix(fixed_reference),&solved,0.35,&initial,&solve_failure,10000);
    LOG(INFO) << "[ReferenceSolveRetry] first_failure=" << first_failure
              << " seed_validation=" << seed_validation << " solved=" << continuous_reference
              << " final_failure=" << solve_failure;
  }
  if (continuous_reference) {
    for (size_t i = fixed_entry_count; i < final_centerline.size(); ++i) {
      PathPoint reference;
      if (ReferenceAtS(reference_points, stations[i], &reference))
        final_centerline[i] = OffsetReference(reference, solved[i-solve_begin]);
    }
  }
  LOG(INFO) << "[ReferenceContinuity] solved=" << continuous_reference
            << " failure=" << solve_failure
            << " exit_hold_end_s=" << exit_hold_end_s
            << " return_length=" << centerline_return_length;
  raw_info.generated_centerline = std::move(final_centerline);
  raw_info.channel_profile_s.clear();
  raw_info.channel_profile_left_width.clear();
  raw_info.channel_profile_right_width.clear();
  raw_info.channel_profile_available_width.clear();
  raw_info.channel_profile_center_offset.clear();
  double endpoint_error = 0.0, endpoint_yaw_error = 0.0;
  if (fixed_entry_count > 0) {
    const auto& endpoint = raw_info.generated_centerline[fixed_entry_count - 1];
    endpoint_error = std::hypot(endpoint.x - gate_world.x,
                                endpoint.y - gate_world.y);
    endpoint_yaw_error = std::atan2(
        std::sin(endpoint.yaw - entry_reference.yaw),
        std::cos(endpoint.yaw - entry_reference.yaw));
  }
  bool fixed_entry_safe = endpoint_error <= 1e-5 &&
                         std::abs(endpoint_yaw_error) <= 0.05;
  for (const auto& point : raw_info.generated_centerline) {
    const auto width = widths_at_s(point.s);
    raw_info.channel_profile_s.push_back(point.s);
    raw_info.channel_profile_left_width.push_back(width.left_available_width);
    raw_info.channel_profile_right_width.push_back(width.right_available_width);
    raw_info.channel_profile_available_width.push_back(width.available_width);
    raw_info.channel_profile_center_offset.push_back(point.l);
  }
  if (!raw_info.generated_centerline.empty())
    raw_info.entry_path_start_s = raw_info.generated_centerline.front().s;
  LOG(INFO) << "[EntryEndpoints] fixed_points=" << fixed_entry_count
            << " start_s=" << raw_info.entry_path_start_s
            << " end_s=" << entry_reference.s
            << " end_l=" << entry_offset
            << " endpoints_valid=" << fixed_entry_safe
            << " endpoint_error=" << endpoint_error
            << " endpoint_yaw_error=" << endpoint_yaw_error
            << " new_connection=" << new_entry_connection;
  if (fixed_entry_count > 0) {
    const auto& first = raw_info.generated_centerline.front();
    const auto& last = raw_info.generated_centerline[fixed_entry_count - 1];
    LOG(INFO) << "[EntryEndpointsWorld] start=(" << first.x << "," << first.y
              << "," << first.yaw << ") end=(" << last.x << "," << last.y
              << "," << last.yaw << ")";
  }

  // Reference heading/curvature are diagnostics and speed hints only.
  // Execution feasibility belongs to the local planner.
  constexpr double kMaxSteeringAngle = 0.55;
  const double wheelbase = std::max(
      1.0, vehicle_state.vehicle_length -
               vehicle_state.vehicle_front_overhang -
               vehicle_state.vehicle_rear_overhang);
  raw_info.minimum_turning_radius =
      wheelbase / std::tan(kMaxSteeringAngle);
  // Same not-evaluated convention as attributes-only frames. Do not advertise
  // a reference curvature diagnostic as a vehicle execution verdict.
  raw_info.kinematic_passable = true;
  for (size_t i = 0; i < raw_info.generated_centerline.size(); ++i) {
    auto& point = raw_info.generated_centerline[i];
    if (i + 1 < raw_info.generated_centerline.size()) {
      const auto& next = raw_info.generated_centerline[i + 1];
      point.yaw = std::atan2(next.y - point.y, next.x - point.x);
    } else if (i > 0) {
      point.yaw = raw_info.generated_centerline[i - 1].yaw;
    }
    // Analytic connection headings include the exact start/gate tangents.
    if (i < fixed_entry_count && i < constrained_entry_path.size()) {
      // Match by world position, since rolling routes may trim old points.
      for (const auto& fixed : constrained_entry_path) {
        if (std::hypot(point.x - fixed.x, point.y - fixed.y) < 1e-7) {
          point.yaw = fixed.yaw;
          break;
        }
      }
    }
  }
  // Evaluate curvature on a 1 m baseline. Adjacent 0.2 m slice headings are
  // too sensitive to centimetre-level occupancy quantisation and are not a
  // meaningful representation of an Ackermann steering command.
  const size_t curvature_window = static_cast<size_t>(std::max(
      1.0, std::ceil(1.0 / std::max(0.05, config_.slice_resolution))));
  for (size_t i = 1; i + 1 < raw_info.generated_centerline.size(); ++i) {
    auto& point = raw_info.generated_centerline[i];
    const size_t previous_index = i > curvature_window
                                      ? i - curvature_window
                                      : 0;
    const size_t next_index = std::min(
        raw_info.generated_centerline.size() - 1, i + curvature_window);
    const auto& prev = raw_info.generated_centerline[previous_index];
    const auto& next = raw_info.generated_centerline[next_index];
    double delta_yaw = next.yaw - prev.yaw;
    delta_yaw = std::atan2(std::sin(delta_yaw), std::cos(delta_yaw));
    const double ds = std::max(1e-3, next.s - prev.s);
    point.curvature = delta_yaw / ds;
    raw_info.maximum_centerline_curvature = std::max(
        raw_info.maximum_centerline_curvature, std::abs(point.curvature));

  }

  LOG(INFO) << "[ReferenceDiagnostics] execution_checked=0 geometry_passable=" << (raw_info.geometry_passable ? 1 : 0)
            << " geom_fail_s=" << raw_info.geometry_failure_s
            << " | max_curvature=" << raw_info.maximum_centerline_curvature
            << " curvature_limit=" << (1.0 / raw_info.minimum_turning_radius)
            << " wheelbase=" << wheelbase
            << " min_turn_r=" << raw_info.minimum_turning_radius
            << " kinematic_passable=" << (raw_info.kinematic_passable ? 1 : 0)
            << " kin_fail_s=" << raw_info.kinematic_failure_s
            << " kin_fail_curv=" << raw_info.kinematic_failure_curvature;

  double class_speed = 0.1;
  if (raw_info.channel_width_class == ChannelWidthClass::MEDIUM) {
    class_speed = 0.6;
  } else if (raw_info.channel_width_class == ChannelWidthClass::NARROW) {
    class_speed = 0.3;
  }
  raw_info.recommended_speed =
      std::max(0.1, class_speed /
                        (1.0 + 8.0 * raw_info.maximum_centerline_curvature));

  // Width-based geometry safety remains independent of reference generation.
  // A reference is not an executed vehicle trajectory: full-body collision,
  // vehicle attachment, dynamics and kinematics are evaluated by the planner.
  // As in attributes-only frames, kinematics is not evaluated here (true).
  raw_info.passable = raw_info.geometry_passable && raw_info.kinematic_passable;
  const char* generation_failure = "none";
  if (!continuous_reference) generation_failure = solve_failure;
  if (fixed_entry_count < 2 || !fixed_entry_safe)
    generation_failure = "entry_endpoint_constraint";
  if (new_entry_connection && !raw_info.generated_centerline.empty()) {
    const auto& first = raw_info.generated_centerline.front();
    if (std::hypot(first.x - start_reference.x, first.y - start_reference.y) > 1e-5 ||
        std::abs(first.s - start_reference.s) > 1e-5 ||
        std::abs(std::atan2(std::sin(first.yaw - start_reference.yaw),
                           std::cos(first.yaw - start_reference.yaw))) > 0.05)
      generation_failure = "start_endpoint_constraint";
  }
  if (raw_info.generated_centerline.size() < 2) generation_failure = "insufficient_points";
  if (std::string(generation_failure) == "none") {
    std::vector<PathPoint> projected;
    generation_failure = detail::ProjectAndValidateReferenceGeometry(
        raw_info.generated_centerline, reference_points, config_.slice_resolution,
        true, &projected);
  }
  if (std::string(generation_failure) == "none")
    generation_failure = detail::ValidateReferenceLocalCurvature(
        raw_info.generated_centerline, nearest_segment->end_s,
        kReferenceExitCurvatureLimit);
  // If current tighter bounds rejected the history, the replacement must
  // resolve that intrusion even when fixed entry/hold constraints remain.
  if (std::string(generation_failure) == "none" && history_rejected_by_intrusion) {
    for (const auto& point : raw_info.generated_centerline) {
      auto upper = std::lower_bound(current_width_infos.begin(), current_width_infos.end(), point.s,
          [](const SliceWidthInfo& width, double station) { return width.s < station; });
      const size_t hi = upper == current_width_infos.end() ? current_width_infos.size() - 1
          : upper - current_width_infos.begin();
      const size_t lo = hi > 0 && current_width_infos[hi].s > point.s + 1e-6 ? hi - 1 : hi;
      const double half_required = 0.5 * raw_info.geometry_required_width;
      if (point.l + half_required > std::min(current_width_infos[lo].left_available_width,
                                            current_width_infos[hi].left_available_width) + 1e-6 ||
          point.l - half_required < -std::min(current_width_infos[lo].right_available_width,
                                             current_width_infos[hi].right_available_width) - 1e-6) {
        generation_failure = "current_boundary_intrusion";
        break;
      }
    }
  }
  const std::string candidate_failure = generation_failure;
  const bool local_exit_failure = candidate_failure == "reference_local_curvature_exceeded" ||
      candidate_failure == "reference_exit_interval_conflict" ||
      candidate_failure == "reference_exit_tangent_conflict" ||
      candidate_failure == "reference_bounds_conflict" ||
      candidate_failure == "reference_fixed_bounds_conflict" ||
      candidate_failure == "reference_fixed_difference_conflict" ||
      candidate_failure == "reference_smoothing_not_converged" ||
      candidate_failure == "reference_projection_not_converged";
  bool history_fallback = false;
  const char* fallback_validation = "not_requested";
  if (local_exit_failure && raw_info.passable && entry_trajectory_locked_) {
    std::vector<PathPoint> held;
    fallback_validation = ValidateReferenceHistory(vehicle_state, route_context,
        obstacle_map_context, current_width_infos, &held);
    // A short historical return must not hide a newly extended constriction.
    const double required_end = std::min(exit_hold_end_s, reference_points.back().s);
    if (std::string(fallback_validation) == "none" &&
        held.back().s < required_end-1e-6)
      fallback_validation = "reference_forward_coverage_unavailable";
    if (std::string(fallback_validation) == "none") {
      raw_info.generated_centerline = std::move(held);
      raw_info.entry_path_start_s = raw_info.generated_centerline.front().s;
      raw_info.channel_profile_s.clear();
      raw_info.channel_profile_left_width.clear();
      raw_info.channel_profile_right_width.clear();
      raw_info.channel_profile_available_width.clear();
      raw_info.channel_profile_center_offset.clear();
      raw_info.maximum_centerline_curvature = 0.0;
      for (const auto& point : raw_info.generated_centerline) {
        const auto width = widths_at_s(point.s);
        raw_info.channel_profile_s.push_back(point.s);
        raw_info.channel_profile_left_width.push_back(width.left_available_width);
        raw_info.channel_profile_right_width.push_back(width.right_available_width);
        raw_info.channel_profile_available_width.push_back(width.available_width);
        raw_info.channel_profile_center_offset.push_back(point.l);
        raw_info.maximum_centerline_curvature = std::max(
            raw_info.maximum_centerline_curvature, std::abs(point.curvature));
      }
      raw_info.recommended_speed = std::min(raw_info.recommended_speed,
          std::max(0.1, class_speed /
              (1.0+8.0*raw_info.maximum_centerline_curvature)));
      reference_history_reused = history_fallback = true;
      generation_failure = "none";
    }
  }
  if (local_exit_failure) LOG(INFO) << "[ExitCandidateRejected] reason=" << candidate_failure
      << " keep_entry=" << fixed_entry_safe << " history_fallback=" << history_fallback
      << " history_validation=" << fallback_validation;
  raw_info.entry_path_ready = std::string(generation_failure) == "none";
  if (raw_info.entry_path_ready && !reference_history_reused)
    history_hold_frames_ = 0;
  LOG(INFO) << "[ReferenceGeneration] reference_path_generated=" << raw_info.entry_path_ready
            << " point_count=" << raw_info.generated_centerline.size()
            << " generation_failure_reason=" << generation_failure
            << " reference_source=new history_reused=" << reference_history_reused
            << " history_age_frames=" << history_hold_frames_
            << " history_refresh_due=" << reference_refresh_due
            << " history_refresh_succeeded=" << (raw_info.entry_path_ready && !reference_history_reused)
            << " execution_checked=0";
  if (raw_info.entry_path_ready) {
    if (new_entry_connection) {
      locked_entry_centerline_ = constrained_entry_path;
      locked_entry_world_ = entry_candidate_world_;
      entry_trajectory_locked_ = true;
      LOG(INFO) << "[EntryLock] LOCKED start_s=" << raw_info.entry_path_start_s
                << " actual_entrance_s=" << raw_info.entry_s
                << " matched_s=" << route_context.matched_s
                << " entry_center=" << entry_offset
                << " approach_dist=" << config_.narrow_approach_distance;
    }
    history_centerline_ = raw_info.generated_centerline;
    history_centerline_valid_ = true;
  } else {
    LOG(WARNING) << "[EntryLock] REJECTED geometry=" << raw_info.geometry_passable
                 << " generation_failure_reason=" << generation_failure
                 << " endpoints_valid=" << fixed_entry_safe;
    raw_info.generated_centerline.clear();
    if (!local_exit_failure || !fixed_entry_safe) {
      entry_trajectory_locked_ = false;
      locked_entry_centerline_.clear();
      entry_candidate_frames_ = 0;
    }
    // Keep a historical candidate only if it was revalidated against this
    // frame's map/obstacles. Insufficient forward extent does not invalidate
    // its geometry, but it is not published for this extended passage.
    if (!local_exit_failure ||
        (std::string(fallback_validation) != "none" &&
         std::string(fallback_validation) != "reference_forward_coverage_unavailable")) {
      history_centerline_valid_ = false;
      history_centerline_.clear();
    }
  }
  if (!raw_info.passable) {
    raw_info.recommended_speed = 0.0;
  }
  for (auto& point : raw_info.generated_centerline) {
    point.velocity = raw_info.recommended_speed;
  }
  raw_info.need_slow_down = raw_info.passable;
  raw_info.need_stop = !raw_info.passable;

  LOG(INFO) << "[NarrowDetect] result: is_narrow=" << raw_info.is_narrow_passage
            << ", passable=" << raw_info.passable
            << ", available_width=" << raw_info.available_width
            << ", left_width=" << raw_info.left_available_width
            << ", right_width=" << raw_info.right_available_width
            << ", safety_margin=" << raw_info.safety_margin
            << ", reason=" << static_cast<int>(raw_info.narrow_reason)
            << ", width_class=" << static_cast<int>(raw_info.channel_width_class)
            << ", speed=" << raw_info.recommended_speed
            << ", length=" << raw_info.narrow_length
            << ", width_ratio=" << raw_info.width_ratio
            << ", geometry_passable=" << raw_info.geometry_passable
            << ", kinematic_passable=" << raw_info.kinematic_passable
            << ", centerline_pts=" << raw_info.generated_centerline.size()
            << ", entry_center_valid=" << raw_info.entry_center_valid
            << ", entry_path_ready=" << raw_info.entry_path_ready
            << ", entry_distance=" << raw_info.entry_distance
            << ", segments=" << segments.size();

  // 兼容旧字段。
  raw_info.passage_width = raw_info.available_width;
  raw_info.single_vehicle_passable = raw_info.passable;
  raw_info.narrow_passage_id =
      raw_info.narrow_reason == NarrowReason::ROAD_BOUNDARY_NARROW
          ? std::string("road_boundary_narrow_passage")
          : std::string("obstacle_map_narrow_passage");

  return ApplyTemporalFilter(raw_info, true);
}

}  // namespace local_decision
