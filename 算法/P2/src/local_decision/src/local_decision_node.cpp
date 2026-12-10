#include <algorithm>
#include <chrono>
#include <cmath>
#include <stdexcept>
#include <ctime>
#include <memory>
#include <mutex>
#include <string>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include <rclcpp/rclcpp.hpp>
#include <carla_sim_msgs/diagnostic_source.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>
#include <ld_decider_msgs/msg/planning_input.hpp>
#include <glog/logging.h>

#include "local_decision/behavior_selector.hpp"
#include "local_decision/constraint_builder.hpp"
#include "local_decision/dynamic_decision_ros_adapter.hpp"
#include "local_decision/failure_monitor.hpp"
#include "local_decision/local_decision_engine.hpp"
#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/obstacle_analyzer.hpp"
#include "local_decision/obstacle_decider.hpp"
#include "local_decision/route_matcher.hpp"
#include "local_decision/ros_msg_converter.hpp"
#include "local_decision/scene_fusion_policy.hpp"
#include "local_decision/scene_recognizer.hpp"

namespace local_decision {

class LocalDecisionNode : public rclcpp::Node {
 public:
  LocalDecisionNode()
      : Node("local_decision_node") {
    LoadParams();
    module_diagnostics_ = et7_diagnostics::Source::create(
        *this, "local_decision", {{"local_decision", 2.0}});
    et7_diagnostics::Work initialization(
        module_diagnostics_, "local_decision", "INITIALIZE", 2.0, false);
    InitEngine();
    InitDynamicDecisionAdapter();
    InitRos();
    initialization.observe([&] {
      initialization.complete("UNKNOWN", "WAITING_FOR_FIRST_INPUT");
    });
  }

  // 返回已构造的动态决策适配器。
  DynamicDecisionRosAdapter& GetDynamicDecisionAdapter() {
    return *dynamic_decision_adapter_;
  }

