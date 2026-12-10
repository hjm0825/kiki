#include <planning_fault/plan_fault.h>

#include <utility>

namespace planning_fault {

const char* planErrorReason(PlanErrorCode code) {
  switch (code) {
    case PlanErrorCode::OK: return "规划成功";
    case PlanErrorCode::GP1001_ROUTE_MAP_SERVICE_FAILED: return "路网地图服务调用失败";
    case PlanErrorCode::GP1002_TF_FAILED: return "获取车辆坐标变换失败";
    case PlanErrorCode::GP1003_RULE_FILE_FAILED: return "路径规则文件读取失败";
    case PlanErrorCode::GP2001_INVALID_START_POSE: return "起点数据包含非法数值";
    case PlanErrorCode::GP2002_INVALID_GOAL_POSE: return "终点数据包含非法数值";
    case PlanErrorCode::GP2003_INVALID_WAYPOINT_POSE: return "必经点数据包含非法数值";
    case PlanErrorCode::GP2004_UNSUPPORTED_PLAN_TYPE: return "不支持的规划类型";
    case PlanErrorCode::GP2005_UNSUPPORTED_CHASSIS_TYPE: return "不支持的底盘类型";
    case PlanErrorCode::GP2006_INVALID_TURN_THRESHOLD: return "阿克曼转角阈值无效";
    case PlanErrorCode::GP2007_INVALID_START_YAW_THRESHOLD: return "车辆起步方向阈值无效";
    case PlanErrorCode::GP2008_TOO_FEW_WAYPOINTS: return "连续规划点数量不足";
    case PlanErrorCode::GP2009_NO_PARK_NODE: return "交通规划没有可用停车节点";
    case PlanErrorCode::GP2010_REPLAN_WITHOUT_HISTORY: return "重规划没有可用的历史路网或路径";
    case PlanErrorCode::GP2011_INVALID_PLANNER_PARAMETER: return "全局规划参数无效";
    case PlanErrorCode::GP3001_EMPTY_MAP_NODES: return "路网节点为空";
    case PlanErrorCode::GP3002_EMPTY_MAP_EDGES: return "路网边为空";
    case PlanErrorCode::GP3003_TOO_MANY_MAP_NODES: return "路网节点数量超过索引范围";
    case PlanErrorCode::GP3004_INVALID_NODE_POSE: return "路网节点坐标或姿态包含非法数值";
    case PlanErrorCode::GP3005_EDGE_ENDPOINT_OUT_OF_RANGE: return "路网边端点下标越界";
    case PlanErrorCode::GP3006_INVALID_EDGE_WEIGHT: return "路网边权重无效";
    case PlanErrorCode::GP3007_INVALID_EDGE_DIRECT: return "路网边方向编码无效";
    case PlanErrorCode::GP3008_INVALID_EDGE_TYPE: return "路网边类型无效";
    case PlanErrorCode::GP3009_TYPE1_TOO_FEW_POINTS: return "预录轨迹边的轨迹点数量不足";
    case PlanErrorCode::GP3010_TYPE1_SIZE_MISMATCH: return "预录轨迹边的点和姿态数量不一致";
    case PlanErrorCode::GP3011_TYPE1_INVALID_SAMPLE: return "预录轨迹边的采样数据无效";
    case PlanErrorCode::GP3012_TYPE2_ZERO_LENGTH: return "直线边的起点和终点重合";
    case PlanErrorCode::GP3013_TYPE3_TOO_FEW_PARAMS: return "圆弧边参数数量不足";
    case PlanErrorCode::GP3014_TYPE3_INVALID_PARAM: return "圆弧边参数包含非法数值";
    case PlanErrorCode::GP3015_INVALID_ROAD_WIDTH: return "路网车道宽度无效";
    case PlanErrorCode::GP3016_DEGENERATE_ROAD_GEOMETRY: return "路网道路几何退化，无法计算有效道路范围";
    case PlanErrorCode::GP4001_START_OFF_GRAPH: return "起点不在可用道路范围内，无法接入";
    case PlanErrorCode::GP4002_GOAL_OFF_GRAPH: return "终点不在可用道路范围内，无法接入";
    case PlanErrorCode::GP4003_WAYPOINT_OFF_GRAPH: return "必经点不在可用道路范围内，无法接入";
    case PlanErrorCode::GP4004_REPLAN_POSE_OFF_GRAPH: return "重规划时车辆当前位置无法接入本次路网";
    case PlanErrorCode::GP5001_SOURCE_HAS_NO_OUT_EDGE: return "搜索起点没有可通行出边";
    case PlanErrorCode::GP5002_TARGET_HAS_NO_IN_EDGE: return "搜索终点没有可通行入边";
    case PlanErrorCode::GP5003_TOPOLOGY_UNREACHABLE: return "起点和终点之间路网拓扑不连通";
    case PlanErrorCode::GP5004_SEARCH_NOT_INITIALIZED: return "路径搜索器未正确初始化";
    case PlanErrorCode::GP5005_SEARCH_NODE_OUT_OF_RANGE: return "路径搜索节点下标越界";
    case PlanErrorCode::GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES: return "路网原始拓扑连通，但所有可行路径均被障碍封闭";
    case PlanErrorCode::GP6001_ACKERMANN_SOURCE_HAS_NO_FIRST_EDGE: return "阿克曼搜索起点没有可用首边";
    case PlanErrorCode::GP6002_ACKERMANN_TOPOLOGY_UNREACHABLE: return "阿克曼起终点路网拓扑不连通";
    case PlanErrorCode::GP6003_ACKERMANN_TURN_CONSTRAINT_BLOCKED: return "路网存在连通路径，但全部被阿克曼转角限制拦截";
    case PlanErrorCode::GP6004_ACKERMANN_START_YAW_MISMATCH: return "存在候选路径，但车辆当前朝向无法驶入任何候选首边";
    case PlanErrorCode::GP6005_ACKERMANN_RECONSTRUCTION_FAILED: return "阿克曼搜索状态回溯失败";
    case PlanErrorCode::GP7001_RULE_PATH_EDGE_MISSING: return "路径规则检查时找不到相邻路网边";
    case PlanErrorCode::GP7002_RULE_ADD_NODE_MISSING: return "路径规则指定的附加节点不存在";
    case PlanErrorCode::GP7003_POINTCLOUD_PROCESS_FAILED: return "障碍物点云处理失败";
    case PlanErrorCode::GP8001_INVALID_PATH_SIZE: return "搜索结果节点数量异常";
    case PlanErrorCode::GP8002_PATH_NODE_OUT_OF_RANGE: return "搜索结果包含越界节点";
    case PlanErrorCode::GP8003_PATH_EDGE_MISSING: return "路径相邻节点之间找不到原始路网边";
    case PlanErrorCode::GP8004_PATH_CONTAINS_BLOCKED_EDGE: return "最终路径包含已封闭或异常大权重边";
    case PlanErrorCode::GP8005_PATH_RECONSTRUCTION_FAILED: return "搜索路径回溯失败";
    case PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE: return "规划失败但没有记录具体原因";
  }
  return "未知规划错误";
}

PlanFault::PlanFault() : code_(PlanErrorCode::OK) {}

bool PlanFault::ok() const {
  return code_ == PlanErrorCode::OK;
}

void PlanFault::clear() {
  code_ = PlanErrorCode::OK;
  reason_cn_.clear();
  stage_.clear();
  evidence_.clear();
}

bool PlanFault::trySet(PlanErrorCode code, const std::string& stage) {
  return trySet(code, stage, Evidence());
}

bool PlanFault::trySet(PlanErrorCode code, const std::string& stage,
                       const Evidence& evidence) {
  if (!ok()) return false;
  code_ = code;
  reason_cn_ = planErrorReason(code);
  stage_ = stage;
  for (const auto& item : evidence) {
    evidence_[item.first] = item.second;
  }
  return true;
}

bool PlanFault::adopt(const PlanFault& child_fault,
                      const std::string& caller_stage) {
  if (!ok() || child_fault.ok()) return false;

  *this = child_fault;
  if (!caller_stage.empty()) {
    if (!child_fault.stage().empty() && child_fault.stage() != caller_stage) {
      addEvidence("failure_source_stage", child_fault.stage());
    }
    stage_ = caller_stage;
  }
  return true;
}

PlanErrorCode PlanFault::code() const {
  return code_;
}

const std::string& PlanFault::reason() const {
  return reason_cn_;
}

const std::string& PlanFault::stage() const {
  return stage_;
}

const PlanFault::Evidence& PlanFault::evidence() const {
  return evidence_;
}

std::string PlanFault::label() const {
  std::ostringstream out;
  out << "GP" << static_cast<int>(code_);
  return out.str();
}

std::string PlanFault::format() const {
  std::ostringstream out;
  out << "[全局规划失败][" << label() << "]["
      << (reason_cn_.empty() ? planErrorReason(code_) : reason_cn_) << "]";
  if (!stage_.empty()) out << " stage=" << stage_;
  for (const auto& item : evidence_) {
    out << " " << item.first << "=" << item.second;
  }
  return out.str();
}

}  // namespace planning_fault
