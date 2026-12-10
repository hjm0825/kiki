#pragma once

#include <limits>
#include <vector>

#include "local_decision/local_decision_types.hpp"

namespace local_decision {

// 基于障碍物地图的窄通道识别配置。
// 字段与建议默认值对应《基于障碍物地图的窄通道识别算法方案》文档第十六节。
struct NarrowPassageDetectorConfig {
  double lookahead_distance = 20.0;      // 前向检测距离
  double slice_resolution = 0.2;         // 参考线切片间隔
  double lateral_search_range = 5.0;     // 横向搜索范围（单侧）
  double lateral_safety_buffer = 0.3;    // 车辆左右安全距离
  double obstacle_buffer = 0.2;          // 障碍物膨胀距离
  double narrow_margin = 0.5;            // 窄通道判定裕度
  double min_narrow_length = 0.3;        // 首次进入的最小窄通道长度；确认后允许同段正长度候选
  double short_segment_classification_length = 2.0;
  double gap_merge_threshold = 1.0;      // 零散窄切片合并距离
  double occupancy_threshold = 0.5;      // 障碍物地图占用概率阈值
  int enter_confirm_frames = 3;          // 同一候选段累计真实检出帧数
  int enter_max_missing_frames = 5;      // 进入确认期间允许连续缺失帧数
  int exit_confirm_frames = 5;           // 退出窄通道所需连续帧数 N（时间滤波）
  int max_map_points = 4000;             // 单帧最多处理的占用点（性能护栏）

  // ---- 稀疏障碍物边界连续化（方案文档 §6.3 / §7-8 / §11-12） ----
  bool enable_sparse_gap_bridge = true;           // 总开关
  bool slice_aggregation_enabled = true;           // 切片级横向聚合开关
  double bridge_max_longitudinal_gap = 0.8;        // 同侧最大纵向间隙补齐距离
  double bridge_max_lateral_jump = 0.4;            // 同侧最大横向跳变
  double bridge_side_deadband = 0.3;               // 中央保护区半宽
  double bridge_max_heading_error = 0.52;          // 最大航向误差 (rad)
  int bridge_min_support_points = 2;               // 最小支持点数
  double bridge_max_virtual_ratio = 0.4;           // 最大虚拟补齐比例
  int slice_min_support_points = 2;                // 切片聚合最小支持点数
  // 切片面序统计量离群剔除（修复中心线不在障碍物中间）：
  // 左/右面不再取单点 min/max，而是忽略每侧最极端的 m 个孤立占用点，
  // 避免单个噪点 cell 把间隙压窄并平移通道中心。0 = 原纯极值行为。
  int slice_face_outlier_rejection = 1;
  // 占用 cell 与离散障碍物列表交叉校验（默认关闭，已被实测证伪）：
  // 原设想剔除“无任一被跟踪离散障碍物佐证”的栅格点以消除噪点。
  // 但 rosbag2_2026_10_17-16_06_21 实测：占用栅格 2124 cell 中仅 107 个能被
  // 8 个离散障碍物佐证，95% 被误删——离散障碍物列表并非栅格静态障碍物的
  // 超集（构成窄通道近处 ±0.7m 的静态结构只在栅格里、不在离散列表），
  // 剔除后左右面塔缩到远处 3~4.4m、min_width=6、段为空，全程不进窄通道。
  // 保留代码以备将来获得完整离散障碍物列表时启用；默认 false。
  bool enable_obstacle_list_cross_check = false;
  double obstacle_cross_check_distance = 0.6;
  // 自车 footprint 剔除（修复占用栅格把自车车体当成窄通道障碍物）：
  // rosbag2_2026_10_17-16_25_49 实测——占用栅格在 s=[0,2.4]（=车长 2.4m）、
  // ±0.6m（≈车半宽）处形成完美对称的近场夹心，285 帧稳定不变，使可用宽度
  // =1.22 < 车宽 1.5、geometry_passable=0，且因对称把物理中心钉在参考线
  // （center≈0，轨迹不偏移）。而 s≥3.2 处道路实际开阔(±3m)，7 个离散障碍物
  // 全在 3.5m 外路外。该假夹心即自车 footprint（或近场地面反射）。
  // 按自车几何定向剔除车体框内占用点，只删车体覆盖区、不误伤远处真实结构
  // （区别于已证伪的 cross-check）。车辆参考点为后轴：车体纵向
  // u∈[-rear_overhang, length-rear_overhang]，横向 |v|<=width/2，四周外扩
  // ego_footprint_margin。
  bool enable_ego_footprint_filter = true;
  double ego_footprint_margin = 0.2;
  // 道路边界外障碍物过滤：剔除投影到切片后横向位置超出道路边界的占用点，
  // 避免路外障碍物（路边树木、建筑、围墙等）压缩可通行宽度并偏移通道中心。
  // 实测 rosbag2_2026_10_19：8 个障碍物横向偏移 3.6~6.1m，全部在道路边界
  // （±2m）外，导致入口中点被拉到车辆当前位置而非窄通道实际入口。
  bool enable_road_boundary_filter = true;
  // 道路边界过滤裕度（m）：在道路边界外侧额外扩展此距离，容忍定位/地图误差。
  // 占用点横向偏移超出 (road_boundary + margin) 时被剔除。
  double road_boundary_margin = 0.3;
  // 近场无佐证占用点过滤：剔除车辆前方 near_field_exclusion_distance 范围内
  // 且无离散障碍物佐证的占用栅格 cell。
  // 问题背景：rosbag2_2026_10_19 经道路边界过滤后剩余 163 个 cell，全部在
  // 道路边界内但无任何离散障碍物佐证（8 个离散障碍物均在 3.6m 外），这些
  // cell 在 s=[0,6] 形成 1.2~2.6m 的假窄 corridor，使入口中点被拉到车辆
  // 当前位置、轨迹在初始位置偏移。
  bool enable_near_field_uncorroborated_filter = true;
  // 近场过滤纵向距离（m）：车辆前方此距离内的占用点需离散障碍物佐证。
  double near_field_exclusion_distance = 3.0;
  // 近场佐证距离（m）：占用点到此距离内有离散障碍物即视为有佐证。
  double near_field_corroborate_distance = 1.5;
  int boundary_hold_frames = 3;                    // 边界短时保持帧数
  int kinematic_fail_confirm_frames = 5;           // 运动学失败确认帧数（修复 §4：3→5）
  int kinematic_recover_confirm_frames = 8;        // 运动学恢复确认帧数（修复 §4：5→8）
  double kinematic_immediate_fail_ratio = 1.5;     // 运动学立即失败曲率倍数

