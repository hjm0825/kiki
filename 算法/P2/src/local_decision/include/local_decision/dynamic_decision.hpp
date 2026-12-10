// 动态障碍物行为决策：KEEP / FOLLOW / STOP / OVERTAKE。
// 正式接口使用路径、车体走廊及预测点序列；Snapshot接口转换后调用相同核心。
// s为路径累计弧长[m]，沿实际行驶方向递增；lateral为路径法向偏距[m]，左正右负。
// 路径法向定义为(-tangent.y, tangent.x)。

#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace dynamic_decision {

struct Point2 {
  double x = 0.0;
  double y = 0.0;
};

struct Target {
  std::string id;
  Point2 pos;                     // 世界系质心
  double vx = 0.0;
  double vy = 0.0;                // 世界系速度
  double length = 2.0;
  double width = 1.0;
};

// 构造兼容目标，并为无效尺寸设置默认值。
Target makeTarget(const std::string& id, double x, double y, double vx, double vy,
                  double scaleX, double scaleY);

struct Config {
  double stillSpeed = 0.1;  // 可靠运动方向的最小拟合速度 [m/s]。
  double sameDirAngleDeg = 26.6;  // 同向判定的速度/路径切向夹角上限 [deg]。
  double sameDirSpan = 2.0;  // 旧STOP释放观测的弦向半跨度 [m]；<=0取线段切向。
  double slowSpeed = 0.5;  // 保留的历史慢车阈值 [m/s]；正式核心未使用。
  double overtakeSpeedDiff = 1.0;  // 动态超车的最小追赶速差 [m/s]。
  double overtakeMinGap = 3.0;  // 动态超车的最小当前包络净距 [m]。
  double followRatio = 2.0;  // 跟车距离系数 [s]；距离按followMin/followMax限幅。
  double followMin = 0.6;  // 最小跟车触发净距 [m]。
  double followMax = 2.5;  // 最大跟车触发净距 [m]。
  double rearMargin = 2.0;  // 保留的历史后向裕量 [m]；正式核心未使用。
  double rearClosingSpeed = 1.0;  // 保留的历史后车逼近阈值 [m/s]；正式核心未使用。
  double horizon = 10.0;  // 未来冲突扫描时域 [s]，从t=0开始。
  double timeStep = 0.2;  // 冲突扫描时间步长 [s]。
  // If both supplied ego speeds are near zero, scan a reachable launch.
  double stoppedLaunchSpeed = 2.0;  // launch cruise speed [m/s].
  double stoppedLaunchAcceleration = 1.0;  // launch acceleration [m/s^2].
  bool ignoreHistoricalConflict = true;  // 保留的历史冲突开关；正式核心仅扫描未来。
  double frontLength = 20.0;  // 规划端约定的前向路径长度 [m]；核心不裁剪路径。
  double backLength = 10.0;  // 规划端约定的后向路径长度 [m]；核心不裁剪路径。
  double maxTargetSpeed = 8.0;  // 目标拟合速度幅值上限 [m/s]，并参与跳点门限。
  int projectionWindowSegments = 40;  // 投影搜索半窗 [段]；<=0全量搜索。
  double stopMinHold = 0.5;  // 旧有状态接口的STOP最小保持时间 [s]。
  int stopClearCycles = 5;  // 旧有状态接口释放STOP所需的连续安全周期数。
  double stopReleaseMargin = 0.2;  // 旧STOP释放所需的目标包络越界余量 [m]。
  double stopDirectionSpeed = 0.05;  // 旧STOP锁存横穿方向的最小横向速度 [m/s]。
};

// 已废弃的恒速输入，兼容重载转换为DynamicDecisionInput。
struct Snapshot {
  std::vector<Point2> plan;  // 按实际行驶方向排列的局部路径，至少两个不同点。
  double halfLeft = 0.0;  // 左侧碰撞半宽 [m]，>0。
  double halfRight = 0.0;  // 右侧碰撞半宽 [m]，>0。
  double egoX = 0.0;
  double egoY = 0.0;
  double egoSpeed = 0.0;  // 实际速度 [m/s]；兼容转换取绝对值。
  double egoPlanSpeed = -1.0;  // 名义规划速度 [m/s]；<0时兼容转换使用实际速度。
  double egoLength = 0.0;  // 自车长度 [m]。
  Point2 goal;  // 扫描终点；预测弧长超过终点后停止扫描。
  std::vector<Target> targets;
  bool targetsFresh = false;  // 外部判定的目标时效。
};

