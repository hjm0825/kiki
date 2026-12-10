#include <route_planner_core/plan_validation.hpp>

#include <algorithm>
#include <cmath>
#include <limits>

namespace gp_core {
using planning_fault::PlanErrorCode;
using planning_fault::PlanFault;

namespace {

bool finitePoint(const Point& point) {
  return std::isfinite(point.x) && std::isfinite(point.y) && std::isfinite(point.z);
}

bool finiteQuaternion(const Quaternion& q) {
  return std::isfinite(q.x) && std::isfinite(q.y) &&
         std::isfinite(q.z) && std::isfinite(q.w);
}

bool supportedDirect(int direct) {
  return (direct >= 1 && direct <= 4) || (direct >= 100 && direct <= 115);
}

bool fail(PlanFault& failure, PlanErrorCode code, const std::string& stage) {
  failure.clear();
  failure.trySet(code, stage);
  return false;
}

}  // namespace

bool isFiniteRoutePose(const Pose& pose) {
  return finitePoint(pose.position) && finiteQuaternion(pose.orientation);
}

std::size_t filterBoundaryEdges(GeometryGraph& route_map) {
  const std::size_t edge_count_before = route_map.edges.size();
  route_map.edges.erase(
      std::remove_if(route_map.edges.begin(), route_map.edges.end(),
                     [](const Edge& edge) {
                       return edge.limit.linetype == "boundary";
                     }),
      route_map.edges.end());
  return edge_count_before - route_map.edges.size();
}

bool validateRouteMapImpl(const GeometryGraph& route_map,
                          const std::string& stage,
                          PlanFault& failure) {
  if (route_map.nodes.empty()) {
    fail(failure, PlanErrorCode::GP3001_EMPTY_MAP_NODES, stage);
    failure.put("node_count", route_map.nodes.size());
    failure.put("edge_count", route_map.edges.size());
    return false;
  }
  if (route_map.edges.empty()) {
    fail(failure, PlanErrorCode::GP3002_EMPTY_MAP_EDGES, stage);
    failure.put("node_count", route_map.nodes.size());
    failure.put("edge_count", route_map.edges.size());
    return false;
  }
  if (route_map.nodes.size() > static_cast<size_t>(std::numeric_limits<int>::max())) {
    fail(failure, PlanErrorCode::GP3003_TOO_MANY_MAP_NODES, stage);
    failure.put("node_count", route_map.nodes.size());
    return false;
  }

  for (size_t i = 0; i < route_map.nodes.size(); ++i) {
    if (!finitePoint(route_map.nodes[i].point) ||
        !finiteQuaternion(route_map.nodes[i].orientation)) {
      fail(failure, PlanErrorCode::GP3004_INVALID_NODE_POSE, stage);
      failure.put("node_index", i);
      failure.put("node_id", route_map.nodes[i].id);
      failure.put("x", route_map.nodes[i].point.x);
      failure.put("y", route_map.nodes[i].point.y);
      return false;
    }
  }

  for (size_t i = 0; i < route_map.edges.size(); ++i) {
    const Edge& edge = route_map.edges[i];
    const int start = edge.start_node_id;
    const int end = edge.end_node_id;
    if (start < 0 || end < 0 ||
        start >= static_cast<int>(route_map.nodes.size()) ||
        end >= static_cast<int>(route_map.nodes.size())) {
      fail(failure, PlanErrorCode::GP3005_EDGE_ENDPOINT_OUT_OF_RANGE, stage);
      failure.put("edge_index", i);
      failure.put("edge_id", edge.id);
      failure.put("start_index", start);
      failure.put("end_index", end);
      failure.put("node_count", route_map.nodes.size());
      return false;
    }
    if (!std::isfinite(edge.weight) || edge.weight < 0.0) {
      fail(failure, PlanErrorCode::GP3006_INVALID_EDGE_WEIGHT, stage);
      failure.put("edge_index", i);
      failure.put("edge_id", edge.id);
      failure.put("weight", edge.weight);
      return false;
    }
    if (!std::isfinite(edge.limit.lanewidth) || edge.limit.lanewidth <= 0.0) {
      fail(failure, PlanErrorCode::GP3015_INVALID_ROAD_WIDTH, stage);
      failure.put("edge_index", i); failure.put("edge_id", edge.id);
      failure.put("lane_width", edge.limit.lanewidth);
      return false;
    }
    if (!supportedDirect(edge.limit.direct)) {
      fail(failure, PlanErrorCode::GP3007_INVALID_EDGE_DIRECT, stage);
      failure.put("edge_index", i);
      failure.put("edge_id", edge.id);
      failure.put("direct", edge.limit.direct);
      failure.put("allowed_direct", "1-4,100-115");
      return false;
    }
    if (edge.type != 1 && edge.type != 2 && edge.type != 3) {
      fail(failure, PlanErrorCode::GP3008_INVALID_EDGE_TYPE, stage);
      failure.put("edge_index", i);
      failure.put("edge_id", edge.id);
      failure.put("type", edge.type);
      return false;
    }

    if (edge.type == 1) {
      if (edge.points.size() < 2) {
        fail(failure, PlanErrorCode::GP3009_TYPE1_TOO_FEW_POINTS, stage);
        failure.put("edge_index", i);
        failure.put("edge_id", edge.id);
        failure.put("points_size", edge.points.size());
        return false;
      }
      if (edge.orientations.size() != edge.points.size()) {
        fail(failure, PlanErrorCode::GP3010_TYPE1_SIZE_MISMATCH, stage);
        failure.put("edge_index", i);
        failure.put("edge_id", edge.id);
        failure.put("points_size", edge.points.size());
        failure.put("orientations_size", edge.orientations.size());
        return false;
      }
      for (size_t j = 0; j < edge.points.size(); ++j) {
        if (!finitePoint(edge.points[j]) || !finiteQuaternion(edge.orientations[j])) {
          fail(failure, PlanErrorCode::GP3011_TYPE1_INVALID_SAMPLE, stage);
          failure.put("edge_index", i);
          failure.put("edge_id", edge.id);
          failure.put("sample_index", j);
          return false;
        }
      }
      double length = 0.0;
      for (size_t j=1; j<edge.points.size(); ++j)
        length += std::hypot(edge.points[j].x-edge.points[j-1].x,
                             edge.points[j].y-edge.points[j-1].y);
      if (!std::isfinite(length) || length <= 0.0) {
        fail(failure, PlanErrorCode::GP3016_DEGENERATE_ROAD_GEOMETRY, stage);
        failure.put("edge_id", edge.id); return false;
      }
    } else if (edge.type == 2) {
      const Point& p1 = route_map.nodes[start].point;
      const Point& p2 = route_map.nodes[end].point;
      if (std::hypot(p2.x - p1.x, p2.y - p1.y) <= 1e-9) {
        fail(failure, PlanErrorCode::GP3012_TYPE2_ZERO_LENGTH, stage);
        failure.put("edge_index", i);
        failure.put("edge_id", edge.id);
        failure.put("start_index", start);
        failure.put("end_index", end);
        return false;
      }
    } else {
      if (edge.params.size() < 3) {
        fail(failure, PlanErrorCode::GP3013_TYPE3_TOO_FEW_PARAMS, stage);
        failure.put("edge_index", i);
        failure.put("edge_id", edge.id);
        failure.put("params_size", edge.params.size());
        return false;
      }
      if (!std::isfinite(edge.params[0]) || !std::isfinite(edge.params[1]) ||
          (!std::isfinite(edge.params[2]) || edge.params[2] == 0.0)) {
        fail(failure, PlanErrorCode::GP3014_TYPE3_INVALID_PARAM, stage);
        failure.put("edge_index", i);
        failure.put("edge_id", edge.id);
        failure.put("center_x", edge.params[0]);
        failure.put("center_y", edge.params[1]);
        failure.put("radius", edge.params[2]);
        return false;
      }
      const auto& a = route_map.nodes[start].point;
      const auto& b = route_map.nodes[end].point;
      if (std::atan2(a.y-edge.params[1], a.x-edge.params[0]) ==
          std::atan2(b.y-edge.params[1], b.x-edge.params[0])) {
        fail(failure, PlanErrorCode::GP3016_DEGENERATE_ROAD_GEOMETRY, stage);
        failure.put("edge_id", edge.id); return false;
      }
    }
  }

  failure.clear();
  return true;
}

PlanFault validateRouteMap(
    const GeometryGraph& route_map,
    const std::string& stage) {
  PlanFault failure;
  validateRouteMapImpl(route_map, stage, failure);
  return failure;
}

}  // namespace gp_core