  // ---- 段聚合分位数 / 时序 EMA 平滑（修复中心线跳变 §1） ----
  // 0.0 = 纯 min（最严格），0.1 = p10（滤除单帧边缘切片），0.5 = 中位数。
  double segment_width_percentile = 0.1;
  // 段级 left/right/available 宽度的帧间 EMA 系数：0 = 不平滑，1 = 完全跟随当前帧。
  double segment_width_ema_alpha = 0.3;

  // ---- 段检测阈值滞回（修复中心线跳变 §2） ----
  // confirmed_narrow 时 FREE 判定阈值 = narrow_free_threshold_ratio * narrow_exit_hysteresis_ratio，
  // 使已确认的窄通道不会因单帧宽度略超阈值而整体消失。
  double narrow_exit_hysteresis_ratio = 1.1;
  // 窄通道 FREE 判定阈值：width_ratio > narrow_free_threshold_ratio 时判定为 FREE。
  // 问题背景：rosbag2_2026_10_20 道路宽度 4m、车辆宽度 1.6m 时，width_ratio = 4.0/1.7 = 2.35，
  // 原阈值 3.0 导致整条 4m 道路被判定为窄通道，入口中点被错误放置在车辆当前位置（s=0）。
  // 降低到 2.0 后，width_ratio = 2.35 > 2.0 → FREE，避免假窄通道检测。
  double narrow_free_threshold_ratio = 2.0;

  // ---- 曲率判定滞回 / 平滑（修复中心线跳变 §3） ----
  // max_curvature 帧间 EMA 系数：0 = 不平滑，1 = 完全跟随当前帧。
  double curvature_ema_alpha = 0.4;
  // 恢复阈值 = curvature_limit * curvature_recover_ratio（< 1.0 形成滞回带）。
  double curvature_recover_ratio = 0.85;