enum class Action { KEEP, FOLLOW, STOP, OVERTAKE };

const char* actionName(Action action);   // "KEEP" / "FOLLOW" / "STOP" / "OVERTAKE"

// Snapshot兼容输出，行为和诊断由正式核心结果转换。
struct Result {
  Action action = Action::KEEP;
  std::string targetId;  // 选中目标ID；KEEP时为空。
  std::string reason;
  double gap = 0.0;  // 包络纵向净距 [m]；STOP取冲突时刻，FOLLOW/OVERTAKE取当前时刻。
  double tau = 0.0;  // 首次未来冲突时刻 [s]；无冲突时为inf。
  double lateralEgo = 0.0;  // 自车横向偏距 [m]。
  int degenerateTargets = 0;  // 正式核心返回的异常目标计数。
};

// 旧有状态兼容接口的跨周期STOP保持及释放状态。
struct DecisionState {
  bool stopLatched = false;
  std::string targetId;
  std::string triggerReason;
  double heldSeconds = 0.0;
  double latchedPredictionSpeed = 0.0;  // 触发时的预测速度，制动后也不降低
  int crossingDirection = 0;            // +1 从右向左，-1 从左向右，0 尚未可靠观测
  bool targetEnteredCorridor = false;   // 目标是否已进入过走廊。
  int clearCycles = 0;
  Result latchedResult;                 // 最近一次STOP的几何诊断。
};

enum class RunDirection {
  UNKNOWN = 0,  // 未知方向，输入校验拒绝。
  FORWARD = 1,  // 前进；path 中点已按实际行驶方向排列。
  REVERSE = 2,  // 倒车；path 仍按实际行驶方向排列，速度仍传非负标量。
};

// map预测采样点；relative_time为相对感知帧时刻的秒数。
struct PredictedPoint {
  Point2 position;
  double relative_time = 0.0;
};

// 单目标输入，当前位置与预测点使用相同坐标系。
struct ObstaclePredictionInput {
  std::string id;                 // 感知跟踪 ID，用于输出关联和回放排查。
  Point2 current_position;        // 感知当前位置，不等同于预测序列首点。
  double length = 0.0;           // 三维包围盒dimensions.x [m]。
  double width = 0.0;            // 三维包围盒 dimensions.y [m]。

  // true表示感知原始预测列表为空，按静态目标处理；分类独立于预测点清洗。
  bool is_static = false;
  // 时序预测点，用于插值及多点速度/方向拟合。
  std::vector<PredictedPoint> predicted_points;
};

// ROS无关的单帧算法输入，坐标及消息时效由适配层校验。
struct DynamicDecisionInput {
  std::uint64_t source_trajectory_stamp_ns = 0;  // 原始局部轨迹时间戳，原样回传。
  std::vector<Point2> path;       // 按实际行驶方向排列的局部路径，至少两个不同点。
  Point2 goal;                   // 决策扫描终点，通常取path.back()。

  Point2 ego_position;           // 自车中心位置，与 path 同坐标系。
  double ego_actual_speed = 0.0; // 实际速度标量 [m/s]，始终非负。
  double ego_plan_speed = 0.0;   // 未被 STOP 覆盖的名义规划速度 [m/s]。
  double ego_length = 0.0;       // 自车车身长度 [m]。
  double half_left = 0.0;        // 以路径为中心线的左侧碰撞半宽 [m]。
  double half_right = 0.0;       // 右侧碰撞半宽 [m]。
  RunDirection run_direction = RunDirection::UNKNOWN;

  std::vector<ObstaclePredictionInput> obstacles;
  bool targets_fresh = false;    // 外部判定的目标时效。
};

// 决策门限及预测采样、清洗、尾部拟合参数。
struct DynamicDecisionConfig {
  Config decision;

  double prediction_dt = 0.1;              // 预测点默认间隔 [s]。
  int tail_fit_min_points = 3;              // 尾部速度线性拟合所需最少点数。
  double tail_fit_window = 1.0;             // 参与尾部拟合的最近时间窗 [s]。
  double tail_fit_max_rmse = 0.5;           // 拟合均方根误差上限 [m]。
  double tail_fit_min_direction_cos = 0.0;  // 分段位移与拟合方向的最小夹角余弦。
  double prediction_max_jump = 2.0;         // 单步绝对跳变上限 [m]。
  double prediction_jump_speed_scale = 1.5; // 速度相关跳变限制的放大系数。

  double static_overtake_min_gap = 3.0;     // 静态目标由 STOP 转 OVERTAKE 的最小纵向净距 [m]。
};