 private:
  void LoadParams() {
    decision_rate_ = this->declare_parameter("decision_rate", 10.0);
    if (decision_rate_ <= 0.0) {
      RCLCPP_WARN(this->get_logger(), "Invalid decision_rate; using 10 Hz.");
      decision_rate_ = 10.0;
    }
    look_forward_distance_ = this->declare_parameter("look_forward_distance", 20.0);
    look_backward_distance_ = this->declare_parameter("look_backward_distance", 3.0);
    vehicle_state_topic_ = this->declare_parameter<std::string>(
        "topics.vehicle_state", "/vehicle/state");
    global_path_topic_ = this->declare_parameter<std::string>(
        "topics.global_path", "/planning/global_path");
    road_width_topic_ = this->declare_parameter<std::string>(
        "topics.road_width", "/map/road_width_context");
    map_element_topic_ = this->declare_parameter<std::string>(
        "topics.map_elements", "/map/map_element_context");
    environment_topic_ = this->declare_parameter<std::string>(
        "topics.environment", "/environment/context");
    obstacle_map_topic_ = this->declare_parameter<std::string>(
        "topics.obstacle_map", "/perception/obstacle_map");
    obstacles_topic_ = this->declare_parameter<std::string>(
        "topics.obstacles", "/perception/obstacles");
    planner_status_topic_ = this->declare_parameter<std::string>(
        "topics.planner_status", "/planning/local_planner_status");
    decision_frame_topic_ = this->declare_parameter<std::string>(
        "topics.decision_frame", "/local_decision/local_decision_frame");
    scene_status_topic_ = this->declare_parameter<std::string>(
        "topics.scene_status", "/local_decision/local_scene_status");
    debug_output_topic_ = this->declare_parameter<std::string>(
        "topics.debug_output", "/local_decision/debug_output");
    narrow_passage_marker_topic_ = this->declare_parameter<std::string>(
        "topics.narrow_passage_markers", "/local_decision/narrow_passage_markers");

    vehicle_state_timeout_ = this->declare_parameter("input_timeout.vehicle_state", 0.2);
    global_path_timeout_ = this->declare_parameter("input_timeout.global_path", 0.0);
    road_width_timeout_ = this->declare_parameter("input_timeout.road_width", 1.0);
    map_element_timeout_ = this->declare_parameter("input_timeout.map_elements", 0.0);
    environment_timeout_ = this->declare_parameter("input_timeout.environment", 2.0);
    obstacle_map_timeout_ = this->declare_parameter("input_timeout.obstacle_map", 0.5);
    obstacles_timeout_ = this->declare_parameter("input_timeout.obstacles", 0.5);
    planner_status_timeout_ = this->declare_parameter("input_timeout.planner_status", 0.5);

    force_all_scenes_ = declare_parameter("dynamic_decision.force_all_scenes", false);
    authoritative_obstacle_behavior_ = declare_parameter(
        "dynamic_decision.authoritative_obstacle_behavior", true);
    dynamic_stop_release_confirm_cycles_ = declare_parameter(
        "dynamic_decision.stop_release_confirm_cycles", 3);
    authoritative_default_motion_speed_ = declare_parameter(
        "dynamic_decision.authoritative_default_motion_speed", 0.5);
    if (dynamic_stop_release_confirm_cycles_ < 1) {
      RCLCPP_WARN(this->get_logger(),
                  "dynamic_decision.stop_release_confirm_cycles < 1; using 1");
      dynamic_stop_release_confirm_cycles_ = 1;
    }
    if (!std::isfinite(authoritative_default_motion_speed_) ||
        authoritative_default_motion_speed_ <= 0.0) {
      RCLCPP_WARN(this->get_logger(),
                  "invalid authoritative_default_motion_speed; using 0.5 m/s");
      authoritative_default_motion_speed_ = 0.5;
    }
    dynamic_decision_config_.enabled = this->declare_parameter(
        "dynamic_decision.enabled", false);
    dynamic_decision_config_.perception_topic = this->declare_parameter<std::string>(
        "dynamic_decision.topics.perception",
        "/perception/prediction/objects");
    dynamic_decision_config_.trajectory_topic = this->declare_parameter<std::string>(
        "dynamic_decision.topics.trajectory",
        "/local_planner/dynamic_decision_trajectory");
    dynamic_decision_config_.vehicle_state_timeout = this->declare_parameter(
        "dynamic_decision.input_timeout.vehicle_state", 0.2);
    dynamic_decision_config_.trajectory_timeout = this->declare_parameter(
        "dynamic_decision.input_timeout.trajectory", 0.5);
    dynamic_decision_config_.perception_timeout = this->declare_parameter(
        "dynamic_decision.input_timeout.perception", 0.5);

    // 显示参数独立。
    auto& visual = dynamic_visual_config_;
    visual.force_all_scenes = force_all_scenes_;
    visual.test_label = declare_parameter<std::string>(
        "dynamic_decision.visualization.test_label", "");
    visual.enabled = this->declare_parameter("dynamic_decision.visualization.enabled", false);
    visual.topic = this->declare_parameter<std::string>("dynamic_decision.visualization.topic", "/local_decision/dynamic_decision_markers");
    visual.publish_rate = this->declare_parameter("dynamic_decision.visualization.publish_rate", 5.0);
    visual.tf_time_tolerance = this->declare_parameter("dynamic_decision.visualization.tf_time_tolerance", 0.05);
    visual.marker_lifetime = this->declare_parameter("dynamic_decision.visualization.marker_lifetime", 0.6);
    visual.line_width = this->declare_parameter("dynamic_decision.visualization.line_width", 0.05);
    visual.text_height = this->declare_parameter("dynamic_decision.visualization.text_height", 0.25);
    visual.corridor_alpha = this->declare_parameter("dynamic_decision.visualization.corridor_alpha", 0.18);
    visual.max_objects = this->declare_parameter("dynamic_decision.visualization.max_objects", 200);
    visual.max_points_per_object = this->declare_parameter("dynamic_decision.visualization.max_points_per_object", 128);
    visual.max_path_points = this->declare_parameter("dynamic_decision.visualization.max_path_points", 1000);
    visual.max_total_vertices = this->declare_parameter("dynamic_decision.visualization.max_total_vertices", 120000);

    auto& dynamic_algorithm = dynamic_decision_config_.algorithm;
    dynamic_algorithm.decision.stillSpeed = this->declare_parameter(
        "dynamic_decision.algorithm.still_speed", 0.1);
    dynamic_algorithm.decision.sameDirAngleDeg = this->declare_parameter(
        "dynamic_decision.algorithm.same_direction_angle_deg", 26.6);
    dynamic_algorithm.decision.sameDirSpan = this->declare_parameter(
        "dynamic_decision.algorithm.same_direction_span", 2.0);
    dynamic_algorithm.decision.slowSpeed = this->declare_parameter(
        "dynamic_decision.algorithm.slow_speed", 0.5);
    dynamic_algorithm.decision.overtakeSpeedDiff = this->declare_parameter(
        "dynamic_decision.algorithm.overtake_speed_diff", 1.0);
    dynamic_algorithm.decision.overtakeMinGap = this->declare_parameter(
        "dynamic_decision.algorithm.overtake_min_gap", 3.0);
    dynamic_algorithm.decision.followRatio = this->declare_parameter(
        "dynamic_decision.algorithm.follow_ratio", 2.0);
    dynamic_algorithm.decision.followMin = this->declare_parameter(
        "dynamic_decision.algorithm.follow_min", 0.6);
    dynamic_algorithm.decision.followMax = this->declare_parameter(
        "dynamic_decision.algorithm.follow_max", 2.5);
    dynamic_algorithm.decision.rearMargin = this->declare_parameter(
        "dynamic_decision.algorithm.rear_margin", 2.0);
    dynamic_algorithm.decision.rearClosingSpeed = this->declare_parameter(
        "dynamic_decision.algorithm.rear_closing_speed", 1.0);
    dynamic_algorithm.decision.horizon = this->declare_parameter(
        "dynamic_decision.algorithm.horizon", 10.0);
    dynamic_algorithm.decision.timeStep = this->declare_parameter(
        "dynamic_decision.algorithm.time_step", 0.2);
    dynamic_algorithm.decision.stoppedLaunchSpeed = this->declare_parameter(
        "dynamic_decision.algorithm.stopped_launch_speed", 2.0);
    dynamic_algorithm.decision.stoppedLaunchAcceleration = this->declare_parameter(
        "dynamic_decision.algorithm.stopped_launch_acceleration", 1.0);
    dynamic_algorithm.decision.ignoreHistoricalConflict = this->declare_parameter(
        "dynamic_decision.algorithm.ignore_historical_conflict", true);
    dynamic_algorithm.decision.frontLength = this->declare_parameter(
        "dynamic_decision.algorithm.front_length", 20.0);
    dynamic_algorithm.decision.backLength = this->declare_parameter(
        "dynamic_decision.algorithm.back_length", 10.0);
    dynamic_algorithm.decision.maxTargetSpeed = this->declare_parameter(
        "dynamic_decision.algorithm.max_target_speed", 8.0);
    dynamic_algorithm.decision.projectionWindowSegments = this->declare_parameter(
        "dynamic_decision.algorithm.projection_window_segments", 40);
    dynamic_algorithm.prediction_dt = this->declare_parameter(
        "dynamic_decision.prediction.dt", 0.1);
    dynamic_algorithm.tail_fit_min_points = this->declare_parameter(
        "dynamic_decision.prediction.tail_fit_min_points", 3);
    dynamic_algorithm.tail_fit_window = this->declare_parameter(
        "dynamic_decision.prediction.tail_fit_window", 1.0);
    dynamic_algorithm.tail_fit_max_rmse = this->declare_parameter(
        "dynamic_decision.prediction.tail_fit_max_rmse", 0.5);
    dynamic_algorithm.tail_fit_min_direction_cos = this->declare_parameter(
        "dynamic_decision.prediction.tail_fit_min_direction_cos", 0.0);
    dynamic_algorithm.prediction_max_jump = this->declare_parameter(
        "dynamic_decision.prediction.max_jump", 2.0);
    dynamic_algorithm.prediction_jump_speed_scale = this->declare_parameter(
        "dynamic_decision.prediction.jump_speed_scale", 1.5);
    dynamic_algorithm.static_overtake_min_gap = this->declare_parameter(
        "dynamic_decision.static_overtake_min_gap", 3.0);

    require_road_width_ = this->declare_parameter("require.road_width", false);
    require_map_elements_ = this->declare_parameter("require.map_elements", false);
    require_environment_ = this->declare_parameter("require.environment", false);
    require_obstacle_map_ = this->declare_parameter("require.obstacle_map", false);
    require_obstacles_ = this->declare_parameter("require.obstacles", false);

    this->declare_parameter("scene_recognizer.narrow_width_margin",
        scene_config_.narrow_width_margin);
    this->declare_parameter("scene_recognizer.following_distance_threshold",
        scene_config_.following_distance_threshold);
    this->declare_parameter("scene_recognizer.following_desired_distance",
        scene_config_.following_desired_distance);
    this->declare_parameter("scene_recognizer.obstacle_block_distance",
        scene_config_.obstacle_block_distance);
    this->declare_parameter("scene_recognizer.intersection_trigger_distance",
        scene_config_.intersection_trigger_distance);
    this->declare_parameter("scene_recognizer.lane_change.min_lateral_space",
        scene_config_.lane_change.min_lateral_space);
    this->declare_parameter("scene_recognizer.lane_change.min_front_gap",
        scene_config_.lane_change.min_front_gap);
    this->declare_parameter("scene_recognizer.lane_change.min_rear_gap",
        scene_config_.lane_change.min_rear_gap);
    this->declare_parameter("scene_recognizer.lane_change.lane_change_trigger_distance",
        scene_config_.lane_change.lane_change_trigger_distance);

    this->declare_parameter("behavior_selector.cruise_speed",
        behavior_config_.cruise_speed);
    this->declare_parameter("behavior_selector.narrow_passage_speed",
        behavior_config_.narrow_passage_speed);
    this->declare_parameter("behavior_selector.following_min_speed",
        behavior_config_.following_min_speed);
    this->declare_parameter("behavior_selector.intersection_speed",
        behavior_config_.intersection_speed);
    this->declare_parameter("behavior_selector.avoidance_speed",
        behavior_config_.avoidance_speed);
    this->declare_parameter("behavior_selector.enable_behavior_debounce",
        behavior_config_.enable_behavior_debounce);
    this->declare_parameter("behavior_selector.behavior_hold_frames",
        behavior_config_.behavior_hold_frames);
    this->declare_parameter("behavior_selector.debounce_bypass_priority",
        behavior_config_.debounce_bypass_priority);

    this->declare_parameter("obstacle_decider.static_safe_distance",
        obstacle_config_.static_safe_distance);
    this->declare_parameter("obstacle_decider.dynamic_safe_distance",
        obstacle_config_.dynamic_safe_distance);
    this->declare_parameter("obstacle_decider.ignore_distance",
        obstacle_config_.ignore_distance);

    this->declare_parameter("obstacle_analyzer.analysis_distance",
        obstacle_analyzer_config_.analysis_distance);
    this->declare_parameter("obstacle_analyzer.reference_block_lateral_threshold",
        obstacle_analyzer_config_.reference_block_lateral_threshold);
    this->declare_parameter("obstacle_analyzer.side_occupancy_lateral_threshold",
        obstacle_analyzer_config_.side_occupancy_lateral_threshold);
    this->declare_parameter("obstacle_analyzer.high_risk_distance",
        obstacle_analyzer_config_.high_risk_distance);
    this->declare_parameter("obstacle_analyzer.medium_risk_distance",
        obstacle_analyzer_config_.medium_risk_distance);
    this->declare_parameter("obstacle_analyzer.high_risk_ttc",
        obstacle_analyzer_config_.high_risk_ttc);
    this->declare_parameter("obstacle_analyzer.medium_risk_ttc",
        obstacle_analyzer_config_.medium_risk_ttc);

    this->declare_parameter("narrow_passage.lookahead_distance",
        narrow_config_.lookahead_distance);
    this->declare_parameter("narrow_passage.slice_resolution",
        narrow_config_.slice_resolution);
    this->declare_parameter("narrow_passage.lateral_search_range",
        narrow_config_.lateral_search_range);
    this->declare_parameter("narrow_passage.lateral_safety_buffer",
        narrow_config_.lateral_safety_buffer);
    this->declare_parameter("narrow_passage.obstacle_buffer",
        narrow_config_.obstacle_buffer);
    this->declare_parameter("narrow_passage.narrow_margin",
        narrow_config_.narrow_margin);
    this->declare_parameter("narrow_passage.min_narrow_length",
        narrow_config_.min_narrow_length);
    this->declare_parameter("narrow_passage.short_segment_classification_length",
        narrow_config_.short_segment_classification_length);
    this->declare_parameter("narrow_passage.gap_merge_threshold",
        narrow_config_.gap_merge_threshold);
    this->declare_parameter("narrow_passage.occupancy_threshold",
        narrow_config_.occupancy_threshold);
    this->declare_parameter("narrow_passage.enter_confirm_frames",
        narrow_config_.enter_confirm_frames);
    this->declare_parameter("narrow_passage.enter_max_missing_frames",
        narrow_config_.enter_max_missing_frames);
    this->declare_parameter("narrow_passage.exit_confirm_frames",
        narrow_config_.exit_confirm_frames);
    this->declare_parameter("narrow_passage.max_map_points",
        narrow_config_.max_map_points);
    this->declare_parameter("narrow_passage.enable_sparse_gap_bridge",
        narrow_config_.enable_sparse_gap_bridge);
    this->declare_parameter("narrow_passage.slice_aggregation_enabled",
        narrow_config_.slice_aggregation_enabled);
    this->declare_parameter("narrow_passage.bridge_max_longitudinal_gap",
        narrow_config_.bridge_max_longitudinal_gap);
    this->declare_parameter("narrow_passage.bridge_max_lateral_jump",
        narrow_config_.bridge_max_lateral_jump);
    this->declare_parameter("narrow_passage.bridge_side_deadband",
        narrow_config_.bridge_side_deadband);
    this->declare_parameter("narrow_passage.bridge_max_heading_error",
        narrow_config_.bridge_max_heading_error);
    this->declare_parameter("narrow_passage.bridge_min_support_points",
        narrow_config_.bridge_min_support_points);
    this->declare_parameter("narrow_passage.bridge_max_virtual_ratio",
        narrow_config_.bridge_max_virtual_ratio);
    this->declare_parameter("narrow_passage.slice_min_support_points",
        narrow_config_.slice_min_support_points);
    this->declare_parameter("narrow_passage.slice_face_outlier_rejection",
        narrow_config_.slice_face_outlier_rejection);
    this->declare_parameter("narrow_passage.enable_obstacle_list_cross_check",
        narrow_config_.enable_obstacle_list_cross_check);
    this->declare_parameter("narrow_passage.obstacle_cross_check_distance",
        narrow_config_.obstacle_cross_check_distance);
    this->declare_parameter("narrow_passage.enable_ego_footprint_filter",
        narrow_config_.enable_ego_footprint_filter);
    this->declare_parameter("narrow_passage.ego_footprint_margin",
        narrow_config_.ego_footprint_margin);
    this->declare_parameter("narrow_passage.enable_road_boundary_filter",
        narrow_config_.enable_road_boundary_filter);
    this->declare_parameter("narrow_passage.road_boundary_margin",
        narrow_config_.road_boundary_margin);
    this->declare_parameter("narrow_passage.enable_near_field_uncorroborated_filter",
        narrow_config_.enable_near_field_uncorroborated_filter);
    this->declare_parameter("narrow_passage.near_field_exclusion_distance",
        narrow_config_.near_field_exclusion_distance);
    this->declare_parameter("narrow_passage.near_field_corroborate_distance",
        narrow_config_.near_field_corroborate_distance);
    this->declare_parameter("narrow_passage.narrow_free_threshold_ratio",
        narrow_config_.narrow_free_threshold_ratio);
    this->declare_parameter("narrow_passage.boundary_hold_frames",
        narrow_config_.boundary_hold_frames);
    this->declare_parameter("narrow_passage.kinematic_fail_confirm_frames",
        narrow_config_.kinematic_fail_confirm_frames);
    this->declare_parameter("narrow_passage.kinematic_recover_confirm_frames",
        narrow_config_.kinematic_recover_confirm_frames);
    this->declare_parameter("narrow_passage.kinematic_immediate_fail_ratio",
        narrow_config_.kinematic_immediate_fail_ratio);
    // 段聚合分位数 / 时序 EMA 平滑（修复 §1）
    this->declare_parameter("narrow_passage.segment_width_percentile",
        narrow_config_.segment_width_percentile);
    this->declare_parameter("narrow_passage.segment_width_ema_alpha",
        narrow_config_.segment_width_ema_alpha);
    // 段检测阈值滞回（修复 §2）
    this->declare_parameter("narrow_passage.narrow_exit_hysteresis_ratio",
        narrow_config_.narrow_exit_hysteresis_ratio);
    // 曲率判定滞回 / 平滑（修复 §3）
    this->declare_parameter("narrow_passage.curvature_ema_alpha",
        narrow_config_.curvature_ema_alpha);
    this->declare_parameter("narrow_passage.curvature_recover_ratio",
        narrow_config_.curvature_recover_ratio);
    // 中心线稳定性与历史保持（修复 §5-§8）
    this->declare_parameter("narrow_passage.centerline_return_length",
        narrow_config_.centerline_return_length);
    this->declare_parameter("narrow_passage.centerline_history_keep_threshold",
        narrow_config_.centerline_history_keep_threshold);
    this->declare_parameter("narrow_passage.centerline_history_blend_alpha",
        narrow_config_.centerline_history_blend_alpha);
    this->declare_parameter("narrow_passage.centerline_collision_margin",
        narrow_config_.centerline_collision_margin);
    this->declare_parameter("narrow_passage.centerline_history_max_hold_frames",
        narrow_config_.centerline_history_max_hold_frames);
    // 中心线形状修正：入口对准 / 内部居中 / 出口保持（修复 §9-§11）
    this->declare_parameter("narrow_passage.centerline_exit_hold_length",
        narrow_config_.centerline_exit_hold_length);
    this->declare_parameter("narrow_passage.centerline_hold_corridor_center",
        narrow_config_.centerline_hold_corridor_center);
    this->declare_parameter("narrow_passage.narrow_approach_distance",
        narrow_config_.narrow_approach_distance);
    this->declare_parameter("narrow_passage.entry_alignment_distance",
        narrow_config_.entry_alignment_distance);
    this->declare_parameter("narrow_passage.entry_center_hold_distance",
        narrow_config_.entry_center_hold_distance);
    this->declare_parameter("narrow_passage.entry_center_ema_alpha",
        narrow_config_.entry_center_ema_alpha);
    this->declare_parameter("narrow_passage.entry_confirm_frames", narrow_config_.entry_confirm_frames);
    this->declare_parameter("narrow_passage.entry_min_connection_length", narrow_config_.entry_min_connection_length);
    this->declare_parameter("narrow_passage.entry_degenerate_connection_length", narrow_config_.entry_degenerate_connection_length);
    this->declare_parameter("narrow_passage.trusted_road_boundary_ids", narrow_config_.trusted_road_boundary_ids);
    this->declare_parameter("narrow_passage.entry_candidate_max_drift", narrow_config_.entry_candidate_max_drift);
    this->declare_parameter("narrow_passage.entry_pair_max_s_gap", narrow_config_.entry_pair_max_s_gap);

    this->declare_parameter("scene_fusion.lane_change_priority",
        scene_fusion_config_.lane_change_priority);
    this->declare_parameter("scene_fusion.yield_priority",
        scene_fusion_config_.yield_priority);
    this->declare_parameter("scene_fusion.emergency_stop_priority",
        scene_fusion_config_.emergency_stop_priority);

    this->declare_parameter("constraint_builder.default_max_speed",
        constraint_config_.default_max_speed);
    this->declare_parameter("constraint_builder.default_max_acc",
        constraint_config_.default_max_acc);
    this->declare_parameter("constraint_builder.default_max_dec",
        constraint_config_.default_max_dec);
    this->declare_parameter("constraint_builder.default_max_jerk",
        constraint_config_.default_max_jerk);
    this->declare_parameter("constraint_builder.default_max_curvature",
        constraint_config_.default_max_curvature);
    this->declare_parameter("constraint_builder.static_safety_buffer",
        constraint_config_.static_safety_buffer);
    this->declare_parameter("constraint_builder.dynamic_safety_buffer",
        constraint_config_.dynamic_safety_buffer);
    this->declare_parameter("constraint_builder.low_visibility_speed_ratio",
        constraint_config_.low_visibility_speed_ratio);
    this->declare_parameter("constraint_builder.slippery_speed_ratio",
        constraint_config_.slippery_speed_ratio);
    this->declare_parameter("constraint_builder.severe_weather_speed_ratio",
        constraint_config_.severe_weather_speed_ratio);
    this->declare_parameter("constraint_builder.environment_safety_buffer_scale",
        constraint_config_.environment_safety_buffer_scale);

    this->declare_parameter("failure_monitor.continuous_failure_count_threshold",
        failure_config_.continuous_failure_count_threshold);
    this->declare_parameter("failure_monitor.failure_duration_threshold",
        failure_config_.failure_duration_threshold);

    // Read back all declared parameters into member variables.
    this->get_parameter("scene_recognizer.narrow_width_margin", scene_config_.narrow_width_margin);
    this->get_parameter("scene_recognizer.following_distance_threshold", scene_config_.following_distance_threshold);
    this->get_parameter("scene_recognizer.following_desired_distance", scene_config_.following_desired_distance);
    this->get_parameter("scene_recognizer.obstacle_block_distance", scene_config_.obstacle_block_distance);
    this->get_parameter("scene_recognizer.intersection_trigger_distance", scene_config_.intersection_trigger_distance);
    this->get_parameter("scene_recognizer.lane_change.min_lateral_space", scene_config_.lane_change.min_lateral_space);
    this->get_parameter("scene_recognizer.lane_change.min_front_gap", scene_config_.lane_change.min_front_gap);
    this->get_parameter("scene_recognizer.lane_change.min_rear_gap", scene_config_.lane_change.min_rear_gap);
    this->get_parameter("scene_recognizer.lane_change.lane_change_trigger_distance", scene_config_.lane_change.lane_change_trigger_distance);

    this->get_parameter("behavior_selector.cruise_speed", behavior_config_.cruise_speed);
    this->get_parameter("behavior_selector.narrow_passage_speed", behavior_config_.narrow_passage_speed);
    this->get_parameter("behavior_selector.following_min_speed", behavior_config_.following_min_speed);
    this->get_parameter("behavior_selector.intersection_speed", behavior_config_.intersection_speed);
    this->get_parameter("behavior_selector.avoidance_speed", behavior_config_.avoidance_speed);
    this->get_parameter("behavior_selector.enable_behavior_debounce", behavior_config_.enable_behavior_debounce);
    this->get_parameter("behavior_selector.behavior_hold_frames", behavior_config_.behavior_hold_frames);
    this->get_parameter("behavior_selector.debounce_bypass_priority", behavior_config_.debounce_bypass_priority);

    this->get_parameter("obstacle_decider.static_safe_distance", obstacle_config_.static_safe_distance);
    this->get_parameter("obstacle_decider.dynamic_safe_distance", obstacle_config_.dynamic_safe_distance);
    this->get_parameter("obstacle_decider.ignore_distance", obstacle_config_.ignore_distance);

    this->get_parameter("obstacle_analyzer.analysis_distance", obstacle_analyzer_config_.analysis_distance);
    this->get_parameter("obstacle_analyzer.reference_block_lateral_threshold", obstacle_analyzer_config_.reference_block_lateral_threshold);
    this->get_parameter("obstacle_analyzer.side_occupancy_lateral_threshold", obstacle_analyzer_config_.side_occupancy_lateral_threshold);
    this->get_parameter("obstacle_analyzer.high_risk_distance", obstacle_analyzer_config_.high_risk_distance);
    this->get_parameter("obstacle_analyzer.medium_risk_distance", obstacle_analyzer_config_.medium_risk_distance);
    this->get_parameter("obstacle_analyzer.high_risk_ttc", obstacle_analyzer_config_.high_risk_ttc);
    this->get_parameter("obstacle_analyzer.medium_risk_ttc", obstacle_analyzer_config_.medium_risk_ttc);

    this->get_parameter("narrow_passage.lookahead_distance", narrow_config_.lookahead_distance);
    this->get_parameter("narrow_passage.slice_resolution", narrow_config_.slice_resolution);
    this->get_parameter("narrow_passage.lateral_search_range", narrow_config_.lateral_search_range);
    this->get_parameter("narrow_passage.lateral_safety_buffer", narrow_config_.lateral_safety_buffer);
    this->get_parameter("narrow_passage.obstacle_buffer", narrow_config_.obstacle_buffer);
    this->get_parameter("narrow_passage.narrow_margin", narrow_config_.narrow_margin);
    this->get_parameter("narrow_passage.min_narrow_length", narrow_config_.min_narrow_length);
    this->get_parameter("narrow_passage.short_segment_classification_length", narrow_config_.short_segment_classification_length);
    this->get_parameter("narrow_passage.gap_merge_threshold", narrow_config_.gap_merge_threshold);
    this->get_parameter("narrow_passage.occupancy_threshold", narrow_config_.occupancy_threshold);
    this->get_parameter("narrow_passage.enter_confirm_frames", narrow_config_.enter_confirm_frames);
    this->get_parameter("narrow_passage.enter_max_missing_frames", narrow_config_.enter_max_missing_frames);
    this->get_parameter("narrow_passage.exit_confirm_frames", narrow_config_.exit_confirm_frames);
    this->get_parameter("narrow_passage.max_map_points", narrow_config_.max_map_points);
    this->get_parameter("narrow_passage.enable_sparse_gap_bridge", narrow_config_.enable_sparse_gap_bridge);
    this->get_parameter("narrow_passage.slice_aggregation_enabled", narrow_config_.slice_aggregation_enabled);
    this->get_parameter("narrow_passage.bridge_max_longitudinal_gap", narrow_config_.bridge_max_longitudinal_gap);
    this->get_parameter("narrow_passage.bridge_max_lateral_jump", narrow_config_.bridge_max_lateral_jump);
    this->get_parameter("narrow_passage.bridge_side_deadband", narrow_config_.bridge_side_deadband);
    this->get_parameter("narrow_passage.bridge_max_heading_error", narrow_config_.bridge_max_heading_error);
    this->get_parameter("narrow_passage.bridge_min_support_points", narrow_config_.bridge_min_support_points);
    this->get_parameter("narrow_passage.bridge_max_virtual_ratio", narrow_config_.bridge_max_virtual_ratio);
    this->get_parameter("narrow_passage.slice_min_support_points", narrow_config_.slice_min_support_points);
    this->get_parameter("narrow_passage.slice_face_outlier_rejection", narrow_config_.slice_face_outlier_rejection);
    this->get_parameter("narrow_passage.enable_obstacle_list_cross_check", narrow_config_.enable_obstacle_list_cross_check);
    this->get_parameter("narrow_passage.obstacle_cross_check_distance", narrow_config_.obstacle_cross_check_distance);
    this->get_parameter("narrow_passage.enable_ego_footprint_filter", narrow_config_.enable_ego_footprint_filter);
    this->get_parameter("narrow_passage.ego_footprint_margin", narrow_config_.ego_footprint_margin);
    this->get_parameter("narrow_passage.enable_road_boundary_filter", narrow_config_.enable_road_boundary_filter);
    this->get_parameter("narrow_passage.road_boundary_margin", narrow_config_.road_boundary_margin);
    this->get_parameter("narrow_passage.enable_near_field_uncorroborated_filter", narrow_config_.enable_near_field_uncorroborated_filter);
    this->get_parameter("narrow_passage.near_field_exclusion_distance", narrow_config_.near_field_exclusion_distance);
    this->get_parameter("narrow_passage.near_field_corroborate_distance", narrow_config_.near_field_corroborate_distance);
    this->get_parameter("narrow_passage.narrow_free_threshold_ratio", narrow_config_.narrow_free_threshold_ratio);
    this->get_parameter("narrow_passage.boundary_hold_frames", narrow_config_.boundary_hold_frames);
    this->get_parameter("narrow_passage.kinematic_fail_confirm_frames", narrow_config_.kinematic_fail_confirm_frames);
    this->get_parameter("narrow_passage.kinematic_recover_confirm_frames", narrow_config_.kinematic_recover_confirm_frames);
    this->get_parameter("narrow_passage.kinematic_immediate_fail_ratio", narrow_config_.kinematic_immediate_fail_ratio);
    // 段聚合分位数 / 时序 EMA 平滑（修复 §1）
    this->get_parameter("narrow_passage.segment_width_percentile", narrow_config_.segment_width_percentile);
    this->get_parameter("narrow_passage.segment_width_ema_alpha", narrow_config_.segment_width_ema_alpha);
    // 段检测阈值滞回（修复 §2）
    this->get_parameter("narrow_passage.narrow_exit_hysteresis_ratio", narrow_config_.narrow_exit_hysteresis_ratio);
    // 曲率判定滞回 / 平滑（修复 §3）
    this->get_parameter("narrow_passage.curvature_ema_alpha", narrow_config_.curvature_ema_alpha);
    this->get_parameter("narrow_passage.curvature_recover_ratio", narrow_config_.curvature_recover_ratio);
    // 中心线稳定性与历史保持（修复 §5-§8）
    this->get_parameter("narrow_passage.centerline_return_length", narrow_config_.centerline_return_length);
    this->get_parameter("narrow_passage.centerline_history_keep_threshold", narrow_config_.centerline_history_keep_threshold);
    this->get_parameter("narrow_passage.centerline_history_blend_alpha", narrow_config_.centerline_history_blend_alpha);
    this->get_parameter("narrow_passage.centerline_collision_margin", narrow_config_.centerline_collision_margin);
    this->get_parameter("narrow_passage.centerline_history_max_hold_frames", narrow_config_.centerline_history_max_hold_frames);
    // 中心线形状修正：入口对准 / 内部居中 / 出口保持（修复 §9-§11）
    this->get_parameter("narrow_passage.centerline_exit_hold_length", narrow_config_.centerline_exit_hold_length);
    this->get_parameter("narrow_passage.centerline_hold_corridor_center", narrow_config_.centerline_hold_corridor_center);
    this->get_parameter("narrow_passage.narrow_approach_distance", narrow_config_.narrow_approach_distance);
    this->get_parameter("narrow_passage.entry_alignment_distance", narrow_config_.entry_alignment_distance);
    this->get_parameter("narrow_passage.entry_center_hold_distance", narrow_config_.entry_center_hold_distance);
    this->get_parameter("narrow_passage.entry_center_ema_alpha", narrow_config_.entry_center_ema_alpha);
    this->get_parameter("narrow_passage.entry_confirm_frames", narrow_config_.entry_confirm_frames);
    this->get_parameter("narrow_passage.entry_min_connection_length", narrow_config_.entry_min_connection_length);
    this->get_parameter("narrow_passage.entry_degenerate_connection_length", narrow_config_.entry_degenerate_connection_length);
    this->get_parameter("narrow_passage.trusted_road_boundary_ids", narrow_config_.trusted_road_boundary_ids);
    this->get_parameter("narrow_passage.entry_candidate_max_drift", narrow_config_.entry_candidate_max_drift);
    this->get_parameter("narrow_passage.entry_pair_max_s_gap", narrow_config_.entry_pair_max_s_gap);

    this->get_parameter("scene_fusion.lane_change_priority", scene_fusion_config_.lane_change_priority);
    this->get_parameter("scene_fusion.yield_priority", scene_fusion_config_.yield_priority);
    this->get_parameter("scene_fusion.emergency_stop_priority", scene_fusion_config_.emergency_stop_priority);

    this->get_parameter("constraint_builder.default_max_speed", constraint_config_.default_max_speed);
    this->get_parameter("constraint_builder.default_max_acc", constraint_config_.default_max_acc);
    this->get_parameter("constraint_builder.default_max_dec", constraint_config_.default_max_dec);
    this->get_parameter("constraint_builder.default_max_jerk", constraint_config_.default_max_jerk);
    this->get_parameter("constraint_builder.default_max_curvature", constraint_config_.default_max_curvature);
    this->get_parameter("constraint_builder.static_safety_buffer", constraint_config_.static_safety_buffer);
    this->get_parameter("constraint_builder.dynamic_safety_buffer", constraint_config_.dynamic_safety_buffer);
    this->get_parameter("constraint_builder.low_visibility_speed_ratio", constraint_config_.low_visibility_speed_ratio);
    this->get_parameter("constraint_builder.slippery_speed_ratio", constraint_config_.slippery_speed_ratio);
    this->get_parameter("constraint_builder.severe_weather_speed_ratio", constraint_config_.severe_weather_speed_ratio);
    this->get_parameter("constraint_builder.environment_safety_buffer_scale", constraint_config_.environment_safety_buffer_scale);

    this->get_parameter("failure_monitor.continuous_failure_count_threshold", failure_config_.continuous_failure_count_threshold);
    this->get_parameter("failure_monitor.failure_duration_threshold", failure_config_.failure_duration_threshold);
  }