  // ---- 中心线稳定性与历史保持（修复中心线跳变 §5-§8） ----
  // 中心线末端超出窄通道段的纵向延伸长度（m），保证车辆出通道后有足够引导。
  double centerline_return_length = 4.0;
  // 历史中心线保持：当新中心线与历史中心线横向偏差小于此阈值（m）且无碰撞时，
  // 沿用历史中心线不更新，防止逐帧抖动。
  double centerline_history_keep_threshold = 0.30;
  // 历史中心线混合系数：0 = 完全使用历史，1 = 完全使用当前帧。
  // 当偏差超过 keep_threshold 时，用此系数渐进过渡到新中心线。
  double centerline_history_blend_alpha = 0.15;
  // 旧参数保留配置兼容性；当前历史复用验证不容忍侵入新的横向安全边界。
  double centerline_collision_margin = 0.10;
  // 正长度候选参考线刷新帧龄：达到后跳过 KEEP/BLEND，尝试当前生成结果。
  // 零长度真实瓶颈的历史复用只由当前校验决定，不因帧龄单独失效。
  int centerline_history_max_hold_frames = 30;

  // ---- 中心线形状修正：入口对准 / 内部居中 / 出口保持（修复 §9-§11） ----
  // 出口保持长度（m）：驶出窄通道段后，中心线继续沿用通道中心的纵向距离，
  // 保证车尾完全通过窄通道末端后才回归全局路径，避免车尾碰撞。
  // 实际取值 = max(此参数, 车长)，确保至少一个车身长度。
  double centerline_exit_hold_length = 2.5;
  // 内部居中保持开关：为真时窄通道内部（含入口前对准段）以稳健的
  // 通道中心（中位数）作为拟合目标，避免逐切片过度拟合障碍物边界抖动。
  bool centerline_hold_corridor_center = true;

  // ---- 三段轨迹架构（进入段锁定 + 内部段实时 + 退出段保持） ----
  // 进入段起点距窄通道入口的距离（m）。车辆进入此范围后开始生成进入段轨迹，
  // 生成后锁定不随第二段感知变化而调整，保证入口对准稳定性。
  double narrow_approach_distance = 7.0;
  // 进入段控制点距窄通道入口的距离（m）。控制点处横向偏移 = entry_center，
  // 确保车辆在到达入口前已对准窄通道中心。
  double entry_alignment_distance = 0.5;
  // 入口中心保持距离（m）：入口后在此距离内保持 offset = entry_center，
  // 不跟踪逐切片物理中心。解决入口附近物理中心因障碍物边界不对称而剧烈摆动
  // （如 0.07→1.13→0）导致轨迹横向偏移过大的问题。
  double entry_center_hold_distance = 3.0;
  // Legacy parameter retained for launch compatibility. Accepted entrance
  // geometry is now fixed in world coordinates, without EMA drift.
  double entry_center_ema_alpha = 0.05;
  // Entrance candidates are observed even outside the approach range.
  int entry_confirm_frames = 3;
  // Recommended approach length; retained parameter name for compatibility.
  double entry_min_connection_length = 5.0;
  double entry_degenerate_connection_length = 0.2;
  double entry_candidate_max_drift = 0.6;
  double entry_pair_max_s_gap = 0.8;
  // Legacy parameter retained for launch compatibility; no longer gates
  // trust. All valid, locally covered road polylines are trusted.
  std::vector<std::string> trusted_road_boundary_ids;
};

// 窄通道识别接口。核心算法只依赖标准 C++ 结构，不依赖 ROS。
class INarrowPassageDetector {
 public:
  virtual ~INarrowPassageDetector() = default;

  // 输入：车辆状态、局部参考线、道路宽度、地图元素、障碍物地图。
  // discrete_obstacles：感知跟踪的离散障碍物列表，用于与占用栅格 cell 交叉校验；
  // 默认为空（此时交叉校验自动禁用，保持原有行为）。
  // 输出：结构化的窄通道识别结果 NarrowPassageInfo。
  virtual NarrowPassageInfo Detect(
      const VehicleState& vehicle_state,
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const ObstacleMapContext& obstacle_map_context,
      const std::vector<ObstacleInfo>& discrete_obstacles = {}) = 0;
};

// 基于参考线切片 + 障碍物地图占用的规则实现。
// 算法流程对应文档第四/八/九/十/十二/十五节：
//   参考线切片 -> 查询道路边界 -> 查询切片附近占用 -> 计算可通行宽度
//   -> FREE/NARROW/BLOCKED 状态判定 -> 连续段提取与合并 -> 选择最近段 -> 原因分类。
// 注意：该组件持有 M/N 帧时间滤波状态，必须以单实例长期持有（不可每帧新建）。
class SliceBasedNarrowPassageDetector final : public INarrowPassageDetector {
 public:
  explicit SliceBasedNarrowPassageDetector(
      const NarrowPassageDetectorConfig& config);

