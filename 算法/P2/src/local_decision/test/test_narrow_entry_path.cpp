#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>

#include "local_decision/narrow_passage_detector.hpp"

namespace local_decision {
namespace {

struct EntryFixture {
  LocalRouteContext route;
  VehicleState vehicle;
  RoadWidthContext road;
  ObstacleMapContext map;
  MapElementContext elements;
  NarrowPassageDetectorConfig config;

  explicit EntryFixture(double shift = 0.5) {
    route.path_match_valid = true;
    route.global_path_id = "entry_test";
    for (int i = 0; i <= 400; ++i) {
      PathPoint point;
      point.x = point.s = i * 0.1;
      route.local_reference_points.push_back(point);
    }
    vehicle.vehicle_length = 2.4;
    vehicle.vehicle_width = 1.5;
    vehicle.vehicle_rear_overhang = 0.3;
    vehicle.vehicle_front_overhang = 0.3;
    road.road_width_valid = true;
    road.left_available_width = road.right_available_width = 3.0;
    map.obstacle_map_valid = true;
    for (double s : {10.0, 10.4, 10.8, 11.2}) {
      for (double l : {shift + 1.5, shift - 1.5}) AddCell(s, l);
    }
    config.lookahead_distance = 35.0;
    config.enter_confirm_frames = 1;
    config.exit_confirm_frames = 1;
    config.entry_confirm_frames = 3;
    config.slice_aggregation_enabled = false;
  }

  void AddCell(double x, double y) {
    ObstacleMapCell cell;
    cell.has_world_position = true;
    cell.x = x; cell.y = y;
    cell.occupied = true;
    cell.occupancy_probability = 1.0;
    map.occupied_cells.push_back(cell);
  }

  NarrowPassageInfo Detect(SliceBasedNarrowPassageDetector& detector,
                           double vehicle_s) {
    route.matched_s = vehicle_s;
    vehicle.x = vehicle_s;
    return detector.Detect(vehicle, route, road, elements, map);
  }
};

TEST(NarrowEntryPathTest, FarCandidateIsStoredButOnlyAttributesArePublished) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  for (int frame = 0; frame < 4; ++frame) {
    const auto info = fixture.Detect(detector, 0.0);
    EXPECT_TRUE(info.is_narrow_passage);
    ASSERT_TRUE(info.entry_center_valid);
    EXPECT_NEAR(10.0, info.entry_s, 1e-6);
    EXPECT_NEAR(0.5, info.entry_center_y, 1e-6);
    EXPECT_GT(info.available_width, 0.0);
    EXPECT_FALSE(info.entry_path_ready);
    EXPECT_TRUE(info.generated_centerline.empty());
  }
  const auto outside = fixture.Detect(detector, 2.999);
  EXPECT_FALSE(outside.entry_path_ready);
  EXPECT_TRUE(outside.generated_centerline.empty());
  // Equality with narrow_approach_distance belongs to the generation range.
  const auto at_boundary = fixture.Detect(detector, 3.0);
  ASSERT_TRUE(at_boundary.entry_path_ready);
  EXPECT_NEAR(7.0, at_boundary.entry_distance, 1e-6);
}

TEST(NarrowEntryPathTest, ExactStartAndGateSurviveSmoothingAndHistoryReuse) {
  for (double shift : {-0.5, 0.5}) {
    EntryFixture fixture(shift);
    SliceBasedNarrowPassageDetector detector(fixture.config);
    EXPECT_TRUE(fixture.Detect(detector, 3.07).generated_centerline.empty());
    EXPECT_TRUE(fixture.Detect(detector, 3.07).generated_centerline.empty());
    const auto initial = fixture.Detect(detector, 3.07);
    ASSERT_TRUE(initial.entry_path_ready);
    ASSERT_FALSE(initial.generated_centerline.empty());
    const auto& start = initial.generated_centerline.front();
    EXPECT_NEAR(3.07, start.s, 1e-7);  // Not snapped to the 0.2 m slice grid.
    EXPECT_NEAR(3.07, start.x, 1e-7);
    EXPECT_NEAR(0.0, start.y, 1e-7);
    EXPECT_NEAR(0.0, start.yaw, 1e-7);
    const auto gate = std::find_if(initial.generated_centerline.begin(),
        initial.generated_centerline.end(), [](const PathPoint& point) {
          return std::abs(point.s - 10.0) < 1e-7;
        });
    ASSERT_NE(initial.generated_centerline.end(), gate);
    EXPECT_NEAR(shift, gate->y, 1e-7);
    EXPECT_NEAR(0.0, gate->yaw, 1e-7);
    ASSERT_EQ(initial.generated_centerline.size(), initial.channel_profile_s.size());
    // A harmless boundary shift must not drag the locked gate towards a new
    // centre, even when the history blend is enabled.
    for (auto& cell : fixture.map.occupied_cells) cell.y += 0.05;
    for (int frame = 0; frame < 4; ++frame) {
      const auto kept = fixture.Detect(detector, 3.07);
      ASSERT_TRUE(kept.entry_path_ready);
      EXPECT_NEAR(shift, kept.entry_center_y, 1e-7);
      for (const auto& point : kept.generated_centerline) {
        if (point.s > 10.0 + 1e-6) break;
        const auto old = std::find_if(initial.generated_centerline.begin(),
            initial.generated_centerline.end(), [&](const PathPoint& other) {
              return std::abs(other.s - point.s) < 1e-7;
            });
        ASSERT_NE(initial.generated_centerline.end(), old);
        EXPECT_NEAR(old->x, point.x, 1e-7);
        EXPECT_NEAR(old->y, point.y, 1e-7);
        EXPECT_NEAR(old->yaw, point.yaw, 1e-7);
      }
    }
  }
}

TEST(NarrowEntryPathTest, ConnectionBelowRecommendationCanGenerateReference) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  NarrowPassageInfo info;
  for (int frame = 0; frame < 4; ++frame) info = fixture.Detect(detector, 5.2);
  EXPECT_TRUE(info.entry_center_valid);
  ASSERT_TRUE(info.entry_path_ready);
  ASSERT_FALSE(info.generated_centerline.empty());
  EXPECT_NEAR(4.8, info.entry_distance, 1e-6);
  EXPECT_NEAR(5.2, info.generated_centerline.front().x, 1e-6);
  EXPECT_NEAR(0.0, info.generated_centerline.front().y, 1e-6);
  EXPECT_LT(info.entry_distance, fixture.config.entry_min_connection_length);
}