  void InitEngine() {
    LocalDecisionEngineConfig engine_config;
    engine_config.force_all_scenes = force_all_scenes_;
    engine_config.authoritative_obstacle_behavior =
        authoritative_obstacle_behavior_;
    engine_config.dynamic_stop_release_confirm_cycles =
        dynamic_stop_release_confirm_cycles_;
    engine_config.authoritative_default_motion_speed =
        authoritative_default_motion_speed_;
    engine_config.look_forward_distance = look_forward_distance_;
    engine_config.look_backward_distance = look_backward_distance_;

    engine_ = std::make_unique<LocalDecisionEngine>(
        engine_config,
        std::make_unique<NearestPointRouteMatcher>(),
        std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config_),
        std::make_unique<SliceBasedNarrowPassageDetector>(narrow_config_),
        std::make_unique<RuleBasedSceneRecognizer>(scene_config_),
        std::make_unique<RuleBasedBehaviorSelector>(behavior_config_),
        std::make_unique<RuleBasedObstacleDecider>(obstacle_config_),
        std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config_),
        std::make_unique<DefaultConstraintBuilder>(constraint_config_),
        std::make_unique<FailureMonitor>(failure_config_));
  }

  void InitDynamicDecisionAdapter() {
    map_scene_topic_ = declare_parameter<std::string>(
        "dynamic_decision.topics.map_scene", "/local_planner/planning_input");
    map_scene_timeout_ = declare_parameter("dynamic_decision.input_timeout.map_scene", 0.5);
    if (!std::isfinite(map_scene_timeout_) || map_scene_timeout_ <= 0.0)
      throw std::invalid_argument("dynamic_decision.input_timeout.map_scene must be positive");
    // 构造保存算法及显示配置的ROS适配器。
    dynamic_decision_adapter_ = std::make_unique<DynamicDecisionRosAdapter>(
        *this, dynamic_decision_config_, dynamic_visual_config_, decision_rate_);
    if (dynamic_decision_config_.enabled) {
      if (!dynamic_decision_adapter_->InitializeInputs())
        throw std::runtime_error("dynamic decision inputs initialization failed");
      engine_->SetDynamicEvaluator([this](std::uint64_t sequence,
          dynamic_decision::DynamicDecisionOutput* output, std::string* error) {
        BehaviorDecision candidate;
        return dynamic_decision_adapter_->Run(sequence, BehaviorDecision{},
                                              &candidate, output, error);
      });
      map_scene_sub_ = create_subscription<ld_decider_msgs::msg::PlanningInput>(
          map_scene_topic_, rclcpp::QoS(1),
          [this](ld_decider_msgs::msg::PlanningInput::ConstSharedPtr msg) {
            std::lock_guard<std::mutex> lock(mutex_);
            map_scene_narrow_ = msg->is_narrow_channel;
            // Also honor an explicit scene tag in nav_limit when supplied.
            for (const auto& kv : msg->nav_limit.other)
              if (kv.key == "scene" && kv.value == "narrow") map_scene_narrow_ = true;
            map_scene_received_at_ = now();
            map_scene_stamp_ = rclcpp::Time(msg->header.stamp, get_clock()->get_clock_type());
            has_map_scene_ = true;
          });
    }
  }

  void InitRos() {
    const auto qos10 = rclcpp::QoS(10);
    const auto qos5 = rclcpp::QoS(5);
    const auto qos2 = rclcpp::QoS(2);
    const auto qos1 = rclcpp::QoS(1);

    vehicle_state_sub_ = this->create_subscription<VehicleStateMsg>(
        vehicle_state_topic_, qos10,
        std::bind(&LocalDecisionNode::OnVehicleState, this, std::placeholders::_1));
    global_path_sub_ = this->create_subscription<GlobalPathMsg>(
        global_path_topic_, qos1,
        std::bind(&LocalDecisionNode::OnGlobalPath, this, std::placeholders::_1));
    road_width_sub_ = this->create_subscription<RoadWidthContextMsg>(
        road_width_topic_, qos5,
        std::bind(&LocalDecisionNode::OnRoadWidthContext, this, std::placeholders::_1));
    map_element_sub_ = this->create_subscription<MapElementContextMsg>(
        map_element_topic_, qos2,
        std::bind(&LocalDecisionNode::OnMapElementContext, this, std::placeholders::_1));
    environment_sub_ = this->create_subscription<EnvironmentContextMsg>(
        environment_topic_, qos5,
        std::bind(&LocalDecisionNode::OnEnvironmentContext, this, std::placeholders::_1));
    obstacle_map_sub_ = this->create_subscription<ObstacleMapContextMsg>(
        obstacle_map_topic_, qos2,
        std::bind(&LocalDecisionNode::OnObstacleMapContext, this, std::placeholders::_1));
    obstacle_sub_ = this->create_subscription<ObstacleInfoArrayMsg>(
        obstacles_topic_, qos5,
        std::bind(&LocalDecisionNode::OnObstacles, this, std::placeholders::_1));
    planner_status_sub_ = this->create_subscription<LocalPlannerStatusMsg>(
        planner_status_topic_, qos10,
        std::bind(&LocalDecisionNode::OnLocalPlannerStatus, this, std::placeholders::_1));

    decision_frame_pub_ = this->create_publisher<LocalDecisionFrameMsg>(
        decision_frame_topic_, qos10);
    scene_status_pub_ = this->create_publisher<LocalSceneStatusMsg>(
        scene_status_topic_, qos10);
    debug_output_pub_ = this->create_publisher<LocalDecisionDebugOutputMsg>(
        debug_output_topic_, qos10);
    narrow_passage_marker_pub_ =
        this->create_publisher<visualization_msgs::msg::MarkerArray>(
            narrow_passage_marker_topic_, qos10);

    const auto period = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / decision_rate_));
    timer_ = this->create_wall_timer(
        period,
        std::bind(&LocalDecisionNode::OnTimer, this));

    RCLCPP_INFO_STREAM(
        this->get_logger(),
        "local_decision_node ready: rate=" << decision_rate_
        << " Hz, decision=" << decision_frame_topic_
        << ", debug=" << debug_output_topic_
        << ", markers=" << narrow_passage_marker_topic_);
    LOG(INFO) << "[LocalDecisionNode] Initialized: rate=" << decision_rate_
              << "Hz, look_forward=" << look_forward_distance_
              << "m, look_backward=" << look_backward_distance_ << "m";
  }

  void OnTimer() {
    std::unique_lock<std::mutex> processing_lock(
        processing_mutex_, std::try_to_lock);
    if (!processing_lock.owns_lock()) {
      RCLCPP_WARN_THROTTLE(
          this->get_logger(), *this->get_clock(), 1000,
          "Previous LocalDecision cycle is still running.");
      LOG(WARNING) << "[OnTimer] Previous cycle still running, skip";
      return;
    }

    et7_diagnostics::Work work(
        module_diagnostics_, "local_decision", "INPUT_ASSEMBLY", 2.0);
    const auto cycle_start = std::chrono::steady_clock::now();
    DynamicDecisionCycleResult dynamic_cycle;
    const DynamicDecisionCycleResult* prepared = nullptr;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      if (has_vehicle_state_) {
        dynamic_decision_adapter_->UpdateVehicleState(
            latest_vehicle_state_, vehicle_state_received_at_);
      }
    }
    if (force_all_scenes_) {
      dynamic_cycle = engine_->EvaluateDynamicForCycle();
      prepared = &dynamic_cycle;
    }
    DecisionInput input;
    std::string input_error;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      if (!BuildDecisionInput(&input, &input_error)) {
        RCLCPP_WARN_THROTTLE(
            this->get_logger(), *this->get_clock(), 1000,
            "LocalDecision input is not ready: %s", input_error.c_str());
      }
    }
    if (!input_error.empty()) {
      LOG(WARNING) << "[OnTimer] Input not ready: " << input_error
                   << ", has_vehicle=" << has_vehicle_state_
                   << ", has_path=" << has_global_path_
                   << ", has_obstacles=" << has_obstacles_
                   << ", has_obstacle_map=" << has_obstacle_map_context_
                   << ", has_planner_status=" << has_planner_status_;
      PublishInputFailure(input_error, prepared);
      work.observe([&] {
        work.complete("DEGRADED", "INPUT_WAIT", "LOCAL_DECISION", "INPUT_UNAVAILABLE",
                      input_error, {{"decision_valid", "false"}}, true, "ld_input");
      });
      return;
    }

    work.observe([&] {
      work.condition("ld_input", true, "LOCAL_DECISION", "INPUT_UNAVAILABLE", "");
      work.phase("DECISION", 2.0);
    });

    LOG(INFO) << "[OnTimer] Input ready: vehicle_speed="
              << input.vehicle_state.velocity
              << ", path_length=" << input.global_path.total_length
              << ", remaining=" << input.global_path.remaining_length
              << ", obstacles=" << input.obstacles.size()
              << ", has_road_width=" << input.road_width_context.road_width_valid
              << ", has_env=" << input.environment_context.environment_valid
              << ", has_obstacle_map=" << input.obstacle_map_context.obstacle_map_valid
              << ", planner_status=" << static_cast<int>(input.planner_status.planner_status);

    DecisionContext context;
    const double current_time = this->now().seconds();

    const auto start = cycle_start;
    const bool ok = engine_->ProcessToContext(input, current_time, &context, prepared);
    const auto end = std::chrono::steady_clock::now();

    if (!ok) {
      LOG(WARNING) << "[OnTimer] LocalDecisionEngine process failed";
      RCLCPP_WARN_THROTTLE(
          this->get_logger(), *this->get_clock(), 1000,
          "LocalDecisionEngine process failed.");
      if (!prepared) {
        dynamic_cycle.called = context.dynamic_decision_called;
        dynamic_cycle.sequence = context.dynamic_decision_sequence;
        dynamic_cycle.output = context.dynamic_output;
        dynamic_cycle.status = context.dynamic_decision_status;
      }
      PublishInputFailure("local decision engine process failed", &dynamic_cycle);
      work.observe([&] {
        work.complete("FAULT", "ENGINE_FAILED", "LOCAL_DECISION", "ENGINE_FAILED",
                      "original engine returned false", {{"decision_valid", "false"}},
                      true, "ld_engine");
      });
      return;
    }

    const double latency_ms =
        std::chrono::duration<double, std::milli>(end - start).count();
    context.decision_latency_ms = latency_ms;

    LOG(INFO) << "[OnTimer] === Decision Result ==="
              << ", scene=" << static_cast<int>(context.scene_recognition.primary_scene)
              << ", behavior=" << static_cast<int>(context.behavior_decision.behavior_type)
              << ", planner_mode=" << static_cast<int>(context.behavior_decision.planner_mode)
              << ", speed=" << context.behavior_decision.target_speed
              << ", need_stop=" << context.behavior_decision.need_stop
              << ", latency=" << latency_ms << "ms"
              << ", confidence=" << context.decision_confidence
              << ", reason=\"" << context.decision_reason << "\"";
    LOG(INFO) << "[OnTimer] Constraint: max_speed=" << context.planner_constraint.max_speed
              << ", max_acc=" << context.planner_constraint.max_acceleration
              << ", lat_left=" << context.planner_constraint.lateral_bound_left
              << ", lat_right=" << context.planner_constraint.lateral_bound_right
              << ", reverse=" << context.planner_constraint.allow_reverse;
    LOG(INFO) << "[OnTimer] Failure: planner_failed=" << context.scene_status.local_planner_failed
              << ", recovery=" << context.scene_status.recovery_required
              << ", failure_count=" << context.scene_status.failure_count
              << ", failure_code=" << static_cast<int>(context.scene_status.failure_code);

    const DecisionOutput output = engine_->BuildOutput(context);
    dynamic_decision_adapter_->PublishVisualization(context.behavior_decision);
    const auto debug_output = engine_->BuildDebugOutput(context);

    work.observe([&] { work.phase("PUBLISH", 2.0); });
    PublishOutput(output, debug_output);
    PublishNarrowPassageMarkers(debug_output.narrow_passage_info);
    work.observe([&] {
      work.condition("ld_planner", !context.scene_status.local_planner_failed,
                     "LOCAL_DECISION", "PLANNER_FAILURE", context.decision_reason);
      work.complete(context.scene_status.local_planner_failed ? "DEGRADED" : "OK",
                    "OUTPUT_PUBLISHED", "", "", "",
                    {{"behavior", std::to_string(static_cast<int>(context.behavior_decision.behavior_type))},
                     {"need_stop", context.behavior_decision.need_stop ? "true" : "false"},
                     {"decision_valid", context.behavior_decision.decision_valid ? "true" : "false"},
                     {"dynamic_called", context.dynamic_decision_called ? "true" : "false"},
                     {"dynamic_status", context.dynamic_decision_status},
                     {"reason", context.decision_reason}}, true, "ld_engine");
    });
  }

  bool IsFresh(
      const rclcpp::Time& received_at,
      double timeout,
      const rclcpp::Time& now) const {
    if (received_at == rclcpp::Time(0, 0, this->get_clock()->get_clock_type())) {
      return false;
    }
    const double age = (now - received_at).seconds();
    return age >= 0.0 && (timeout <= 0.0 || age <= timeout);
  }

  bool BuildDecisionInput(
      DecisionInput* input,
      std::string* error) const {
    if (error != nullptr) {
      error->clear();
    }
    if (input == nullptr) {
      if (error != nullptr) {
        *error = "null output";
      }
      return false;
    }

    const rclcpp::Time now = this->now();
    if (!has_vehicle_state_ ||
        !IsFresh(vehicle_state_received_at_, vehicle_state_timeout_, now)) {
      if (error != nullptr) {
        *error = "vehicle_state missing or stale";
      }
      return false;
    }
    if (!has_global_path_ ||
        !IsFresh(global_path_received_at_, global_path_timeout_, now)) {
      if (error != nullptr) {
        *error = "global_path missing or stale";
      }
      return false;
    }

    input->vehicle_state = latest_vehicle_state_;
    input->map_scene_narrow = map_scene_narrow_;
    input->map_scene_valid = has_map_scene_ &&
        IsFresh(map_scene_received_at_, map_scene_timeout_, now) &&
        IsFresh(map_scene_stamp_, map_scene_timeout_, now);
    input->global_path = latest_global_path_;

    const bool road_width_fresh =
        has_road_width_context_ &&
        IsFresh(road_width_received_at_, road_width_timeout_, now);
    if (require_road_width_ && !road_width_fresh) {
      if (error != nullptr) {
        *error = "required road_width missing or stale";
      }
      return false;
    }
    if (road_width_fresh) {
      input->road_width_context = latest_road_width_context_;
    }

    const bool map_element_fresh =
        has_map_element_context_ &&
        IsFresh(map_element_received_at_, map_element_timeout_, now);
    if (require_map_elements_ && !map_element_fresh) {
      if (error != nullptr) {
        *error = "required map_elements missing or stale";
      }
      return false;
    }
    if (map_element_fresh) {
      input->map_element_context = latest_map_element_context_;
    }

    const bool environment_fresh =
        has_environment_context_ &&
        IsFresh(environment_received_at_, environment_timeout_, now);
    if (require_environment_ && !environment_fresh) {
      if (error != nullptr) {
        *error = "required environment missing or stale";
      }
      return false;
    }
    if (environment_fresh) {
      input->environment_context = latest_environment_context_;
    }

    const bool obstacle_map_fresh =
        has_obstacle_map_context_ &&
        IsFresh(obstacle_map_received_at_, obstacle_map_timeout_, now);
    if (require_obstacle_map_ && !obstacle_map_fresh) {
      if (error != nullptr) {
        *error = "required obstacle_map missing or stale";
      }
      return false;
    }
    if (obstacle_map_fresh) {
      input->obstacle_map_context = latest_obstacle_map_context_;
    }

    const bool obstacles_fresh =
        has_obstacles_ &&
        IsFresh(obstacles_received_at_, obstacles_timeout_, now);
    if (require_obstacles_ && !obstacles_fresh) {
      if (error != nullptr) {
        *error = "required obstacles missing or stale";
      }
      return false;
    }
    if (obstacles_fresh) {
      input->obstacles = latest_obstacles_;
    }

    if (has_planner_status_ &&
        IsFresh(planner_status_received_at_, planner_status_timeout_, now)) {
      input->planner_status = latest_planner_status_;
    }

    return true;
  }

  void PublishOutput(
      const DecisionOutput& output,
      const LocalDecisionDebugOutput& debug_output) {
    decision_frame_pub_->publish(ConvertToRos(output.decision_frame));
    scene_status_pub_->publish(ConvertToRos(output.scene_status));
    debug_output_pub_->publish(ConvertToRos(debug_output));
  }

  // 发布窄通道中心线轨迹和入口中点的 RViz Marker。
  // 中心线为 LINE_STRIP（青色），入口中点为 SPHERE（黄色）。
  void PublishNarrowPassageMarkers(const NarrowPassageInfo& info) {
    visualization_msgs::msg::MarkerArray marker_array;
    const builtin_interfaces::msg::Time stamp = this->now();

    // Clear the old path even when the new frame contains only attributes.
    {
      visualization_msgs::msg::Marker del;
      del.header.frame_id = "map";
      del.header.stamp = stamp;
      del.action = visualization_msgs::msg::Marker::DELETEALL;
      marker_array.markers.push_back(del);
    }
    if (!info.is_narrow_passage) {
      narrow_passage_marker_pub_->publish(marker_array);
      return;
    }

    // Marker 1: 窄通道中心线轨迹（LINE_STRIP，青色）。
    if (info.entry_path_ready && !info.generated_centerline.empty()) {
      visualization_msgs::msg::Marker centerline_marker;
      centerline_marker.header.frame_id = "map";
      centerline_marker.header.stamp = stamp;
      centerline_marker.ns = "narrow_passage";
      centerline_marker.id = 0;
      centerline_marker.type = visualization_msgs::msg::Marker::LINE_STRIP;
      centerline_marker.action = visualization_msgs::msg::Marker::ADD;
      centerline_marker.pose.orientation.w = 1.0;
      centerline_marker.scale.x = 0.10;  // 线宽
      centerline_marker.color.r = 0.0f;
      centerline_marker.color.g = 0.9f;
      centerline_marker.color.b = 1.0f;
      centerline_marker.color.a = 0.95f;

      for (const auto& point : info.generated_centerline) {
        geometry_msgs::msg::Point p;
        p.x = point.x;
        p.y = point.y;
        p.z = 0.05;
        centerline_marker.points.push_back(p);
      }
      marker_array.markers.push_back(centerline_marker);

      // Keep the complete reference (id=0) and expose its three parts with
      // separate names/colors. Repeat the seam point to avoid visual gaps.
      const char* names[] = {"narrow_entry_connection", "narrow_channel_interior",
                             "narrow_exit_reference"};
      visualization_msgs::msg::Marker parts[3];
      for (int i = 0; i < 3; ++i) {
        parts[i] = centerline_marker;
        parts[i].ns = names[i];
        parts[i].id = i + 3;
        parts[i].points.clear();
        parts[i].scale.x = 0.12;
        parts[i].color.r = i == 2 ? 1.0f : 0.1f;
        parts[i].color.g = i == 1 ? 1.0f : 0.4f;
        parts[i].color.b = i == 0 ? 1.0f : 0.1f;
      }
      int previous_part = -1;
      geometry_msgs::msg::Point previous_point;
      for (const auto& point : info.generated_centerline) {
        const int part = point.s <= info.entry_s + 1e-6 ? 0 :
                         point.s <= info.narrow_end_s + 1e-6 ? 1 : 2;
        geometry_msgs::msg::Point p;
        p.x = point.x; p.y = point.y; p.z = 0.06;
        if (previous_part >= 0 && part != previous_part)
          parts[part].points.push_back(previous_point);
        parts[part].points.push_back(p);
        previous_part = part;
        previous_point = p;
      }
      for (const auto& part : parts)
        if (part.points.size() >= 2) marker_array.markers.push_back(part);
    }

    // Marker 2: 窄通道入口中点（SPHERE，黄色）。
    // The observed candidate is visible before a connection is published.
    if (info.entry_center_valid) {
      PathPoint entry_point;
      entry_point.x = info.entry_center_x;
      entry_point.y = info.entry_center_y;
      visualization_msgs::msg::Marker entry_marker;
      entry_marker.header.frame_id = "map";
      entry_marker.header.stamp = stamp;
      entry_marker.ns = "narrow_passage";
      entry_marker.id = 1;
      entry_marker.type = visualization_msgs::msg::Marker::SPHERE;
      entry_marker.action = visualization_msgs::msg::Marker::ADD;
      entry_marker.pose.position.x = entry_point.x;
      entry_marker.pose.position.y = entry_point.y;
      entry_marker.pose.position.z = 0.15;
      entry_marker.pose.orientation.w = 1.0;
      entry_marker.scale.x = 0.5;
      entry_marker.scale.y = 0.5;
      entry_marker.scale.z = 0.5;
      entry_marker.color.r = 1.0f;
      entry_marker.color.g = 0.85f;
      entry_marker.color.b = 0.0f;
      entry_marker.color.a = 1.0f;
      marker_array.markers.push_back(entry_marker);

      // Marker 3: 入口中点文字标签（TEXT_VIEW_FACING）。
      visualization_msgs::msg::Marker label_marker;
      label_marker.header.frame_id = "map";
      label_marker.header.stamp = stamp;
      label_marker.ns = "narrow_passage";
      label_marker.id = 2;
      label_marker.type = visualization_msgs::msg::Marker::TEXT_VIEW_FACING;
      label_marker.action = visualization_msgs::msg::Marker::ADD;
      label_marker.pose.position.x = entry_point.x;
      label_marker.pose.position.y = entry_point.y;
      label_marker.pose.position.z = 0.8;
      label_marker.pose.orientation.w = 1.0;
      label_marker.scale.z = 0.5;
      label_marker.color.r = 1.0f;
      label_marker.color.g = 1.0f;
      label_marker.color.b = 1.0f;
      label_marker.color.a = 1.0f;
      label_marker.text = "NarrowEntry\nw=" +
          std::to_string(info.available_width).substr(0, 4) + "m\n" +
          (info.entry_path_ready ? "PATH_READY" : "ATTRIBUTES_ONLY");
      marker_array.markers.push_back(label_marker);
    }

    narrow_passage_marker_pub_->publish(marker_array);
  }

  void PublishInputFailure(const std::string& reason,
      const DynamicDecisionCycleResult* cycle = nullptr) {
    const double now = this->now().seconds();

    LocalDecisionFrameMsg frame;
    frame.header.seq = ++input_failure_sequence_;
    frame.header.timestamp = now;
    frame.header.frame_id = "map";
    frame.header.source = "local_decision_node";
    frame.behavior_decision.behavior_type =
        static_cast<int32_t>(BehaviorType::BEHAVIOR_STOP_WAIT);
    frame.behavior_decision.planner_mode =
        static_cast<int32_t>(PlannerMode::PLANNER_MODE_STOP);
    frame.behavior_decision.need_stop = true;
    frame.behavior_decision.target_speed = 0.0;
    frame.behavior_decision.target_acceleration = 0.0;
    frame.planner_constraint.max_speed = 0.0;
    frame.planner_constraint.min_speed = 0.0;
    frame.planner_constraint.allow_reverse = false;

    BehaviorDecision final_behavior;
    final_behavior.behavior_type = BehaviorType::BEHAVIOR_STOP_WAIT;
    final_behavior.planner_mode = PlannerMode::PLANNER_MODE_STOP;
    final_behavior.need_stop = true;
    final_behavior.decision_reason = "INPUT_NOT_READY: " + reason;
    if (cycle) {
      final_behavior.decision_sequence = cycle->sequence;
      final_behavior.source_trajectory_stamp_ns = cycle->output.source_trajectory_stamp_ns;
      final_behavior.decision_reason += "; " + DescribeDynamicCycle(*cycle);
      LOG(INFO) << "[动态绕障] [最终融合] force_all_scenes=" << force_all_scenes_
                << ' ' << DescribeDynamicCycle(*cycle)
                << " final_action=3 final_stop=1 final_reason=" << reason;
    }
    // A failed baseline is never advertised as an executable dynamic decision.
    frame.behavior_decision.decision_valid = false;
    frame.behavior_decision.decision_sequence = final_behavior.decision_sequence;
    frame.behavior_decision.source_trajectory_stamp_ns = final_behavior.source_trajectory_stamp_ns;
    frame.behavior_decision.decision_reason = final_behavior.decision_reason;
    dynamic_decision_adapter_->PublishVisualization(final_behavior);

    LocalSceneStatusMsg scene;
    scene.header = frame.header;
    scene.current_scene =
        static_cast<int32_t>(SceneType::SCENE_BLOCKED);
    scene.current_behavior =
        static_cast<int32_t>(BehaviorType::BEHAVIOR_STOP_WAIT);
    scene.path_match_valid = false;
    scene.local_planner_failed = true;
    scene.failure_code =
        static_cast<int32_t>(FailureCode::FAIL_TIMEOUT);
    scene.recovery_required = true;

    LocalDecisionDebugOutputMsg debug;
    debug.header = frame.header;
    debug.behavior_decision = frame.behavior_decision;
    debug.planner_constraint = frame.planner_constraint;
    debug.scene_status = scene;
    debug.decision_reason = final_behavior.decision_reason;
    debug.decision_confidence = 0.0;

    decision_frame_pub_->publish(frame);
    scene_status_pub_->publish(scene);
    debug_output_pub_->publish(debug);
    // RViz must not retain a previously ready path after input timeout.
    PublishNarrowPassageMarkers(NarrowPassageInfo());
  }

  void OnLocalPlannerStatus(const LocalPlannerStatusMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }

    std::lock_guard<std::mutex> lock(mutex_);
    latest_planner_status_ = ConvertFromRos(*msg);
    has_planner_status_ = true;
    planner_status_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnLocalPlannerStatus: status="
              << static_cast<int>(latest_planner_status_.planner_status)
              << ", failed=" << (latest_planner_status_.planner_status == PlannerStatus::PLANNER_FAILED)
              << ", ref_blocked=" << latest_planner_status_.reference_line_blocked;
  }

  void OnVehicleState(const VehicleStateMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_vehicle_state_ = ConvertFromRos(*msg);
    has_vehicle_state_ = true;
    vehicle_state_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnVehicleState: x=" << latest_vehicle_state_.x
              << ", y=" << latest_vehicle_state_.y
              << ", yaw=" << latest_vehicle_state_.yaw
              << ", speed=" << latest_vehicle_state_.velocity;
  }

  void OnGlobalPath(const GlobalPathMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_global_path_ = ConvertFromRos(*msg);
    has_global_path_ = true;
    global_path_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnGlobalPath: points="
              << latest_global_path_.global_path_points.size()
              << ", total_length=" << latest_global_path_.total_length
              << ", remaining=" << latest_global_path_.remaining_length
              << ", valid=" << latest_global_path_.path_valid;
  }

  void OnRoadWidthContext(const RoadWidthContextMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_road_width_context_ = ConvertFromRos(*msg);
    has_road_width_context_ = true;
    road_width_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnRoadWidth: valid="
              << latest_road_width_context_.road_width_valid
              << ", left=" << latest_road_width_context_.left_available_width
              << ", right=" << latest_road_width_context_.right_available_width;
  }

  void OnMapElementContext(const MapElementContextMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_map_element_context_ = ConvertFromRos(*msg);
    has_map_element_context_ = true;
    map_element_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnMapElement: intersections="
              << latest_map_element_context_.intersections.size();
  }

  void OnEnvironmentContext(const EnvironmentContextMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_environment_context_ = ConvertFromRos(*msg);
    has_environment_context_ = true;
    environment_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnEnvironment: valid="
              << latest_environment_context_.environment_valid
              << ", weather=" << static_cast<int>(latest_environment_context_.weather_type)
              << ", visibility=" << latest_environment_context_.visibility_distance
              << ", slippery=" << latest_environment_context_.slippery_road
              << ", severe=" << latest_environment_context_.severe_weather;
  }

  void OnObstacleMapContext(const ObstacleMapContextMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_obstacle_map_context_ = ConvertFromRos(*msg);
    has_obstacle_map_context_ = true;
    obstacle_map_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnObstacleMap: valid="
              << latest_obstacle_map_context_.obstacle_map_valid
              << ", regions=" << latest_obstacle_map_context_.occupied_regions.size()
              << ", cells=" << latest_obstacle_map_context_.occupied_cells.size()
              << ", resolution=" << latest_obstacle_map_context_.resolution;
  }

  void OnObstacles(const ObstacleInfoArrayMsg::ConstSharedPtr msg) {
    if (!msg) {
      return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    latest_obstacles_ = ConvertFromRos(*msg);
    has_obstacles_ = true;
    obstacles_received_at_ = this->now();
    LOG(INFO) << "[Callback] OnObstacles: count=" << latest_obstacles_.size();
    for (const auto& obs : latest_obstacles_) {
      LOG(INFO) << "[Callback]   obstacle id=" << obs.obstacle_id
                << ", pos=(" << obs.obstacle_pose.x << "," << obs.obstacle_pose.y << ")"
                << ", vel=" << obs.obstacle_velocity
                << ", static=" << obs.is_static
                << ", dynamic=" << obs.is_dynamic;
    }
  }
 private:
  rclcpp::TimerBase::SharedPtr timer_;
  rclcpp::Publisher<LocalDecisionFrameMsg>::SharedPtr decision_frame_pub_;
  rclcpp::Publisher<LocalSceneStatusMsg>::SharedPtr scene_status_pub_;
  rclcpp::Publisher<LocalDecisionDebugOutputMsg>::SharedPtr debug_output_pub_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr
      narrow_passage_marker_pub_;
  rclcpp::Subscription<VehicleStateMsg>::SharedPtr vehicle_state_sub_;
  rclcpp::Subscription<GlobalPathMsg>::SharedPtr global_path_sub_;
  rclcpp::Subscription<RoadWidthContextMsg>::SharedPtr road_width_sub_;
  rclcpp::Subscription<MapElementContextMsg>::SharedPtr map_element_sub_;
  rclcpp::Subscription<EnvironmentContextMsg>::SharedPtr environment_sub_;
  rclcpp::Subscription<ObstacleMapContextMsg>::SharedPtr obstacle_map_sub_;
  rclcpp::Subscription<ObstacleInfoArrayMsg>::SharedPtr obstacle_sub_;
  rclcpp::Subscription<LocalPlannerStatusMsg>::SharedPtr planner_status_sub_;

  std::unique_ptr<LocalDecisionEngine> engine_;
  DynamicDecisionVisualizationConfig dynamic_visual_config_;
  std::unique_ptr<DynamicDecisionRosAdapter> dynamic_decision_adapter_;

  std::shared_ptr<et7_diagnostics::Source> module_diagnostics_;
  mutable std::mutex mutex_;
  std::mutex processing_mutex_;

  rclcpp::Subscription<ld_decider_msgs::msg::PlanningInput>::SharedPtr map_scene_sub_;
  std::string map_scene_topic_;
  double map_scene_timeout_ = 0.5;
  bool has_map_scene_ = false, map_scene_narrow_ = false;
  rclcpp::Time map_scene_received_at_{0, 0, RCL_ROS_TIME};
  rclcpp::Time map_scene_stamp_{0, 0, RCL_ROS_TIME};
  VehicleState latest_vehicle_state_;
  GlobalPath latest_global_path_;
  RoadWidthContext latest_road_width_context_;
  MapElementContext latest_map_element_context_;
  ObstacleMapContext latest_obstacle_map_context_;
  EnvironmentContext latest_environment_context_;
  std::vector<ObstacleInfo> latest_obstacles_;
  LocalPlannerStatus latest_planner_status_;

  bool has_vehicle_state_ = false;
  bool has_global_path_ = false;
  bool has_road_width_context_ = false;
  bool has_map_element_context_ = false;
  bool has_obstacle_map_context_ = false;
  bool has_environment_context_ = false;
  bool has_obstacles_ = false;
  bool has_planner_status_ = false;

  rclcpp::Time vehicle_state_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time global_path_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time road_width_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time map_element_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time environment_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time obstacle_map_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time obstacles_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);
  rclcpp::Time planner_status_received_at_ = rclcpp::Time(0, 0, RCL_CLOCK_UNINITIALIZED);

  double decision_rate_ = 10.0;
  double look_forward_distance_ = 20.0;
  double look_backward_distance_ = 3.0;
  double vehicle_state_timeout_ = 0.2;
  double global_path_timeout_ = 0.0;
  double road_width_timeout_ = 1.0;
  double map_element_timeout_ = 0.0;
  double environment_timeout_ = 2.0;
  double obstacle_map_timeout_ = 0.5;
  double obstacles_timeout_ = 0.5;
  double planner_status_timeout_ = 0.5;

  bool require_road_width_ = false;
  bool require_map_elements_ = false;
  bool require_environment_ = false;
  bool require_obstacle_map_ = false;
  bool require_obstacles_ = false;

  std::string vehicle_state_topic_;
  std::string global_path_topic_;
  std::string road_width_topic_;
  std::string map_element_topic_;
  std::string environment_topic_;
  std::string obstacle_map_topic_;
  std::string obstacles_topic_;
  std::string planner_status_topic_;
  std::string decision_frame_topic_;
  std::string scene_status_topic_;
  std::string debug_output_topic_;
  std::string narrow_passage_marker_topic_;
  uint64_t input_failure_sequence_ = 0;

  SceneRecognizerConfig scene_config_;
  NarrowPassageDetectorConfig narrow_config_;
  BehaviorSelectorConfig behavior_config_;
  ObstacleAnalyzerConfig obstacle_analyzer_config_;
  ObstacleDeciderConfig obstacle_config_;
  SceneFusionPolicyConfig scene_fusion_config_;
  ConstraintBuilderConfig constraint_config_;
  bool force_all_scenes_ = false;
  bool authoritative_obstacle_behavior_ = true;
  int dynamic_stop_release_confirm_cycles_ = 3;
  double authoritative_default_motion_speed_ = 0.5;
  DynamicDecisionInterfaceConfig dynamic_decision_config_;
  FailureMonitorConfig failure_config_;
};

}  // namespace local_decision