  NarrowPassageInfo Detect(
      const VehicleState& vehicle_state,
      const LocalRouteContext& route_context,
      const RoadWidthContext& road_width_context,
      const MapElementContext& map_element_context,
      const ObstacleMapContext& obstacle_map_context,
      const std::vector<ObstacleInfo>& discrete_obstacles = {}) override;

 private:
  enum class BoundarySource { Missing, WidthFallback, RoadGeometry, ObservedObstacle,
                              BridgedObstacle, History };
  enum class EntrySource { None, BilateralObstacles, MixedBoundary, RoadNarrowing };
  struct BoundaryEvidence {
    double physical = 0.0;
    double safe = 0.0;
    BoundarySource source = BoundarySource::Missing;
    int observation_count = 0;
    bool trusted = false;
  };
  // 切片状态（文档 §12）。
  enum class SliceState { FREE, NARROW, BLOCKED };

  // 切片边界支持状态（方案文档 §9）。
  struct SliceBoundarySupport {
    double left_boundary = std::numeric_limits<double>::max();
    double right_boundary = -std::numeric_limits<double>::max();
    int left_support_count = 0;
    int right_support_count = 0;
    bool left_reliable = false;
    bool right_reliable = false;
  };

  // 参考线上的一个切片采样点。
  struct SlicePoint {
    double s = 0.0;
    double x = 0.0;
    double y = 0.0;
    double yaw = 0.0;
  };

  // 单个切片的宽度信息（文档 §9）。
  struct SliceWidthInfo {
    double s = 0.0;
    double left_available_width = 0.0;
    double right_available_width = 0.0;
    double available_width = 0.0;
    double road_width = 0.0;
    bool has_obstacle = false;      // 该切片是否有障碍物占用（用于原因分类）
    bool boundary_limited = false;  // 是否被道路边界压缩（用于原因分类）
    SliceState state = SliceState::FREE;
  };

  // 连续窄通道段（文档 §12）。
  struct NarrowSegment {
    double start_s = 0.0;
    double end_s = 0.0;
    double length = 0.0;
    double min_available_width = 0.0;
    double min_left_width = 0.0;
    double min_right_width = 0.0;
    double road_width = 0.0;
    bool passable = true;
    bool has_obstacle = false;
    bool boundary_limited = false;
  };

  // 沿参考线从 matched_s 向前按 slice_resolution 生成切片采样点。
  std::vector<SlicePoint> BuildSlices(
      const LocalRouteContext& route_context) const;

  // 查询道路左右边界横向位置（left 为正、right 为负）。
  // v1 使用 RoadWidthContext 的可用宽度作为道路可行驶半宽度，
  // 后续可升级为基于 MapElementContext.road_boundaries 的逐 s 几何查询。
  void QueryRoadBoundary(
      const RoadWidthContext& road_width_context,
      double* left_boundary_l,
      double* right_boundary_l) const;

  // 计算单个切片的左右可用宽度和状态（文档 §9/§11）。
  // use_exit_hysteresis=true 时 FREE 阈值提高，用于已确认窄通道的滞回保持。
  SliceWidthInfo ComputeSliceWidth(
      double s,
      double road_width,
      double left_boundary_l,
      double right_boundary_l,
      double left_obstacle_min_l,
      double right_obstacle_max_l,
      bool has_obstacle,
      double vehicle_required_width,
      bool use_exit_hysteresis = false) const;

  // 连续段提取 + 零散窄切片合并；长度准入由 Detect 按确认状态处理。
  std::vector<NarrowSegment> ExtractSegments(
      const std::vector<SliceWidthInfo>& width_infos) const;