TEST(NarrowEntryPathTest, PointsBehindReferenceDoNotFabricateAnEntranceAtZero) {
  EntryFixture fixture;
  fixture.AddCell(-5.0, 0.6);
  fixture.AddCell(-5.0, -0.6);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  const auto info = fixture.Detect(detector, 0.0);
  ASSERT_TRUE(info.entry_center_valid);
  EXPECT_NEAR(10.0, info.entry_s, 1e-6);
  EXPECT_TRUE(info.generated_centerline.empty());
}

TEST(NarrowEntryPathTest, ReturningOutsideApproachPublishesOnlyAttributes) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector, 3.0);
  fixture.Detect(detector, 3.0);
  ASSERT_TRUE(fixture.Detect(detector, 3.0).entry_path_ready);
  const auto far = fixture.Detect(detector, 0.0);
  EXPECT_TRUE(far.entry_center_valid);
  EXPECT_FALSE(far.entry_path_ready);
  EXPECT_TRUE(far.generated_centerline.empty());
  EXPECT_NEAR(0.5, far.entry_center_y, 1e-6);
}

TEST(NarrowEntryPathTest, ReferenceReadinessDoesNotOverrideIndependentWidthFailure) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector, 3.0);
  fixture.Detect(detector, 3.0);
  ASSERT_TRUE(fixture.Detect(detector, 3.0).entry_path_ready);
  fixture.map.occupied_cells.clear();
  for (double s : {10.0, 10.4, 10.8, 11.2}) {
    fixture.AddCell(s, 0.5);
    fixture.AddCell(s, -0.5);
  }
  const auto blocked = fixture.Detect(detector, 3.0);
  EXPECT_TRUE(blocked.is_narrow_passage);
  EXPECT_FALSE(blocked.geometry_passable);
  EXPECT_FALSE(blocked.passable);
  EXPECT_TRUE(blocked.need_stop);
}

TEST(NarrowEntryPathTest, DegenerateConnectionKeepsSceneWithoutInventingStop) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  NarrowPassageInfo info;
  for (int i = 0; i < 4; ++i) info = fixture.Detect(detector, 9.9);
  EXPECT_TRUE(info.is_narrow_passage);
  EXPECT_FALSE(info.entry_path_ready);
  EXPECT_TRUE(info.generated_centerline.empty());
  EXPECT_TRUE(info.passable);
  EXPECT_FALSE(info.need_stop);
}

TEST(NarrowEntryPathTest, BasicQualityRejectionDoesNotBecomePassabilityFailure) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  NarrowPassageInfo info;
  // Above the degeneracy floor, but a 0.5 m lateral jump over this short
  // connection fails segment continuity. Generation must actually be tried.
  for (int i = 0; i < 3; ++i) info = fixture.Detect(detector, 9.6);
  EXPECT_TRUE(info.is_narrow_passage);
  EXPECT_GE(info.entry_distance, fixture.config.entry_degenerate_connection_length);
  EXPECT_EQ(3, info.entry_observation_frames);
  EXPECT_FALSE(info.entry_path_ready);
  EXPECT_TRUE(info.generated_centerline.empty());
  EXPECT_TRUE(info.passable);
  EXPECT_FALSE(info.need_stop);
}