// 单帧行为输出及诊断字段。
struct DynamicDecisionOutput {
  bool valid = false;            // false表示输入或配置无效，action不具备执行语义。
  Action action = Action::KEEP;
  std::uint64_t source_trajectory_stamp_ns = 0;
  std::string target_id;         // 导致当前最高优先级行为的障碍物 ID。
  std::string reason;            // 稳定的诊断字符串，供日志和回放使用。
  double gap = 0.0;              // 目标与自车包络间的纵向净距 [m]。
  double tau = 0.0;              // 预计冲突相对时刻 [s]。
  int degenerate_targets = 0;    // 本帧被修正或丢弃的异常目标数。

  // 仅回传最终选中目标的尾部拟合结果，用于调试外推行为。
  bool prediction_tail_fit_valid = false;
  double prediction_tail_vx = 0.0;
  double prediction_tail_vy = 0.0;
};

// 同次计算的可选诊断数据，不参与行为选优。
enum class TraceEvaluation { EVALUATED, DEGRADED_EVALUATED, SKIPPED };
enum class PredictionDisplayPhase { PERCEPTION, EXTRAPOLATED, HELD };
struct PredictionDisplaySample {
  Point2 position;
  double time = 0.0;
  double yaw = 0.0;
  bool heading_valid = false;
  PredictionDisplayPhase phase = PredictionDisplayPhase::PERCEPTION;
};
struct ObstacleDecisionTrace {
  std::size_t source_index = 0;
  std::string id;
  bool is_static = false;
  TraceEvaluation evaluation = TraceEvaluation::SKIPPED;
  Action action = Action::KEEP;
  std::string reason = "not_evaluated";
  bool selected = false;
  Point2 observed_position, algorithm_t0_position;
  double raw_length = 0.0, raw_width = 0.0;
  double used_length = 0.0, used_width = 0.0;
  bool geometry_adjusted = false;
  std::size_t raw_prediction_count = 0, clean_prediction_count = 0, rejected_points = 0;
  bool tail_fit_valid = false;
  Point2 tail_velocity;
  double prediction_end_time = 0.0;
  std::vector<PredictedPoint> clean_points;
  double current_s = 0.0, current_lateral = 0.0, current_gap = 0.0;
  bool in_corridor = false, entirely_behind = false, same_direction = false;
  bool basis_valid = false;
  double basis_tau = 0.0, basis_target_s = 0.0, basis_ego_s = 0.0;
  double basis_lateral = 0.0, basis_gap = 0.0;
  Point2 basis_target_position, basis_ego_position, basis_tangent;
  bool has_collision = false;
  double first_collision_tau = 0.0;
  double collision_target_s = 0.0, collision_ego_s = 0.0, collision_lateral = 0.0;
  Point2 collision_target_position, collision_ego_position;
  std::size_t checked_samples = 0, valid_projections = 0, failed_projections = 0;
  double scanned_until = 0.0;
  bool detail_available = false;
  std::vector<PredictionDisplaySample> display_samples;
};
struct DynamicDecisionTraceOptions {
  std::size_t max_objects = 200;
  std::size_t max_points_per_object = 128;
};
struct DynamicDecisionTrace {
  DynamicDecisionTraceOptions options;
  bool valid = false, details_truncated = false, has_selected = false;
  std::string failure_reason;
  std::uint64_t source_trajectory_stamp_ns = 0;
  std::size_t selected_source_index = 0;
  std::vector<Point2> path;
  Point2 ego_position;
  double ego_s = 0.0, goal_s = 0.0, ego_length = 0.0, half_left = 0.0, half_right = 0.0;
  double prediction_speed = 0.0, time_step = 0.0, configured_horizon = 0.0;
  int sample_count = 0;
  double effective_last_sample_time = 0.0;
  std::vector<ObstacleDecisionTrace> objects;
  void ResetResults() { const auto saved = options; *this = DynamicDecisionTrace{}; options = saved; }
};

// 对预测点做局部速度拟合，返回有效显示朝向。
bool EstimatePredictionHeading(const std::vector<PredictedPoint>& points,
                               double time, const DynamicDecisionConfig& config,
                               double* yaw);

struct Projection {
  double s = 0.0;
  double lateral = 0.0;
  int segment = -1;
  bool clamped = false;            // 垂足落在所选线段之外（被钳到端点）
  bool valid = false;
};