  // 窄通道形成原因分类（文档 §14）。
  NarrowReason ClassifyReason(const NarrowSegment& segment) const;

  // 同段累计 M 个真实检出帧确认进入，有限缺失暂停累计；连续 N 帧确认退出。
  NarrowPassageInfo ApplyTemporalFilter(
      const NarrowPassageInfo& raw_info, bool raw_is_narrow);
  void ResetPassageHistory(const char* reason);

  // Shared validation for zero-length reuse and normal KEEP/BLEND. Only the
  // existing history_centerline_ is cached; returned stations use today's route.
  const char* ValidateReferenceHistory(
      const VehicleState& vehicle, const LocalRouteContext& route,
      const ObstacleMapContext& map, const std::vector<SliceWidthInfo>& widths,
      std::vector<PathPoint>* projected) const;

  // 切片级横向聚合（方案文档 §6.3）：将每个切片上所有投影 cell 按
  // 横向位置分为左右集合，取极值构造稳定的切片级边界估计。
  void AggregateSliceBoundaries(
      const std::vector<std::vector<double>>& slice_left_l_values,
      const std::vector<std::vector<double>>& slice_right_l_values,
      std::vector<SliceBoundarySupport>* slice_supports) const;

  // 同侧短间隙补齐（方案文档 §7-8）：在 s-l 坐标系下检查同侧条件、
  // 纵向间隙、横向跳变、中央保护区等约束后线性插值补齐缺失切片。
  int BridgeSparseGaps(
      const std::vector<SlicePoint>& slices,
      const std::vector<SliceBoundarySupport>& slice_supports,
      std::vector<double>* left_boundary,
      std::vector<double>* right_boundary,
      std::vector<bool>* virtual_bridged) const;

  // 运动学结果防抖（方案文档 §12）：曲率轻微超限需连续多帧确认，
  // 已失败后需连续多帧恢复，曲率严重超限立即失败。
  bool ApplyKinematicDebounce(bool raw_kinematic_passable,
                               double max_curvature,
                               double curvature_limit);

  // 把世界坐标点 (x, y) 投影到切片，返回横向偏移 l（左正右负）。
  static double LateralOffsetToSlice(
      const SlicePoint& slice, double x, double y);

 private:
  NarrowPassageDetectorConfig config_;

  // ---- 时间滤波状态 ----
  int enter_count_ = 0;
  int enter_missing_count_ = 0;
  struct SceneCandidate {
    bool valid = false;
    PathPoint start;
    PathPoint end;
    double left_width = 0.0;
    double right_width = 0.0;
  } scene_candidate_;
  // Staged identity switch, not another reference/history cache. Commit only
  // after the new world-space segment is stable and the current one is lost.
  SceneCandidate pending_scene_candidate_;
  int pending_scene_frames_ = 0;
  int exit_count_ = 0;
  bool confirmed_narrow_ = false;
  NarrowPassageInfo last_confirmed_info_;

  // ---- 运动学防抖状态（方案文档 §12） ----
  int kinematic_fail_count_ = 0;
  int kinematic_recover_count_ = 0;
  bool kinematic_confirmed_fail_ = false;

  // World-space current-observation cache; reused samples keep their age.
  struct BoundaryObservation {
    Pose world;
    bool left = false;
    int age = 0;
    bool trusted_limiting_face = false;
  };
  std::vector<BoundaryObservation> boundary_observations_;

  // ---- 中心线历史保持状态（修复中心线跳变 §5-§8） ----
  std::vector<PathPoint> history_centerline_;
  bool history_centerline_valid_ = false;
  int history_hold_frames_ = 0;

  // ---- 三段轨迹状态（进入段锁定 + 内部段实时 + 退出段保持） ----
  bool entry_trajectory_locked_ = false;       // 进入段是否已锁定
  std::vector<PathPoint> locked_entry_centerline_;  // 锁定的进入段轨迹
  std::string entry_route_id_;
  bool entry_candidate_valid_ = false;
  Pose entry_candidate_world_;
  EntrySource entry_candidate_source_ = EntrySource::None;
  int entry_candidate_frames_ = 0;
  Pose locked_entry_world_;
  bool reference_station_anchor_valid_ = false;
  PathPoint reference_station_anchor_;
};

}  // namespace local_decision