void AddHardRoad(EntryFixture* fixture, double left, double right) {
  fixture->elements.map_element_valid = true;
  RoadBoundaryElement boundary;
  boundary.road_id = "surveyed_geometry";
  fixture->config.trusted_road_boundary_ids = {boundary.road_id};
  for (double x : {0.0, 40.0}) {
    Pose point;
    point.x = x; point.y = left;
    boundary.left_road_boundary.points.push_back(point);
    point.y = right;
    boundary.right_road_boundary.points.push_back(point);
  }
  fixture->elements.road_boundaries.push_back(boundary);
}

TEST(NarrowEntryPathTest, MixedGateRequiresExplicitGeometryAndContinuousObservation) {
  EntryFixture fixture;
  fixture.map.occupied_cells.clear();
  for (double x : {10.0, 10.4, 10.8, 11.2}) fixture.AddCell(x, 0.8);
  fixture.road.left_available_width = fixture.road.right_available_width = 2.0;
  SliceBasedNarrowPassageDetector fallback_detector(fixture.config);
  NarrowPassageInfo fallback;
  for (int i = 0; i < 4; ++i) fallback = fixture.Detect(fallback_detector, 5.2);
  EXPECT_TRUE(fallback.is_narrow_passage);
  EXPECT_FALSE(fallback.entry_center_valid);
  EXPECT_FALSE(fallback.entry_path_ready);
  EXPECT_TRUE(fallback.passable);
  EXPECT_FALSE(fallback.need_stop);

  AddHardRoad(&fixture, 2.0, -2.0);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  EXPECT_FALSE(fixture.Detect(detector, 5.2).entry_path_ready);
  EXPECT_FALSE(fixture.Detect(detector, 5.2).entry_path_ready);
  const auto ready = fixture.Detect(detector, 5.2);
  ASSERT_TRUE(ready.entry_path_ready);
  EXPECT_EQ(3, ready.entry_observation_frames);
  EXPECT_NEAR(-0.6, ready.entry_center_y, 1e-6);
  EXPECT_NEAR(4.8, ready.entry_distance, 1e-6);
}

TEST(NarrowEntryPathTest, RoadGeometryMustContainAnObservedNarrowingPosition) {
  EntryFixture fixture;
  fixture.map.occupied_cells.clear();
  AddHardRoad(&fixture, 1.4, -1.4);
  SliceBasedNarrowPassageDetector uniform_detector(fixture.config);
  const auto uniform = fixture.Detect(uniform_detector, 3.0);
  EXPECT_TRUE(uniform.is_narrow_passage);
  EXPECT_FALSE(uniform.entry_center_valid);
  auto& boundary = fixture.elements.road_boundaries.front();
  boundary.left_road_boundary.points.clear();
  boundary.right_road_boundary.points.clear();
  for (auto xy : {std::pair<double, double>{0.0, 3.0}, {9.8, 3.0}, {10.0, 1.4}, {40.0, 1.4}}) {
    Pose point;
    point.x = xy.first; point.y = xy.second;
    boundary.left_road_boundary.points.push_back(point);
    point.y = -xy.second;
    boundary.right_road_boundary.points.push_back(point);
  }
  SliceBasedNarrowPassageDetector transition_detector(fixture.config);
  fixture.Detect(transition_detector, 5.2);
  fixture.Detect(transition_detector, 5.2);
  const auto transition = fixture.Detect(transition_detector, 5.2);
  ASSERT_TRUE(transition.entry_path_ready);
  EXPECT_NEAR(10.0, transition.entry_s, 1e-6);

  // Adjacent geometries from different roads must not be paired into a
  // fictitious longitudinal narrowing, even if both IDs are trusted.
  RoadBoundaryElement other;
  other.road_id = "other_road";
  other.right_road_boundary = boundary.right_road_boundary;
  boundary.right_road_boundary.points.clear();
  fixture.elements.road_boundaries.push_back(other);
  fixture.config.trusted_road_boundary_ids.push_back(other.road_id);
  SliceBasedNarrowPassageDetector unrelated_detector(fixture.config);
  EXPECT_FALSE(fixture.Detect(unrelated_detector, 5.2).entry_center_valid);
}

