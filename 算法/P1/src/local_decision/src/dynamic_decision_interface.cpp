#include "local_decision/dynamic_decision_interface.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <sstream>
#include <utility>
#include <exception>

namespace local_decision {
namespace {

constexpr double kEpsilon = 1.0e-9;

bool IsFinite(double value) {
  return std::isfinite(value);
}

bool IsFinitePoint(double x, double y) {
  return IsFinite(x) && IsFinite(y);
}

std::string NormalizeFrame(std::string frame) {
  // ROS 坐标系名可能带前导 '/'，只在比较时归一化，不更改上游数据。
  while (!frame.empty() && frame.front() == '/') {
    frame.erase(frame.begin());
  }
  return frame;
}

bool GearConflicts(
    GearType gear,
    dynamic_decision::RunDirection direction) {
  return
      (gear == GearType::DRIVE &&
       direction == dynamic_decision::RunDirection::REVERSE) ||
      (gear == GearType::REVERSE &&
       direction == dynamic_decision::RunDirection::FORWARD);
}

void SetError(const std::string& value, std::string* error) {
  if (error != nullptr) {
    *error = value;
  }
}

void AppendFreshnessFailure(
    std::ostringstream& line,
    const char* source,
    bool received,
    double age_s,
    double timeout_s) {
  line << source;
  if (!received) {
    line << "未收到";
  } else if (!IsFinite(age_s) || age_s < 0.0) {
    line << "接收时间异常；接收年龄=" << age_s << "秒";
  } else if (timeout_s > 0.0 && age_s > timeout_s) {
    line << "已超时；接收年龄=" << age_s << "秒";
  } else {
    line << "时效校验失败；接收年龄=" << age_s << "秒";
  }
  line << " 超时阈值=" << timeout_s << "秒";
}

// 校验失败日志包含相关字段、英文原因码和中文说明。
void LogInputFailure(
    const dynamic_decision::DecisionLogSink& log,
    const std::string& code,
    const DynamicDecisionRawInput& raw,
    const DynamicDecisionInterfaceConfig& config) {
  if (!log) return;
  std::ostringstream line;
  line << "[动态绕障] [输入校验失败] ";
  if (code == "vehicle_state_stale") {
    AppendFreshnessFailure(
        line, "自车状态", raw.vehicle_state_received,
        raw.vehicle_state_age_s, config.vehicle_state_timeout);
  } else if (code == "trajectory_stale") {
    AppendFreshnessFailure(
        line, "局部轨迹", raw.trajectory_received,
        raw.trajectory_age_s, config.trajectory_timeout);
  } else if (code == "perception_stale") {
    AppendFreshnessFailure(
        line, "感知预测", raw.perception_received,
        raw.perception_age_s, config.perception_timeout);
    line << " 当前缓存目标数=" << raw.perception.objects.size();
  } else if (code == "perception_stamp_invalid") {
    line << "感知header.stamp无效；要求非零且在合法时间范围内";
  } else if (code == "trajectory_frame_not_map") {
    line << "局部轨迹坐标系不是map；实际坐标系=" << raw.trajectory.frame_id;
  } else if (code == "perception_frame_not_map") {
    line << "感知预测坐标系不是map；实际坐标系="
         << raw.perception.frame_id;
  } else if (code == "trajectory_stamp_invalid") {
    line << "局部轨迹时间戳无效；时间戳=" << raw.trajectory.stamp_ns;
  } else if (code == "run_direction_unknown") {
    line << "局部轨迹行驶方向未知；方向值="
         << static_cast<int>(raw.trajectory.run_direction);
  } else if (code == "run_direction_conflict") {
    line << "局部轨迹行驶方向与档位冲突；方向值="
         << static_cast<int>(raw.trajectory.run_direction)
         << " 档位值=" << static_cast<int>(raw.vehicle_state.gear);
  } else if (code == "vehicle_state_non_finite" ||
             code == "vehicle_geometry_invalid") {
    line << (code == "vehicle_geometry_invalid" ? "车体尺寸无效" : "自车状态存在非有限值")
         << "；位置=(" << raw.vehicle_state.x << ',' << raw.vehicle_state.y << ')'
         << " 速度=" << raw.vehicle_state.velocity
         << " 车长=" << raw.vehicle_state.vehicle_length
         << " 车宽=" << raw.vehicle_state.vehicle_width;
  } else if (code == "trajectory_degenerate") {
    line << "局部轨迹点不足或全部重合；点数="
         << raw.trajectory.points.size();
  } else if (code == "trajectory_non_finite") {
    line << "局部轨迹包含非有限坐标或速度";
    for (std::size_t index = 0; index < raw.trajectory.points.size(); ++index) {
      const auto& point = raw.trajectory.points[index];
      if (!IsFinitePoint(point.x, point.y) ||
          !IsFinite(point.longitudinal_velocity_mps)) {
        line << "；首个异常点下标=" << index
             << " 位置=(" << point.x << ',' << point.y << ')'
             << " 速度=" << point.longitudinal_velocity_mps;
        break;
      }
    }
  } else if (code == "dynamic_decision_disabled") {
    line << "动态决策参数已禁用";
  } else {
    line << "输入契约未满足";
  }
  line << " code=" << code
       << " 轨迹时间戳=" << raw.trajectory.stamp_ns
       << " 感知时间戳=" << raw.perception.stamp_ns
       << "；本轮不执行动态决策";
  log(line.str());
}

}  // namespace

DynamicDecisionInterface::DynamicDecisionInterface(
    DynamicDecisionInterfaceConfig config)
    : config_(std::move(config)) {
  // 为无效预测参数设置默认值或限幅；决策门限由核心校验。
  if (!IsFinite(config_.algorithm.prediction_dt) ||
      config_.algorithm.prediction_dt <= 0.0) {
    config_.algorithm.prediction_dt = 0.1;
  }
  config_.algorithm.tail_fit_min_points =
      std::max(2, config_.algorithm.tail_fit_min_points);
  if (!IsFinite(config_.algorithm.tail_fit_window) ||
      config_.algorithm.tail_fit_window <= 0.0) {
    config_.algorithm.tail_fit_window = 1.0;
  }
  if (!IsFinite(config_.algorithm.tail_fit_max_rmse) ||
      config_.algorithm.tail_fit_max_rmse < 0.0) {
    config_.algorithm.tail_fit_max_rmse = 0.5;
  }
  if (!IsFinite(config_.algorithm.tail_fit_min_direction_cos)) {
    config_.algorithm.tail_fit_min_direction_cos = 0.0;
  } else {
    config_.algorithm.tail_fit_min_direction_cos = std::max(
        -1.0,
        std::min(1.0, config_.algorithm.tail_fit_min_direction_cos));
  }
  if (!IsFinite(config_.algorithm.prediction_max_jump) ||
      config_.algorithm.prediction_max_jump <= 0.0) {
    config_.algorithm.prediction_max_jump = 2.0;
  }
  if (!IsFinite(config_.algorithm.prediction_jump_speed_scale) ||
      config_.algorithm.prediction_jump_speed_scale < 1.0) {
    config_.algorithm.prediction_jump_speed_scale = 1.5;
  }
  if (!IsFinite(config_.algorithm.static_overtake_min_gap) ||
      config_.algorithm.static_overtake_min_gap < 0.0) {
    config_.algorithm.static_overtake_min_gap = 3.0;
  }
}

bool DynamicDecisionInterface::BuildInput(
    const DynamicDecisionRawInput& raw,
    dynamic_decision::DynamicDecisionInput* input,
    std::string* error) const {
  SetError("", error);
  if (input == nullptr) {
    SetError("null_output", error);
    return false;
  }
  *input = dynamic_decision::DynamicDecisionInput{};

  // 时效或坐标契约校验失败时，停止输入组装。
  if (!raw.vehicle_state_fresh) {
    SetError("vehicle_state_stale", error);
    return false;
  }
  if (!raw.trajectory.fresh) {
    SetError("trajectory_stale", error);
    return false;
  }
  if (!raw.perception.fresh) {
    SetError("perception_stale", error);
    return false;
  }
  if (NormalizeFrame(raw.trajectory.frame_id) != "map") {
    SetError("trajectory_frame_not_map", error);
    return false;
  }
  // 轨迹时间戳用于请求关联；零时间戳判为无效。
  if (raw.trajectory.stamp_ns == 0U) {
    SetError("trajectory_stamp_invalid", error);
    return false;
  }
  if (NormalizeFrame(raw.perception.frame_id) != "map") {
    SetError("perception_frame_not_map", error);
    return false;
  }
  if (raw.perception.stamp_ns == 0 ||
      raw.perception.stamp_ns >
          static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max())) {
    SetError("perception_stamp_invalid", error);
    return false;
  }
  if (raw.trajectory.run_direction ==
      dynamic_decision::RunDirection::UNKNOWN) {
    SetError("run_direction_unknown", error);
    return false;
  }
  if (GearConflicts(raw.vehicle_state.gear,
                    raw.trajectory.run_direction)) {
    SetError("run_direction_conflict", error);
    return false;
  }