void SignalHandle(const char* data, int size) {
  if (data == nullptr) {
    LOG(ERROR) << "SignalHandle: data is null";
    return;
  }
  if (size <= 0) {
    LOG(ERROR) << "SignalHandle: invalid size";
    return;
  }
  if (data[size - 1] != '\0') {
    LOG(ERROR) << "SignalHandle: data not null-terminated";
    return;
  }
  try {
    std::string str(data, size);
    LOG(INFO) << str.c_str();
  } catch (const std::exception& e) {
    LOG(ERROR) << "SignalHandle error: " << e.what();
  }
}

// Parse --glog_dir from command line before ROS2 init (similar to move_base nh.param pattern).
std::string ParseGlogDir(int argc, char** argv,
                         const std::string& default_dir) {
  for (int i = 1; i < argc; ++i) {
    const std::string arg(argv[i]);
    const std::string prefix = "--glog_dir:=";
    if (arg.rfind(prefix, 0) == 0) {
      return arg.substr(prefix.size());
    }
    // Also support ROS2 remapping style: glog_dir:=xxx
    const std::string ros_prefix = "glog_dir:=";
    if (arg.rfind(ros_prefix, 0) == 0) {
      return arg.substr(ros_prefix.size());
    }
  }
  return default_dir;
}

// 获取当前日期字符串 YYYYMMDD（与 move_base 保持一致）。
std::string GetCurrentDateStr() {
  std::time_t now = std::time(nullptr);
  std::tm tm_buf;
  localtime_r(&now, &tm_buf);
  char buf[16];
  std::snprintf(buf, sizeof(buf), "%04d%02d%02d",
                tm_buf.tm_year + 1900, tm_buf.tm_mon + 1, tm_buf.tm_mday);
  return std::string(buf);
}