// 折线及预计算弧长、法向；一次build供多个目标投影使用。
class Polyline {
 public:
  struct Counter {
    long long scannedSegments = 0;   // scan() 累计判过的线段数
    long long fullScans = 0;         // 局部窗口回退到全扫的次数
    long long outsideChecks = 0;     // 网格校验「窗外有没有更近的段」累计比过的段数
    long long arcChecks = 0;         // 自车弧长邻域二次判据累计判过的段数
    // outsideChecks和arcChecks记录局部搜索以外的额外扫描。
  };

  bool build(const std::vector<Point2>& raw);
  bool valid() const { return points_.size() >= 2; }
  std::size_t size() const { return points_.size(); }
  std::size_t segmentCount() const { return points_.empty() ? 0 : points_.size() - 1; }
  double length() const { return cumS_.empty() ? 0.0 : cumS_.back(); }
  const std::vector<Point2>& points() const { return points_; }
  const std::vector<double>& cumulativeS() const { return cumS_; }

  // seedSegment<0时全量搜索；其他情况先局部搜索，边界命中时扩窗。
  // 网格检查窗外更近线段；局部结果未通过检查时回退全量搜索。
  Projection project(double x, double y, int seedSegment = -1) const;

  // 返回线段单位切向及左向法向；退化段返回false。
  bool segmentFrame(int segment, Point2& tangent, Point2& normal) const;

  // 在[sEgo-halfSum, sEgo+halfSum]内检查横向走廊重叠。
  // 返回最近的有效线段命中，并将其弧长写入sHit。
  bool inBandWithinArc(double x, double y, double halfLeft, double halfRight, double sEgo,
                       double halfSum, int egoSegment, double& sHit) const;

  int windowSegments = 40;
  mutable Counter counter;

 private:
  Projection scan(double x, double y, int lo, int hi) const;
  // 段 segment 到 (x,y) 的距离平方。退化段返回 inf，与 scan() 跳过它一致。
  double segmentDistance2(double x, double y, int segment) const;
  int cellX(double x) const;
  int cellY(double y) const;
  // 按线段包围盒建立2m空间网格；范围或容量超限时停用网格。
  bool buildGrid();
  // 检查[lo,hi]外是否存在距离平方小于bestD2的线段；网格不可用时返回true。
  bool outsideCloser(double x, double y, double bestD2, int lo, int hi) const;

  std::vector<Point2> points_;
  std::vector<double> cumS_;
  std::vector<double> dx_;
  std::vector<double> dy_;
  std::vector<double> len2_;
  std::vector<double> nx_;
  std::vector<double> ny_;

  // 窗外最近线段检查所用的空间网格。
  std::vector<int> gridHead_;      // 网格链表头下标，-1为空。
  std::vector<int> gridNodeSeg_;   // 节点 -> 段索引
  std::vector<int> gridNodeNext_;  // 节点 -> 同格下一节点（一段可落进多格 ⇒ 每格一个节点）
  double gridMinX_ = 0.0;
  double gridMinY_ = 0.0;
  double gridInvCell_ = 1.0;
  int gridW_ = 0;
  int gridH_ = 0;
  bool gridOk_ = false;
};

// 返回clamp(speed*followRatio, followMin, followMax)的跟车触发距离。
double followDistance(double speed, const Config& config);

// 可选日志回调，接收输入失败原因、异常目标及最终判定依据。
using DecisionLogSink = std::function<void(const std::string&)>;
// 根据预测点与自车走廊的时空冲突，返回最高优先级行为及诊断。
DynamicDecisionOutput decide(
    const DynamicDecisionInput& input,
    const DynamicDecisionConfig& config,
    Polyline::Counter* counter_out = nullptr,
    const DecisionLogSink& log = {},
    DynamicDecisionTrace* trace = nullptr);

// 废弃的无状态兼容入口，转换为正式预测输入后计算。
[[deprecated("Use DynamicDecisionInput and DynamicDecisionConfig")]]
Result decide(const Snapshot& snapshot, const Config& config,
              Polyline::Counter* counterOut = nullptr);

// 废弃的有状态兼容入口，保存STOP触发速度及横穿方向。
// 目标完整包络越过对侧边界和余量，且满足保持时间与安全周期数后释放。
// 正且有限的dtSeconds计入保持时间；0表示同周期重算。
[[deprecated("Use the prediction-sequence interface; legacy STOP latch is compatibility-only")]]
Result decide(const Snapshot& snapshot, const Config& config, DecisionState& state,
              double dtSeconds, Polyline::Counter* counterOut = nullptr);

}  // namespace dynamic_decision
