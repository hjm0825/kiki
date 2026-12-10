#include <gtest/gtest.h>

#include <algorithm>

#include "local_decision/behavior_selector.hpp"
#include "local_decision/constraint_builder.hpp"
#include "local_decision/failure_monitor.hpp"
#include "local_decision/local_decision_engine.hpp"
#include "local_decision/narrow_passage_detector.hpp"
#include "local_decision/obstacle_analyzer.hpp"
#include "local_decision/obstacle_decider.hpp"
#include "local_decision/route_matcher.hpp"
#include "local_decision/scene_fusion_policy.hpp"
#include "local_decision/scene_recognizer.hpp"

namespace local_decision {

TEST(LocalDecisionEngineTest, ProcessCruiseScene) {
  LocalDecisionEngineConfig engine_config;
  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  LocalDecisionEngine engine(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.vehicle_width = 1.2;

  input.global_path.global_path_id = "path_001";
  input.global_path.task_id = "task_001";
  input.global_path.mission_id = "mission_001";
  input.global_path.path_valid = true;

  for (int i = 0; i < 50; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(p);
  }

  input.road_width_context.road_width_valid = true;
  input.road_width_context.available_drivable_width = 4.0;
  input.road_width_context.left_available_width = 2.0;
  input.road_width_context.right_available_width = 2.0;

  DecisionOutput output;
  EXPECT_TRUE(engine.Process(input, 1.0, &output));

  EXPECT_EQ(
      output.decision_frame.scene_recognition.primary_scene,
      SceneType::SCENE_NORMAL_CRUISE);
  EXPECT_EQ(
      output.decision_frame.behavior_decision.behavior_type,
      BehaviorType::BEHAVIOR_KEEP_LANE);
  EXPECT_EQ(
      output.decision_frame.behavior_decision.planner_mode,
      PlannerMode::PLANNER_MODE_CRUISE);
  EXPECT_NEAR(
      output.decision_frame.behavior_decision.target_speed,
      behavior_config.cruise_speed,
      1e-6);
  EXPECT_NEAR(
      output.decision_frame.planner_constraint.max_speed,
      constraint_config.default_max_speed,
      1e-6);
}

TEST(LocalDecisionEngineTest, UsesObstacleMapForNarrowPassageRecognition) {
  LocalDecisionEngineConfig engine_config;
  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  LocalDecisionEngine engine(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.vehicle_width = 2.4;

  input.global_path.global_path_id = "path_001";
  input.global_path.path_valid = true;
  for (int i = 0; i < 50; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(p);
  }

  input.road_width_context.road_width_valid = true;
  input.road_width_context.available_drivable_width = 6.0;
  input.road_width_context.left_available_width = 3.0;
  input.road_width_context.right_available_width = 3.0;

  input.obstacle_map_context.obstacle_map_valid = true;
  // 左右两侧各铺一排连续占用栅格（l=±1.3），形成一段有长度的窄通道（对应 TC-04/05）。
  for (double x = 5.0; x <= 8.0 + 1e-6; x += 0.5) {
    ObstacleMapCell left_cell;
    left_cell.x = x;
    left_cell.y = 1.3;
    left_cell.has_world_position = true;
    left_cell.occupied = true;
    left_cell.occupancy_probability = 1.0;
    input.obstacle_map_context.occupied_cells.push_back(left_cell);

    ObstacleMapCell right_cell;
    right_cell.x = x;
    right_cell.y = -1.3;
    right_cell.has_world_position = true;
    right_cell.occupied = true;
    right_cell.occupancy_probability = 1.0;
    input.obstacle_map_context.occupied_cells.push_back(right_cell);
  }

  // 时间滤波默认需要连续 5 帧确认，因此连续调用多帧后窄通道才被确认。
  DecisionContext context;
  for (int i = 0; i < 5; ++i) {
    EXPECT_TRUE(engine.ProcessToContext(input, 1.0 + i, &context));
  }

  EXPECT_TRUE(context.obstacle_analysis.obstacle_risks.empty());
  EXPECT_FALSE(context.obstacle_analysis.reference_line_blocked);

  // 窄通道识别结果来自 SliceBasedNarrowPassageDetector：
  // 可通行宽度 ≈ 左右 clearance(各 1.3) - 障碍膨胀(各 0.2) = 2.2，不可通行（<所需 3.0）。
  EXPECT_TRUE(context.narrow_passage_info.is_narrow_passage);
  EXPECT_FALSE(context.narrow_passage_info.passable);
  EXPECT_NEAR(context.narrow_passage_info.available_width, 2.2, 1e-6);
  EXPECT_GE(context.narrow_passage_info.narrow_length, 1.0);
  EXPECT_EQ(
      context.narrow_passage_info.narrow_reason,
      NarrowReason::CONTINUOUS_OBSTACLE_NARROW);

  EXPECT_EQ(
      context.scene_recognition.primary_scene,
      SceneType::SCENE_NARROW_PASSAGE);
  EXPECT_EQ(
      context.scene_recognition.narrow_passage_info.narrow_passage_id,
      "obstacle_map_narrow_passage");
  EXPECT_EQ(
      context.behavior_decision.behavior_type,
      BehaviorType::BEHAVIOR_STOP_WAIT);
  EXPECT_EQ(
      context.behavior_decision.planner_mode,
      PlannerMode::PLANNER_MODE_STOP);
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_NEAR(context.behavior_decision.target_speed, 0.0, 1e-6);
  EXPECT_NEAR(context.planner_constraint.max_speed, 0.0, 1e-6);
}

TEST(LocalDecisionEngineTest, DoesNotUseObstacleMapAsObstacleAvoidanceInputYet) {
  LocalDecisionEngineConfig engine_config;
  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  LocalDecisionEngine engine(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.vehicle_width = 2.4;

  input.global_path.global_path_id = "path_001";
  input.global_path.path_valid = true;
  for (int i = 0; i < 50; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(p);
  }

  input.road_width_context.road_width_valid = true;
  input.road_width_context.available_drivable_width = 6.0;
  input.road_width_context.left_available_width = 3.0;
  input.road_width_context.right_available_width = 3.0;

  input.obstacle_map_context.obstacle_map_valid = true;
  ObstacleMapCell center_cell;
  center_cell.x = 6.0;
  center_cell.y = 0.0;
  center_cell.has_world_position = true;
  center_cell.occupied = true;
  center_cell.occupancy_probability = 1.0;
  input.obstacle_map_context.occupied_cells.push_back(center_cell);

  DecisionContext context;
  EXPECT_TRUE(engine.ProcessToContext(input, 1.0, &context));

  EXPECT_FALSE(context.obstacle_analysis.reference_line_blocked);
  EXPECT_FALSE(context.obstacle_analysis.has_blocking_obstacle);
  EXPECT_TRUE(context.obstacle_analysis.obstacle_risks.empty());
  EXPECT_TRUE(context.obstacle_decision_list.decisions.empty());
  EXPECT_EQ(
      context.scene_recognition.primary_scene,
      SceneType::SCENE_NORMAL_CRUISE);
  EXPECT_EQ(
      context.behavior_decision.behavior_type,
      BehaviorType::BEHAVIOR_KEEP_LANE);
}

TEST(LocalDecisionEngineTest, ProducesObstacleDecisionForBlockingObstacle) {
  LocalDecisionEngineConfig engine_config;
  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  LocalDecisionEngine engine(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.vehicle_width = 1.2;

  input.global_path.global_path_id = "path_001";
  input.global_path.path_valid = true;
  for (int i = 0; i < 50; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(p);
  }

  input.road_width_context.road_width_valid = true;
  input.road_width_context.left_available_width = 2.0;
  input.road_width_context.right_available_width = 0.2;

  ObstacleInfo obstacle;
  obstacle.obstacle_id = "obs_001";
  obstacle.obstacle_pose.x = 5.0;
  obstacle.obstacle_pose.y = 0.0;
  obstacle.is_static = true;
  input.obstacles.push_back(obstacle);

  DecisionContext context;
  EXPECT_TRUE(engine.ProcessToContext(input, 1.0, &context));

  EXPECT_EQ(
      context.scene_recognition.primary_scene,
      SceneType::SCENE_OBSTACLE_AVOIDANCE);
  ASSERT_EQ(context.obstacle_decision_list.decisions.size(), 1u);
  EXPECT_EQ(
      context.obstacle_decision_list.decisions.front().pass_side,
      PassSide::PASS_LEFT);
}

TEST(LocalDecisionEngineTest, KeepsSecondaryScenesForFusion) {
  SceneRecognizerConfig scene_config;
  RuleBasedSceneRecognizer recognizer(scene_config);

  VehicleState vehicle_state;
  vehicle_state.vehicle_width = 1.2;

  LocalRouteContext route_context;
  route_context.path_match_valid = true;
  route_context.matched_s = 10.0;
  route_context.local_reference_points.push_back(PathPoint());

  RoadWidthContext road_width_context;
  road_width_context.road_width_valid = true;
  road_width_context.available_drivable_width = 1.0;
  road_width_context.left_available_width = 2.0;

  MapElementContext map_element_context;
  IntersectionElement intersection;
  intersection.junction_id = "junction_001";
  intersection.start_s_on_global_path = 20.0;
  intersection.end_s_on_global_path = 30.0;
  map_element_context.intersections.push_back(intersection);

  ObstacleInfo obstacle;
  obstacle.obstacle_id = "obs_001";
  obstacle.obstacle_pose.x = 0.0;
  obstacle.obstacle_pose.y = 0.0;
  obstacle.is_static = true;

  // 窄通道识别已外置到 detector，这里直接构造一个已识别的窄通道结果传入。
  NarrowPassageInfo narrow_info;
  narrow_info.is_narrow_passage = true;

  const auto scene = recognizer.Recognize(
      vehicle_state,
      route_context,
      road_width_context,
      map_element_context,
      EnvironmentContext(),
      ObstacleAnalysis(),
      narrow_info,
      {obstacle});

  EXPECT_EQ(scene.primary_scene, SceneType::SCENE_FIXED_INTERSECTION);
  ASSERT_FALSE(scene.secondary_scenes.empty());
  EXPECT_NE(
      std::find(
          scene.secondary_scenes.begin(),
          scene.secondary_scenes.end(),
          SceneType::SCENE_NARROW_PASSAGE),
      scene.secondary_scenes.end());
}

TEST(LocalDecisionEngineTest, AppliesEnvironmentRiskAdjustment) {
  LocalDecisionEngineConfig engine_config;
  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  LocalDecisionEngine engine(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.vehicle_width = 1.2;

  input.global_path.global_path_id = "path_001";
  input.global_path.path_valid = true;
  for (int i = 0; i < 50; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(p);
  }

  input.road_width_context.road_width_valid = true;
  input.road_width_context.available_drivable_width = 4.0;
  input.road_width_context.left_available_width = 2.0;
  input.road_width_context.right_available_width = 2.0;

  input.environment_context.environment_valid = true;
  input.environment_context.weather_type = WeatherType::WEATHER_FOG;
  input.environment_context.visibility_distance = 30.0;

  DecisionContext context;
  EXPECT_TRUE(engine.ProcessToContext(input, 1.0, &context));

  EXPECT_TRUE(context.scene_recognition.environment_risk_info.low_visibility);
  EXPECT_LT(context.behavior_decision.target_speed, behavior_config.cruise_speed);
  EXPECT_FALSE(context.behavior_decision.allow_lane_change);
  EXPECT_LT(context.planner_constraint.max_speed, constraint_config.default_max_speed);
}

TEST(LocalDecisionEngineTest, SortsObstacleRiskByPathProjection) {
  ObstacleAnalyzerConfig analyzer_config;
  RuleBasedObstacleAnalyzer analyzer(analyzer_config);

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.velocity = 1.0;

  LocalRouteContext route_context;
  route_context.path_match_valid = true;
  route_context.matched_s = 0.0;
  for (int i = 0; i < 30; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    route_context.local_reference_points.push_back(p);
  }

  ObstacleInfo far_obstacle;
  far_obstacle.obstacle_id = "far";
  far_obstacle.obstacle_pose.x = 15.0;
  far_obstacle.obstacle_pose.y = 0.0;
  far_obstacle.is_static = true;

  ObstacleInfo near_obstacle;
  near_obstacle.obstacle_id = "near";
  near_obstacle.obstacle_pose.x = 4.0;
  near_obstacle.obstacle_pose.y = 0.0;
  near_obstacle.is_static = true;

  input.obstacles.push_back(far_obstacle);
  input.obstacles.push_back(near_obstacle);

  const auto analysis = analyzer.Analyze(input, route_context);

  ASSERT_FALSE(analysis.obstacle_risks.empty());
  EXPECT_EQ(analysis.obstacle_risks.front().obstacle_id, "near");
  EXPECT_TRUE(analysis.reference_line_blocked);
}

TEST(LocalDecisionEngineTest, FusesSafeLaneChangeFromObstacleScene) {
  LocalDecisionEngineConfig engine_config;
  SceneRecognizerConfig scene_config;
  BehaviorSelectorConfig behavior_config;
  ObstacleAnalyzerConfig obstacle_analyzer_config;
  ObstacleDeciderConfig obstacle_config;
  SceneFusionPolicyConfig scene_fusion_config;
  ConstraintBuilderConfig constraint_config;
  FailureMonitorConfig failure_config;

  LocalDecisionEngine engine(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(obstacle_analyzer_config),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(scene_config),
      std::make_unique<RuleBasedBehaviorSelector>(behavior_config),
      std::make_unique<RuleBasedObstacleDecider>(obstacle_config),
      std::make_unique<RuleBasedSceneFusionPolicy>(scene_fusion_config),
      std::make_unique<DefaultConstraintBuilder>(constraint_config),
      std::make_unique<FailureMonitor>(failure_config));

  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.vehicle_width = 1.2;
  input.vehicle_state.velocity = 1.0;

  input.global_path.global_path_id = "path_001";
  input.global_path.path_valid = true;
  for (int i = 0; i < 50; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(p);
  }

  input.road_width_context.road_width_valid = true;
  input.road_width_context.left_available_width = 2.0;
  input.road_width_context.right_available_width = 0.2;

  LaneBoundaryElement lane;
  lane.lane_change_left_allowed = true;
  lane.lane_change_right_allowed = false;
  input.map_element_context.lane_boundaries.push_back(lane);

  ObstacleInfo obstacle;
  obstacle.obstacle_id = "obs_block";
  obstacle.obstacle_pose.x = 8.0;
  obstacle.obstacle_pose.y = 0.0;
  obstacle.is_static = true;
  input.obstacles.push_back(obstacle);

  DecisionContext context;
  EXPECT_TRUE(engine.ProcessToContext(input, 1.0, &context));

  EXPECT_TRUE(context.scene_recognition.lane_change_info.is_lane_change_scene);
  EXPECT_EQ(
      context.behavior_decision.behavior_type,
      BehaviorType::BEHAVIOR_LANE_CHANGE_LEFT);
  EXPECT_EQ(
      context.raw_behavior_decision.behavior_type,
      BehaviorType::BEHAVIOR_OBSTACLE_AVOIDANCE);
}

namespace {

std::unique_ptr<LocalDecisionEngine> MakeAuthoritativeEngine(
    int stop_release_confirm_cycles = 3) {
  LocalDecisionEngineConfig engine_config;
  engine_config.force_all_scenes = true;
  engine_config.authoritative_obstacle_behavior = true;
  engine_config.dynamic_stop_release_confirm_cycles =
      stop_release_confirm_cycles;
  engine_config.authoritative_default_motion_speed = 0.5;

  return std::make_unique<LocalDecisionEngine>(
      engine_config,
      std::make_unique<NearestPointRouteMatcher>(),
      std::make_unique<RuleBasedObstacleAnalyzer>(ObstacleAnalyzerConfig{}),
      std::make_unique<SliceBasedNarrowPassageDetector>(
          NarrowPassageDetectorConfig{}),
      std::make_unique<RuleBasedSceneRecognizer>(SceneRecognizerConfig{}),
      std::make_unique<RuleBasedBehaviorSelector>(BehaviorSelectorConfig{}),
      std::make_unique<RuleBasedObstacleDecider>(ObstacleDeciderConfig{}),
      std::make_unique<RuleBasedSceneFusionPolicy>(SceneFusionPolicyConfig{}),
      std::make_unique<DefaultConstraintBuilder>(ConstraintBuilderConfig{}),
      std::make_unique<FailureMonitor>(FailureMonitorConfig{}));
}

DecisionInput MakeAuthoritativeDecisionInput(bool add_blocking_obstacle) {
  DecisionInput input;
  input.vehicle_state.x = 0.0;
  input.vehicle_state.y = 0.0;
  input.vehicle_state.yaw = 0.0;
  input.vehicle_state.velocity = 0.5;
  input.vehicle_state.vehicle_width = 1.2;
  input.global_path.global_path_id = "authoritative_path";
  input.global_path.path_valid = true;
  for (int i = 0; i < 50; ++i) {
    PathPoint point;
    point.x = static_cast<double>(i);
    point.y = 0.0;
    point.yaw = 0.0;
    point.s = static_cast<double>(i);
    input.global_path.global_path_points.push_back(point);
  }
  input.road_width_context.road_width_valid = true;
  input.road_width_context.available_drivable_width = 4.0;
  input.road_width_context.left_available_width = 2.0;
  input.road_width_context.right_available_width = 2.0;

  if (add_blocking_obstacle) {
    ObstacleInfo obstacle;
    obstacle.obstacle_id = "legacy_blocking_obstacle";
    obstacle.obstacle_pose.x = 2.0;
    obstacle.obstacle_pose.y = 0.0;
    obstacle.is_static = true;
    input.obstacles.push_back(obstacle);
  }
  return input;
}

// 构造一条沿 x 轴的直线参考线（yaw=0, s=x）。
LocalRouteContext MakeStraightRoute(int point_count) {
  LocalRouteContext route;
  route.path_match_valid = true;
  route.matched_s = 0.0;
  for (int i = 0; i < point_count; ++i) {
    PathPoint p;
    p.x = static_cast<double>(i);
    p.y = 0.0;
    p.yaw = 0.0;
    p.s = static_cast<double>(i);
    route.local_reference_points.push_back(p);
  }
  return route;
}

// 在参考线两侧铺一排连续占用栅格（l=±lateral），形成一段窄通道。
ObstacleMapContext MakeTwoSidedNarrowMap(
    double start_x, double end_x, double lateral) {
  ObstacleMapContext map;
  map.obstacle_map_valid = true;
  for (double x = start_x; x <= end_x + 1e-6; x += 0.5) {
    ObstacleMapCell left_cell;
    left_cell.x = x;
    left_cell.y = lateral;
    left_cell.has_world_position = true;
    left_cell.occupied = true;
    left_cell.occupancy_probability = 1.0;
    map.occupied_cells.push_back(left_cell);

    ObstacleMapCell right_cell;
    right_cell.x = x;
    right_cell.y = -lateral;
    right_cell.has_world_position = true;
    right_cell.occupied = true;
    right_cell.occupancy_probability = 1.0;
    map.occupied_cells.push_back(right_cell);
  }
  return map;
}

ObstacleMapContext MakeOneSidedNarrowMap(
    double start_x, double end_x, double lateral) {
  ObstacleMapContext map;
  map.obstacle_map_valid = true;
  for (double x = start_x; x <= end_x + 1e-6; x += 0.5) {
    ObstacleMapCell cell;
    cell.x = x;
    cell.y = lateral;
    cell.has_world_position = true;
    cell.occupied = true;
    cell.occupancy_probability = 1.0;
    map.occupied_cells.push_back(cell);
  }
  return map;
}

}  // namespace

TEST(LocalDecisionEngineTest, AuthoritativeKeepOverridesLegacyObstacleStop) {
  auto engine = MakeAuthoritativeEngine();
  const DecisionInput input = MakeAuthoritativeDecisionInput(true);

  DynamicDecisionCycleResult dynamic;
  dynamic.called = true;
  dynamic.sequence = 11;
  dynamic.status = "dynamic_evaluated";
  dynamic.output.valid = true;
  dynamic.output.action = dynamic_decision::Action::KEEP;
  dynamic.output.source_trajectory_stamp_ns = 1234;
  dynamic.output.reason = "no_spatiotemporal_conflict";

  DecisionContext context;
  ASSERT_TRUE(engine->ProcessToContext(input, 1.0, &context, &dynamic));
  EXPECT_TRUE(context.obstacle_analysis.reference_line_blocked);
  EXPECT_EQ(context.behavior_decision.behavior_type,
            BehaviorType::BEHAVIOR_KEEP_LANE);
  EXPECT_FALSE(context.behavior_decision.need_stop);
  EXPECT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_EQ(context.behavior_decision.decision_sequence, 11U);
  EXPECT_EQ(context.behavior_decision.source_trajectory_stamp_ns, 1234U);
  EXPECT_EQ(context.behavior_decision.decision_reason,
            "authoritative_dynamic:no_spatiotemporal_conflict");
  // Legacy obstacle avoidance uses 0.6 m/s. The authoritative result must
  // start from its neutral 0.5 m/s contract instead of inheriting that value.
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, 0.5);
  EXPECT_TRUE(context.behavior_decision.allow_obstacle_avoidance);
}

TEST(LocalDecisionEngineTest, AuthoritativeStopReleaseRequiresStableClearFrames) {
  auto engine = MakeAuthoritativeEngine(3);
  const DecisionInput input = MakeAuthoritativeDecisionInput(false);

  DynamicDecisionCycleResult dynamic;
  dynamic.called = true;
  dynamic.status = "dynamic_evaluated";
  dynamic.output.valid = true;
  dynamic.output.action = dynamic_decision::Action::STOP;
  dynamic.output.target_id = "crossing_vehicle";
  dynamic.output.reason = "intersection_conflict";

  DecisionContext context;
  dynamic.sequence = 1;
  dynamic.output.source_trajectory_stamp_ns = 1001;
  ASSERT_TRUE(engine->ProcessToContext(input, 1.0, &context, &dynamic));
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_DOUBLE_EQ(context.behavior_decision.target_speed, 0.0);

  dynamic.output.action = dynamic_decision::Action::KEEP;
  dynamic.output.target_id.clear();
  dynamic.output.reason = "conflict_cleared";
  for (std::uint64_t sequence = 2; sequence <= 3; ++sequence) {
    dynamic.sequence = sequence;
    dynamic.output.source_trajectory_stamp_ns = 1000 + sequence;
    ASSERT_TRUE(engine->ProcessToContext(
        input, static_cast<double>(sequence), &context, &dynamic));
    EXPECT_TRUE(context.behavior_decision.need_stop);
    EXPECT_EQ(context.behavior_decision.behavior_type,
              BehaviorType::BEHAVIOR_STOP_WAIT);
    EXPECT_EQ(context.behavior_decision.source_trajectory_stamp_ns,
              1000U + sequence);
  }

  dynamic.sequence = 4;
  dynamic.output.source_trajectory_stamp_ns = 1004;
  ASSERT_TRUE(engine->ProcessToContext(input, 4.0, &context, &dynamic));
  EXPECT_FALSE(context.behavior_decision.need_stop);
  EXPECT_EQ(context.behavior_decision.behavior_type,
            BehaviorType::BEHAVIOR_KEEP_LANE);
}

TEST(LocalDecisionEngineTest, InvalidAuthoritativeResultProducesExecutableStop) {
  auto engine = MakeAuthoritativeEngine();
  const DecisionInput input = MakeAuthoritativeDecisionInput(false);

  DynamicDecisionCycleResult dynamic;
  dynamic.called = true;
  dynamic.sequence = 21;
  dynamic.status = "dynamic_failed:stale_input";
  dynamic.output.valid = false;
  dynamic.output.source_trajectory_stamp_ns = 2021;
  dynamic.output.reason = "stale_input";

  DecisionContext context;
  ASSERT_TRUE(engine->ProcessToContext(input, 1.0, &context, &dynamic));
  EXPECT_TRUE(context.behavior_decision.decision_valid);
  EXPECT_TRUE(context.behavior_decision.need_stop);
  EXPECT_EQ(context.behavior_decision.behavior_type,
            BehaviorType::BEHAVIOR_STOP_WAIT);
  EXPECT_EQ(context.behavior_decision.planner_mode,
            PlannerMode::PLANNER_MODE_STOP);
  EXPECT_EQ(context.behavior_decision.decision_sequence, 21U);
  EXPECT_NE(context.behavior_decision.decision_reason.find(
                "safety:authoritative_dynamic_unavailable"),
            std::string::npos);
}

TEST(NarrowPassageDetectorTest, DetectsContinuousObstacleNarrowPassage) {
  NarrowPassageDetectorConfig config;
  config.enter_confirm_frames = 1;  // 单帧即确认，便于单元测试
  config.exit_confirm_frames = 1;
  SliceBasedNarrowPassageDetector detector(config);

  VehicleState vehicle;
  vehicle.vehicle_width = 2.4;

  const LocalRouteContext route = MakeStraightRoute(30);

  RoadWidthContext road;
  road.road_width_valid = true;
  road.left_available_width = 3.0;
  road.right_available_width = 3.0;

  const ObstacleMapContext map = MakeTwoSidedNarrowMap(5.0, 8.0, 1.3);

  const auto info =
      detector.Detect(vehicle, route, road, MapElementContext(), map);

  EXPECT_TRUE(info.is_narrow_passage);
  EXPECT_FALSE(info.passable);  // 2.2 < 所需宽度 3.0 -> BLOCKED
  EXPECT_NEAR(info.available_width, 2.2, 1e-6);
  EXPECT_GE(info.narrow_length, 1.0);
  EXPECT_EQ(info.narrow_reason, NarrowReason::CONTINUOUS_OBSTACLE_NARROW);
}

TEST(NarrowPassageDetectorTest, ClassifiesBoundaryAndObstacleNarrowPassage) {
  NarrowPassageDetectorConfig config;
  config.enter_confirm_frames = 1;
  config.exit_confirm_frames = 1;
  SliceBasedNarrowPassageDetector detector(config);

  VehicleState vehicle;
  vehicle.vehicle_width = 1.6;
  const LocalRouteContext route = MakeStraightRoute(30);

  RoadWidthContext road;
  road.road_width_valid = true;
  road.left_available_width = 1.6;
  road.right_available_width = 1.6;

  const ObstacleMapContext map = MakeOneSidedNarrowMap(5.0, 8.0, 1.1);

  const auto info =
      detector.Detect(vehicle, route, road, MapElementContext(), map);

  EXPECT_TRUE(info.is_narrow_passage);
  EXPECT_TRUE(info.passable);
  EXPECT_NEAR(info.available_width, 2.5, 1e-6);
  EXPECT_EQ(
      info.narrow_reason,
      NarrowReason::ROAD_BOUNDARY_AND_OBSTACLE_NARROW);
}

TEST(NarrowPassageDetectorTest, UnsafeChannelBypassesTemporalConfirmation) {
  NarrowPassageDetectorConfig config;
  config.enter_confirm_frames = 3;  // 需连续 3 帧才确认进入
  config.exit_confirm_frames = 2;
  SliceBasedNarrowPassageDetector detector(config);

  VehicleState vehicle;
  vehicle.vehicle_width = 2.4;
  const LocalRouteContext route = MakeStraightRoute(30);
  RoadWidthContext road;
  road.road_width_valid = true;
  road.left_available_width = 3.0;
  road.right_available_width = 3.0;
  const ObstacleMapContext map = MakeTwoSidedNarrowMap(5.0, 8.0, 1.3);

  EXPECT_TRUE(
      detector.Detect(vehicle, route, road, MapElementContext(), map)
          .is_narrow_passage);
  EXPECT_TRUE(
      detector.Detect(vehicle, route, road, MapElementContext(), map)
          .is_narrow_passage);
  EXPECT_TRUE(
      detector.Detect(vehicle, route, road, MapElementContext(), map)
          .is_narrow_passage);
}

TEST(NarrowPassageDetectorTest, NoNarrowPassageOnWideRoad) {
  NarrowPassageDetectorConfig config;
  config.enter_confirm_frames = 1;
  config.exit_confirm_frames = 1;
  SliceBasedNarrowPassageDetector detector(config);

  VehicleState vehicle;
  vehicle.vehicle_width = 1.2;
  const LocalRouteContext route = MakeStraightRoute(30);

  RoadWidthContext road;
  road.road_width_valid = true;
  road.left_available_width = 3.0;
  road.right_available_width = 3.0;

  const auto info = detector.Detect(
      vehicle, route, road, MapElementContext(), ObstacleMapContext());

  EXPECT_FALSE(info.is_narrow_passage);
  EXPECT_TRUE(info.passable);
}

}  // namespace local_decision