  const VehicleState& vehicle = raw.vehicle_state;
  if (!IsFinitePoint(vehicle.x, vehicle.y) ||
      !IsFinite(vehicle.velocity) ||
      !IsFinite(vehicle.vehicle_length) ||
      !IsFinite(vehicle.vehicle_width)) {
    SetError("vehicle_state_non_finite", error);
    return false;
  }
  if (vehicle.vehicle_length <= 0.0 || vehicle.vehicle_width <= 0.0) {
    SetError("vehicle_geometry_invalid", error);
    return false;
  }
  if (raw.trajectory.points.size() < 2U) {
    SetError("trajectory_degenerate", error);
    return false;
  }

  // 复制map位置；速度取绝对值，行驶方向使用run_direction及轨迹点顺序。
  input->source_trajectory_stamp_ns = raw.trajectory.stamp_ns;
  input->run_direction = raw.trajectory.run_direction;
  input->ego_position = dynamic_decision::Point2{vehicle.x, vehicle.y};
  input->ego_actual_speed = std::abs(vehicle.velocity);
  input->ego_length = vehicle.vehicle_length;
  input->half_left = 0.5 * vehicle.vehicle_width;
  input->half_right = 0.5 * vehicle.vehicle_width;
  input->targets_fresh = true;

  input->path.reserve(raw.trajectory.points.size());
  bool has_distinct_path_point = false;
  for (const DynamicDecisionTrajectoryPoint& point :
       raw.trajectory.points) {
    if (!IsFinitePoint(point.x, point.y) ||
        !IsFinite(point.longitudinal_velocity_mps)) {
      SetError("trajectory_non_finite", error);
      *input = dynamic_decision::DynamicDecisionInput{};
      return false;
    }
    if (!input->path.empty()) {
      const dynamic_decision::Point2& previous = input->path.back();
      has_distinct_path_point = has_distinct_path_point ||
          std::hypot(point.x - previous.x, point.y - previous.y) >
              kEpsilon;
    }
    input->path.push_back(dynamic_decision::Point2{point.x, point.y});
  }
  if (!has_distinct_path_point) {
    SetError("trajectory_degenerate", error);
    *input = dynamic_decision::DynamicDecisionInput{};
    return false;
  }
  input->goal = input->path.back();
  // 首轨迹点速度的绝对值作为名义规划速度。
  input->ego_plan_speed =
      std::abs(raw.trajectory.points.front().longitudinal_velocity_mps);