TEST(NarrowEntryPathTest, ValidRoadGeometryIsTrustedWithoutAnIdAllowlist) {
  EntryFixture fixture;
  fixture.map.occupied_cells.clear();
  for (double s : {10.0, 10.4, 10.8, 11.2}) fixture.AddCell(s, 0.8);
  AddHardRoad(&fixture, 2.0, -2.0);
  fixture.config.trusted_road_boundary_ids.clear();
  SliceBasedNarrowPassageDetector detector(fixture.config);
  for (int i = 0; i < 4; ++i) {
    const auto info = fixture.Detect(detector, 5.2);
    EXPECT_TRUE(info.is_narrow_passage);
    EXPECT_TRUE(info.entry_center_valid);
    EXPECT_EQ(i >= 2, info.entry_path_ready);
  }
  fixture.config.trusted_road_boundary_ids = {"surveyed_geometry"};
  fixture.elements.map_element_valid = false;
  SliceBasedNarrowPassageDetector invalid_detector(fixture.config);
  EXPECT_FALSE(fixture.Detect(invalid_detector, 5.2).entry_center_valid);
}

TEST(NarrowEntryPathTest, InflationDoesNotDependOnSampleCountOrAggregation) {
  EntryFixture sparse;
  sparse.config.slice_aggregation_enabled = true;
  sparse.config.slice_face_outlier_rejection = 0;
  EntryFixture dense = sparse;
  const auto cells = dense.map.occupied_cells;
  for (int i = 0; i < 3; ++i)
    dense.map.occupied_cells.insert(dense.map.occupied_cells.end(), cells.begin(), cells.end());
  SliceBasedNarrowPassageDetector sparse_detector(sparse.config), dense_detector(dense.config);
  const auto a = sparse.Detect(sparse_detector, 3.0);
  const auto b = dense.Detect(dense_detector, 3.0);
  EXPECT_NEAR(a.available_width, b.available_width, 1e-6);
  EXPECT_NEAR(2.6, a.available_width, 1e-6);
}

TEST(NarrowEntryPathTest, InterpolatedOpposingFaceCannotConfirmAnEntrance) {
  EntryFixture fixture;
  fixture.map.occupied_cells.clear();
  fixture.road.left_available_width = fixture.road.right_available_width = 2.0;
  fixture.config.entry_pair_max_s_gap = 0.2;
  fixture.AddCell(10.0, 1.0);
  fixture.AddCell(11.2, 1.0);
  fixture.AddCell(9.6, -1.0);
  fixture.AddCell(10.4, -1.0);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  for (int i = 0; i < 4; ++i) {
    const auto info = fixture.Detect(detector, 5.2);
    EXPECT_TRUE(info.is_narrow_passage);
    EXPECT_FALSE(info.entry_center_valid);
    EXPECT_FALSE(info.entry_path_ready);
  }
}

TEST(NarrowEntryPathTest, ReferenceCurvatureDoesNotAuthorizeOrRejectExecution) {
  EntryFixture fixture(1.0);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  NarrowPassageInfo info;
  for (int i = 0; i < 3; ++i) info = fixture.Detect(detector, 7.0);
  ASSERT_TRUE(info.entry_path_ready);
  EXPECT_GT(info.maximum_centerline_curvature, 1.0 / info.minimum_turning_radius);
  EXPECT_TRUE(info.passable);
  EXPECT_FALSE(info.need_stop);
}

TEST(NarrowEntryPathTest, MissingObservationHoldsSceneButDoesNotRepublishHistory) {
  EntryFixture fixture;
  fixture.config.exit_confirm_frames = 5;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector, 3.0);
  fixture.Detect(detector, 3.0);
  ASSERT_TRUE(fixture.Detect(detector, 3.0).entry_path_ready);
  fixture.map.occupied_cells.clear();
  const auto missing = fixture.Detect(detector, 3.0);
  EXPECT_TRUE(missing.is_narrow_passage);
  EXPECT_FALSE(missing.entry_path_ready);
  EXPECT_TRUE(missing.generated_centerline.empty());
}

TEST(NarrowEntryPathTest, RouteOriginChangePreservesLockedWorldEndpoints) {
  EntryFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector, 3.0);
  fixture.Detect(detector, 3.0);
  ASSERT_TRUE(fixture.Detect(detector, 3.0).entry_path_ready);
  for (auto& point : fixture.route.local_reference_points) point.s -= 3.0;
  fixture.route.matched_s = 0.0;
  const auto shifted = detector.Detect(fixture.vehicle, fixture.route,
      fixture.road, MapElementContext(), fixture.map);
  ASSERT_TRUE(shifted.entry_path_ready);
  EXPECT_NEAR(7.0, shifted.entry_s, 1e-6);
  EXPECT_NEAR(10.0, shifted.entry_center_x, 1e-6);
  EXPECT_NEAR(0.5, shifted.entry_center_y, 1e-6);
}

}  // namespace
}  // namespace local_decision