// 递归创建目录（等效 mkdir -p）。
bool EnsureDirectoryExists(const std::string& path) {
  if (path.empty()) return false;
  struct stat st{};
  if (stat(path.c_str(), &st) == 0 && S_ISDIR(st.st_mode)) {
    return true;
  }
  // 递归创建父目录。
  const auto pos = path.find_last_of('/');
  if (pos != std::string::npos && pos > 0) {
    EnsureDirectoryExists(path.substr(0, pos));
  }
  return mkdir(path.c_str(), 0755) == 0 || errno == EEXIST;
}

int main(int argc, char** argv) {
  // 按规范构建日志目录：/opt/leador/logs/YYYYMMDD/local_decision/
  // 参考 move_base 的日志目录构建模式。
  const std::string base_log_dir = "/opt/leador/logs";
  const std::string date_str = GetCurrentDateStr();
  const std::string log_dir = base_log_dir + "/" + date_str + "/local_decision";
  const std::string log_file_path = log_dir + "/local_decision_";

  // 也支持通过命令行参数覆盖日志目录。
  // 空字符串表示使用默认的日期目录结构。
  const std::string override_dir = ParseGlogDir(argc, argv, "");
  const std::string glog_dir = override_dir.empty() ? log_file_path : override_dir;
  const auto log_parent = glog_dir.find_last_of('/');
  if (log_parent != std::string::npos) EnsureDirectoryExists(glog_dir.substr(0, log_parent));

  google::InitGoogleLogging("LOCAL_DECISION");
  google::SetLogDestination(google::GLOG_INFO, glog_dir.c_str());
  FLAGS_logbufsecs = 0;  // 解决glog日志输出缓冲问题，使得日志实时输出
  FLAGS_max_log_size = 10;
  FLAGS_stop_logging_if_full_disk = true;
  google::InstallFailureSignalHandler();
  google::InstallFailureWriter(&SignalHandle);
  LOG(INFO) << "[main] glog initialized for LOCAL_DECISION"
            << ", log_dir=\"" << glog_dir << "\""
            << ", date=" << date_str
            << ", pid=" << getpid();

  rclcpp::init(argc, argv);

  auto node = std::make_shared<local_decision::LocalDecisionNode>();

  LOG(INFO) << "[main] LocalDecisionNode created, starting spin";
  rclcpp::executors::MultiThreadedExecutor executor(rclcpp::ExecutorOptions(), 3);
  executor.add_node(node);
  executor.spin();

  LOG(INFO) << "[main] Shutting down local_decision node";
  rclcpp::shutdown();
  return 0;
}