  input->obstacles.reserve(raw.perception.objects.size());
  for (const DynamicDecisionObjectInput& raw_object :
       raw.perception.objects) {
    dynamic_decision::ObstaclePredictionInput object;
    object.id = raw_object.id;
    // 直接复制map目标位置及物理尺寸。
    object.current_position = {raw_object.x, raw_object.y};
    object.length = raw_object.length;
    object.width = raw_object.width;

    // 原始预测列表为空时标为静态，分类保持独立于核心预测点清洗。
    object.is_static = raw_object.predicted_trajectory.empty();
    object.predicted_points.reserve(
        raw_object.predicted_trajectory.size());
    for (std::size_t index = 0;
         index < raw_object.predicted_trajectory.size();
         ++index) {
      const DynamicDecisionPredictionPoint& raw_point =
          raw_object.predicted_trajectory[index];
      dynamic_decision::PredictedPoint point;
      point.position = {raw_point.x, raw_point.y};
      // 当前协议不使用 PointStamped.header.stamp，时间由数组下标和配置 dt 确定。
      point.relative_time =
          static_cast<double>(index) * config_.algorithm.prediction_dt;
      object.predicted_points.push_back(point);
    }
    // 核心从map预测点拟合速度及方向，不接收感知velocity或heading。
    input->obstacles.push_back(std::move(object));
  }
  return true;
}

dynamic_decision::DynamicDecisionOutput
DynamicDecisionInterface::Evaluate(
    const dynamic_decision::DynamicDecisionInput& input,
    dynamic_decision::Polyline::Counter* counter,
    const dynamic_decision::DecisionLogSink& log,
    dynamic_decision::DynamicDecisionTrace* trace) const {
  if (!trace) return dynamic_decision::decide(input, config_.algorithm, counter, log);
  try {
    return dynamic_decision::decide(input, config_.algorithm, counter, log, trace);
  } catch (const std::exception& exception) {
    // 诊断采集异常时，使用相同输入重新执行无诊断计算。
    trace->ResetResults();
    trace->failure_reason = "visual_trace_failure";
    if (log) log(std::string("[动态绕障] [可视化] 诊断采集失败，按同一输入继续决策：") + exception.what());
    return dynamic_decision::decide(input, config_.algorithm, counter, log);
  }
}

bool DynamicDecisionInterface::ApplyOutput(
    const dynamic_decision::DynamicDecisionOutput& output,
    std::uint64_t decision_sequence,
    BehaviorDecision* behavior,
    std::string* error,
    const BehaviorDecision* local_baseline) const {
  SetError("", error);
  if (behavior == nullptr) {
    SetError("null_behavior_output", error);
    return false;
  }

  // 写入有效性、请求关联、目标及原因等诊断字段。
  behavior->decision_valid = output.valid;
  behavior->decision_sequence = decision_sequence;
  behavior->source_trajectory_stamp_ns =
      output.source_trajectory_stamp_ns;
  behavior->target_obstacle_id = output.target_id;
  behavior->decision_reason = output.reason;
  behavior->decision_gap = output.gap;
  behavior->decision_tau = output.tau;

  if (!output.valid) {
    SetError("dynamic_decision_invalid:" + output.reason, error);
    return false;
  }

  // 基础行为已有停车约束时，保留停车及其优先级。
  if (local_baseline != nullptr &&
      (local_baseline->need_stop ||
       local_baseline->behavior_type == BehaviorType::BEHAVIOR_STOP_WAIT ||
       local_baseline->planner_mode == PlannerMode::PLANNER_MODE_STOP)) {
    behavior->behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
    behavior->planner_mode = PlannerMode::PLANNER_MODE_STOP;
    behavior->need_stop = true;
    behavior->allow_obstacle_avoidance = false;
    behavior->allow_lane_change = false;
    behavior->priority = local_baseline->priority;
    behavior->target_obstacle_id = local_baseline->target_obstacle_id;
    behavior->decision_reason = "local_stop_preserved:" + output.reason;
    return true;
  }

  // KEEP adds no restriction to the existing scene behavior.
  if (local_baseline && output.action == dynamic_decision::Action::KEEP) return true;
  if (local_baseline && output.action == dynamic_decision::Action::OVERTAKE &&
      !local_baseline->allow_obstacle_avoidance) {
    behavior->decision_reason = "local_avoidance_prohibited:" + output.reason;
    return true;
  }

  // 重置停车/绕障许可后映射动作；速度、加速度和前瞻距离保持原值。
  behavior->need_stop = false;
  behavior->allow_obstacle_avoidance = false;
  switch (output.action) {
    case dynamic_decision::Action::KEEP:
      behavior->behavior_type = BehaviorType::BEHAVIOR_KEEP_LANE;
      behavior->planner_mode = PlannerMode::PLANNER_MODE_CRUISE;
      behavior->allow_obstacle_avoidance = true;
      break;
    case dynamic_decision::Action::FOLLOW:
      behavior->behavior_type = BehaviorType::BEHAVIOR_FOLLOW;
      behavior->planner_mode = PlannerMode::PLANNER_MODE_FOLLOW;
      break;
    case dynamic_decision::Action::STOP:
      behavior->behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
      behavior->planner_mode = PlannerMode::PLANNER_MODE_STOP;
      behavior->need_stop = true;
      behavior->allow_lane_change = false;
      break;
    case dynamic_decision::Action::OVERTAKE:
      behavior->behavior_type =
          BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE;
      behavior->planner_mode = PlannerMode::PLANNER_MODE_AVOIDANCE;
      behavior->allow_obstacle_avoidance = true;
      break;
  }
  return true;
}

bool DynamicDecisionInterface::Run(
    const DynamicDecisionRawInput& raw,
    std::uint64_t decision_sequence,
    BehaviorDecision* behavior,
    dynamic_decision::DynamicDecisionOutput* output,
    std::string* error,
    dynamic_decision::Polyline::Counter* counter,
    const dynamic_decision::DecisionLogSink& log,
    const BehaviorDecision* local_baseline,
    dynamic_decision::DynamicDecisionTrace* trace) const {
  SetError("", error);
  if (trace) trace->ResetResults();
  if (output == nullptr) {
    SetError("null_decision_output", error);
    if (trace) trace->failure_reason = "null_decision_output";
    if (log) {
      log("[动态绕障] [输出失败] 决策输出指针为空 code=null_decision_output；本轮不执行动态决策");
    }
    return false;
  }
  // 禁用或输入失败时，返回携带原因及轨迹时间戳的无效结果。
  if (!config_.enabled) {
    *output = dynamic_decision::DynamicDecisionOutput{};
    output->source_trajectory_stamp_ns = raw.trajectory.stamp_ns;
    output->reason = "dynamic_decision_disabled";
    if (trace) trace->failure_reason = output->reason;
    if (behavior != nullptr) {
      std::string ignored_error;
      ApplyOutput(*output, decision_sequence, behavior, &ignored_error);
    }
    SetError("dynamic_decision_disabled", error);
    LogInputFailure(log, "dynamic_decision_disabled", raw, config_);
    return false;
  }

  dynamic_decision::DynamicDecisionInput input;
  std::string local_error;
  std::string* build_error = error != nullptr ? error : &local_error;
  if (!BuildInput(raw, &input, build_error)) {
    *output = dynamic_decision::DynamicDecisionOutput{};
    output->reason = *build_error;
    if (trace) trace->failure_reason = output->reason;
    output->source_trajectory_stamp_ns = raw.trajectory.stamp_ns;
    if (behavior != nullptr) {
      std::string ignored_error;
      ApplyOutput(*output, decision_sequence, behavior, &ignored_error);
    }
    LogInputFailure(log, output->reason, raw, config_);
    return false;
  }

  // 暂存核心结果日志，行为映射完成后记录最终候选。
  dynamic_decision::DecisionLogSink decision_log;
  std::string final_log;
  if (log) {
    decision_log = [&log, &final_log](const std::string& line) {
      if (line.rfind("[动态绕障] [决策结果]", 0) != 0) {
        log(line);
        return;
      }
      final_log = line;
    };
  }
  *output = Evaluate(input, counter, decision_log, trace);
  const bool applied = ApplyOutput(*output, decision_sequence, behavior, error, local_baseline);
  if (applied && log) {
    // 基础停车联锁生效时，日志记录STOP候选及被抑制的原始动作。
    if (local_baseline != nullptr &&
        behavior->decision_reason.rfind("local_stop_preserved:", 0) == 0) {
      std::ostringstream line;
      line << "[动态绕障] [决策结果] 动作=停车(STOP) 原因=保留本周期原局部决策停车约束"
           << " code=" << behavior->decision_reason
           << " 原need_stop=" << local_baseline->need_stop
           << " 原行为=" << static_cast<int>(local_baseline->behavior_type)
           << " 原规划模式=" << static_cast<int>(local_baseline->planner_mode)
           << " 原优先级=" << local_baseline->priority
           << " 原局部原因=" << local_baseline->decision_reason
           << " 被抑制的动态动作=" << dynamic_decision::actionName(output->action)
           << " 被抑制目标ID=" << output->target_id
           << " 轨迹时间戳=" << output->source_trajectory_stamp_ns;
      log(line.str());
    } else if (!final_log.empty()) {
      log(final_log);
    }
  }
  if (!applied && output->valid && log) {
    log("[动态绕障] [输出失败] 决策已计算但行为输出映射失败 code=" +
        (error != nullptr ? *error : std::string("unknown")));
  }
  return applied;
}

}  // namespace local_decision
