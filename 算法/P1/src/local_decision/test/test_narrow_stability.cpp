#include <gtest/gtest.h>
#include <algorithm>
#include <mutex>
#include <string>

#include <glog/logging.h>

#include "local_decision/narrow_passage_detector.hpp"
#include "../src/narrow_reference_geometry.hpp"

namespace local_decision {
namespace {
// Observe the existing diagnostics without exposing detector cache state.
class ReferenceDiagnostics final : public google::LogSink {
 public:
  ReferenceDiagnostics() { google::AddLogSink(this); }
  ~ReferenceDiagnostics() override { google::RemoveLogSink(this); }
  void send(google::LogSeverity, const char*, const char*, int,
            const struct ::tm*, const char* message, size_t length) override {
    std::lock_guard<std::mutex> lock(mutex_);
    messages_.append(message, length);
    messages_ += '\n';
  }
  void Clear() {
    std::lock_guard<std::mutex> lock(mutex_);
    messages_.clear();
  }
  bool Contains(const std::string& text) {
    std::lock_guard<std::mutex> lock(mutex_);
    return messages_.find(text) != std::string::npos;
  }
 private:
  std::mutex mutex_;
  std::string messages_;
};

struct StabilityFixture {
  NarrowPassageDetectorConfig config;
  VehicleState vehicle;
  LocalRouteContext route;
  RoadWidthContext road;
  ObstacleMapContext map;

  StabilityFixture() {
    vehicle.vehicle_width = 1.5;
    vehicle.vehicle_length = 2.4;
    vehicle.vehicle_rear_overhang = vehicle.vehicle_front_overhang = 0.3;
    vehicle.x = 3.0;
    route.path_match_valid = true;
    route.global_path_id = "stability";
    route.matched_s = 3.0;
    for (int i = 0; i <= 400; ++i) {
      PathPoint point;
      point.s = point.x = i * 0.1;
      route.local_reference_points.push_back(point);
    }
    road.road_width_valid = true;
    road.left_available_width = road.right_available_width = 3.0;
    config.slice_aggregation_enabled = false;
    config.lookahead_distance = 35.0;
    map.resolution = 0.1;
    map.width = 500;
    map.height = 100;
    map.origin.x = map.origin.y = -5.0;
    SetCorridor();
  }
  void SetCorridor(double start = 10.0, int intervals = 4, double half_width = 1.2) {
    map.obstacle_map_valid = true;
    map.occupied_cells.clear();
    for (int i = 0; i <= intervals; ++i) {
      for (double l : {-half_width, half_width}) {
        ObstacleMapCell cell;
        cell.has_world_position = cell.occupied = true;
        cell.x = start + i * config.slice_resolution;
        cell.y = l;
        cell.occupancy_probability = 1.0;
        map.occupied_cells.push_back(cell);
      }
    }
  }
  NarrowPassageInfo Detect(SliceBasedNarrowPassageDetector& detector) {
    return detector.Detect(vehicle, route, road, MapElementContext(), map);
  }
  NarrowPassageInfo Missing(SliceBasedNarrowPassageDetector& detector) {
    const auto saved = map.occupied_cells;
    map.occupied_cells.clear();
    const auto result = Detect(detector);
    map.occupied_cells = saved;
    return result;
  }
};

TEST(NarrowReferenceContinuityTest, HistoryCoverageTapersAtBothEnds) {
  std::vector<PathPoint> history(2);
  history.front().s = 10.0;
  history.back().s = 20.0;
  EXPECT_DOUBLE_EQ(0.0, detail::ReferenceHistoryWeight(history, 9.9, 2.0));
  EXPECT_DOUBLE_EQ(0.0, detail::ReferenceHistoryWeight(history, 20.1, 2.0));
  EXPECT_DOUBLE_EQ(0.0, detail::ReferenceHistoryWeight(history, 20.0, 2.0));
  EXPECT_NEAR(0.5, detail::ReferenceHistoryWeight(history, 19.0, 2.0), 1e-9);
  EXPECT_NEAR(0.5, detail::ReferenceHistoryWeight(history, 11.0, 2.0), 1e-9);
  EXPECT_DOUBLE_EQ(1.0, detail::ReferenceHistoryWeight(history, 15.0, 2.0));
  EXPECT_LT(detail::ReferenceHistoryWeight(history, 19.99, 2.0), 2e-6);
}

TEST(NarrowReferenceContinuityTest, ExitHoldAndHistoricalSeamsShareOneSolve) {
  for (double terminal_interval : {0.2, 0.03}) {
    std::vector<double> stations, targets, lower, upper, solved;
    std::vector<bool> fixed;
    std::vector<PathPoint> path;
    for (int i = 0; i <= 40; ++i) {
      const double s = i == 40 ? 7.8 + terminal_interval : i*0.2;
      const double t = std::clamp((s-2.0)/4.0, 0.0, 1.0);
      double l = 0.6*(1.0-t*t*t*(10.0+t*(-15.0+6.0*t)));
      // Reproduce an overwritten hold followed by an old return, then a
      // sudden switch to newly observed space at the history endpoint.
      if (s > 2.4 && s < 4.0) l -= 0.2;
      stations.push_back(s); targets.push_back(l);
      lower.push_back(-1.0); upper.push_back(1.0);
      fixed.push_back(s <= 2.0 || i >= 39);
      PathPoint p; p.s = p.x = s; p.l = p.y = l;
      path.push_back(p);
    }
    EXPECT_STREQ("reference_local_curvature_exceeded",
        detail::ValidateReferenceLocalCurvature(path, 2.0, 0.5));
    ASSERT_TRUE(detail::SmoothConstrainedReferenceOffsets(
        stations, targets, lower, upper, fixed, &solved));
    for (size_t i = 0; i < path.size(); ++i) {
      if (fixed[i]) {
        EXPECT_DOUBLE_EQ(targets[i], solved[i]);
      }
      path[i].l = path[i].y = solved[i];
    }
    EXPECT_STREQ("none", detail::ValidateReferenceLocalCurvature(path, 2.0, 0.5));
  }
}

TEST(NarrowReferenceContinuityTest, IncompatibleFixedBoundsAreRejected) {
  std::vector<double> result;
  EXPECT_FALSE(detail::SmoothConstrainedReferenceOffsets(
      {0.0, 0.2, 0.4}, {0.0, 0.6, 0.0}, {-1.0, -0.1, -1.0},
      {1.0, 0.1, 1.0}, {true, true, true}, &result));
}

TEST(NarrowReferenceContinuityTest, ReportsConflictSeparatelyFromProjectionBudget) {
  std::vector<double> out;
  const char* reason=nullptr;
  EXPECT_FALSE(detail::SmoothConstrainedReferenceOffsets({0,0.2,0.4},
      {0,0.6,0},{-1,-0.1,-1},{1,0.1,1},{true,true,true},&out,0.35,
      nullptr,&reason));
  EXPECT_STREQ("reference_fixed_bounds_conflict",reason);
  EXPECT_FALSE(detail::SmoothConstrainedReferenceOffsets({0,0.2,0.4},
      {0,0.6,0},{-1,-1,-1},{1,1,1},{true,true,true},&out,0.35,
      nullptr,&reason));
  EXPECT_STREQ("reference_fixed_difference_conflict",reason);
  // A feasible zero-curvature seed is accepted by the projection retry,
  // independently of the discontinuous soft target.
  const std::vector<double> seed{0,0,0,0,0};
  EXPECT_TRUE(detail::SmoothConstrainedReferenceOffsets({0,0.2,0.4,0.6,0.8},
      {0,0.8,-0.8,0.8,0},{-1,-1,-1,-1,-1},{1,1,1,1,1},
      {true,false,false,false,true},&out,0.35,&seed,&reason,1));
  EXPECT_STREQ("none",reason);
}

TEST(NarrowReferenceContinuityTest, ScaledRetryRespectsNarrowBoxesAndShortTail) {
  std::vector<double> s,target,lo,hi,initial,out;
  std::vector<bool> fixed;
  for (int i=0; i<=40; ++i) {
    const double station=i==40?7.83:i*0.2;
    const double known=0.025*station*station;  // Feasible d2/ds2 = 0.05.
    s.push_back(station);
    fixed.push_back(i<2 || i>=39);
    target.push_back(fixed.back()?known:known+(i%2?0.1:-0.1));
    lo.push_back(known-0.003); hi.push_back(known+0.003);
    initial.push_back(0.0);
  }
  const char* reason=nullptr;
  ASSERT_TRUE(detail::SmoothConstrainedReferenceOffsets(
      s,target,lo,hi,fixed,&out,0.35,&initial,&reason,10000)) << reason;
  for (size_t i=0; i<s.size(); ++i) {
    EXPECT_GE(out[i],lo[i]); EXPECT_LE(out[i],hi[i]);
    if (fixed[i]) { EXPECT_DOUBLE_EQ(out[i],target[i]); }
    if (i && i+1<s.size()) {
      const double a=s[i]-s[i-1], b=s[i+1]-s[i];
      EXPECT_LE(std::abs(((out[i+1]-out[i])/b-(out[i]-out[i-1])/a)/(0.5*(a+b))),
                0.350002);
    }
  }
}

TEST(NarrowStabilityTest, NearZeroLengthObservationWinsOverFarPositiveSegment) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector); fixture.Detect(detector);
  const auto original=fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  fixture.SetCorridor(20.0,4);
  const auto far=fixture.map.occupied_cells;
  fixture.SetCorridor(10.0,0);
  fixture.map.occupied_cells.insert(fixture.map.occupied_cells.end(),far.begin(),far.end());
  ReferenceDiagnostics diagnostics;
  for (int frame=0; frame<10; ++frame) {
    const auto held=fixture.Detect(detector);
    ASSERT_TRUE(held.is_narrow_passage);
    ASSERT_TRUE(held.entry_path_ready);
    EXPECT_DOUBLE_EQ(original.entry_center_x,held.entry_center_x);
    EXPECT_DOUBLE_EQ(original.entry_center_y,held.entry_center_y);
    EXPECT_EQ(0,held.entry_observation_frames);
  }
  EXPECT_TRUE(diagnostics.Contains("[ZeroLengthBottleneck]"));
  EXPECT_FALSE(diagnostics.Contains("[SceneCandidateReset]"));
  for (auto& cell : fixture.map.occupied_cells)
    if (cell.x<11.0) cell.y=cell.y>0?0.7:-0.7;
  const auto blocked=fixture.Detect(detector);
  EXPECT_FALSE(blocked.passable);
  EXPECT_TRUE(blocked.need_stop);
  EXPECT_TRUE(blocked.generated_centerline.empty());
}

TEST(NarrowStabilityTest, WidthExpansionDoesNotResetWorldAssociation) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector); fixture.Detect(detector);
  const auto original=fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  for (auto& c : fixture.map.occupied_cells) if (c.y>0) c.y=2.1;
  ReferenceDiagnostics diagnostics;
  for (int frame=0; frame<12; ++frame) {
    const auto result=fixture.Detect(detector);
    ASSERT_TRUE(result.entry_path_ready);
    EXPECT_DOUBLE_EQ(original.entry_center_x,result.entry_center_x);
    EXPECT_DOUBLE_EQ(original.entry_center_y,result.entry_center_y);
  }
  EXPECT_FALSE(diagnostics.Contains("[SceneCandidateReset]"));
}

TEST(NarrowStabilityTest, UnrelatedPositiveCandidateMustConfirmBeforeSwitch) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector); fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
  fixture.SetCorridor(20.0,4);
  ReferenceDiagnostics diagnostics;
  for (int frame=0; frame<fixture.config.exit_confirm_frames-1; ++frame) {
    const auto held=fixture.Detect(detector);
    EXPECT_TRUE(held.is_narrow_passage);
    EXPECT_FALSE(held.entry_path_ready);
    EXPECT_FALSE(diagnostics.Contains("confirmed_candidate_switch"));
  }
  fixture.Detect(detector);
  EXPECT_TRUE(diagnostics.Contains("confirmed_candidate_switch"));
  fixture.SetCorridor(20.0,4,0.7);
  const auto blocked=fixture.Detect(detector);
  EXPECT_FALSE(blocked.passable);
  EXPECT_TRUE(blocked.generated_centerline.empty());
}

TEST(NarrowReferenceContinuityTest, HardDifferenceLimitPreservesHoldTangent) {
  std::vector<double> s, target, lower, upper, solved;
  std::vector<bool> fixed;
  for (int i=0; i<=40; ++i) {
    s.push_back(i*0.2);
    target.push_back(i<20 ? 0.6 : -0.2);
    lower.push_back(-1.0); upper.push_back(1.0);
    fixed.push_back(i<2 || i>=30);
  }
  ASSERT_TRUE(detail::SmoothConstrainedReferenceOffsets(
      s, target, lower, upper, fixed, &solved, 0.35));
  for (size_t i=1; i+1<solved.size(); ++i) {
    const double second = (solved[i-1]-2*solved[i]+solved[i+1])/0.04;
    EXPECT_LE(std::abs(second), 0.350002);
    if (fixed[i]) {
      EXPECT_DOUBLE_EQ(target[i], solved[i]);
    }
  }
  EXPECT_FALSE(detail::SmoothConstrainedReferenceOffsets(
      {0.0,0.2,0.4}, {0.6,0.6,-0.2}, {-1,-1,-1}, {1,1,1},
      {true,true,true}, &solved, 0.35));
}

TEST(NarrowStabilityTest, SingleSidedExitCannotReverseBilateralCentre) {
  StabilityFixture fixture;
  fixture.road.left_available_width = fixture.road.right_available_width = 2.0;
  fixture.config.centerline_history_max_hold_frames = 100;
  const auto set_corridor = [&](int intervals) {
    fixture.SetCorridor(10.0, intervals);
    for (auto& c : fixture.map.occupied_cells) c.y += 0.4;
    fixture.map.occupied_cells.erase(std::remove_if(fixture.map.occupied_cells.begin(),
        fixture.map.occupied_cells.end(), [](const ObstacleMapCell& c) {
          return c.x>12.0 && c.y<0;
        }), fixture.map.occupied_cells.end());
  };
  set_corridor(6);
  ReferenceDiagnostics diagnostics;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector); fixture.Detect(detector);
  const auto first = fixture.Detect(detector);
  ASSERT_TRUE(first.entry_path_ready);
  for (int extent : {20,35,16,20}) {
    set_corridor(extent);
    const auto result = fixture.Detect(detector);
    ASSERT_TRUE(result.entry_path_ready) << extent;
    EXPECT_DOUBLE_EQ(first.entry_center_x,result.entry_center_x);
    EXPECT_DOUBLE_EQ(first.entry_center_y,result.entry_center_y);
    double l=0;
    ASSERT_TRUE(detail::InterpolateReferenceL(result.generated_centerline,
        result.narrow_end_s+0.2,&l));
    EXPECT_GT(l,0.2);  // The last left face + right road midpoint is negative.
    EXPECT_STREQ("none",detail::ValidateReferenceLocalCurvature(
        result.generated_centerline,result.narrow_end_s,0.5));
  }
}

TEST(NarrowStabilityTest, RejectedExitReusesOnlyCurrentlyValidatedHistory) {
  for (bool map_covered : {true,false}) {
    StabilityFixture fixture;
    fixture.config.centerline_history_max_hold_frames = 100;
    const auto original_corridor = [&]() {
      fixture.SetCorridor(10.0,4);
      for (auto& c : fixture.map.occupied_cells) c.y += 0.3;
    };
    original_corridor();
    ReferenceDiagnostics diagnostics;
    SliceBasedNarrowPassageDetector detector(fixture.config);
    fixture.Detect(detector); fixture.Detect(detector);
    const auto original = fixture.Detect(detector);
    ASSERT_TRUE(original.entry_path_ready);
    // A safe but shifted final bilateral slice leaves only 0.2 m between
    // the locked entry hold and the requested opposite exit hold. The new
    // candidate is infeasible; the old reference still fits the wider map.
    fixture.SetCorridor(10.0,16,1.5);
    for (auto& c : fixture.map.occupied_cells) c.y += c.x>12.9 ? -0.1 : 0.3;
    const int saved_width=fixture.map.width;
    if (!map_covered) fixture.map.width=0;
    NarrowPassageInfo held;
    bool rejected=false;
    // Let the existing boundary width/centre filters observe the new tail;
    // they deliberately do not contract a formerly open slice in one frame.
    for (int frame=0; frame<40; ++frame) {
      diagnostics.Clear();
      held=fixture.Detect(detector);
      rejected=diagnostics.Contains("[ExitCandidateRejected]");
      if (rejected) break;
    }
    EXPECT_DOUBLE_EQ(original.entry_center_x,held.entry_center_x);
    EXPECT_DOUBLE_EQ(original.entry_center_y,held.entry_center_y);
    EXPECT_GE(held.entry_observation_frames,3);
    ASSERT_TRUE(rejected);
    if (map_covered) {
      EXPECT_TRUE(held.entry_path_ready);
      EXPECT_TRUE(diagnostics.Contains("history_fallback=1 history_validation=none"));
    } else {
      EXPECT_FALSE(held.entry_path_ready);
      EXPECT_TRUE(held.generated_centerline.empty());
      EXPECT_TRUE(diagnostics.Contains("reference_map_coverage_unavailable"));
    }
    fixture.map.width=saved_width;
    original_corridor();
    diagnostics.Clear();
    const auto recovered=fixture.Detect(detector);
    EXPECT_TRUE(recovered.entry_path_ready);
    EXPECT_DOUBLE_EQ(original.entry_center_x,recovered.entry_center_x);
    EXPECT_FALSE(diagnostics.Contains("entry_not_confirmed"));
  }
}

TEST(NarrowStabilityTest, ChangingExitExtentDoesNotCacheReturnSeams) {
  StabilityFixture fixture;
  fixture.config.centerline_history_max_hold_frames = 100;
  const auto set_shifted = [&](int intervals) {
    fixture.SetCorridor(10.0, intervals);
    for (auto& cell : fixture.map.occupied_cells) cell.y += 0.5;
  };
  set_shifted(4);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  const auto first = fixture.Detect(detector);
  ASSERT_TRUE(first.entry_path_ready);
  for (int intervals : {16, 16, 8, 2, 16, 4}) {
    set_shifted(intervals);
    const auto result = fixture.Detect(detector);
    ASSERT_TRUE(result.entry_path_ready) << intervals;
    EXPECT_DOUBLE_EQ(first.entry_center_x, result.entry_center_x);
    EXPECT_DOUBLE_EQ(first.entry_center_y, result.entry_center_y);
    EXPECT_STREQ("none", detail::ValidateReferenceLocalCurvature(
        result.generated_centerline, result.narrow_end_s, 0.5));
    // Single-point observations reuse the same validated geometry, rather
    // than refreshing or regenerating a seam in the history-only branch.
    set_shifted(0);
    const auto held = fixture.Detect(detector);
    ASSERT_TRUE(held.entry_path_ready);
    EXPECT_STREQ("none", detail::ValidateReferenceLocalCurvature(
        held.generated_centerline, held.narrow_end_s, 0.5));
  }
}

TEST(NarrowStabilityTest, ShortSegmentsAndFloatingPointBoundary) {
  for (int intervals : {0, 1, 2, 3, 4}) {
    StabilityFixture fixture;
    fixture.config.enter_confirm_frames = 1;
    fixture.SetCorridor(10.0, intervals);
    SliceBasedNarrowPassageDetector detector(fixture.config);
    EXPECT_EQ(intervals >= 2, fixture.Detect(detector).is_narrow_passage);
  }
  for (double minimum : {0.3, 0.5, 1.0}) {
    StabilityFixture fixture;
    fixture.config.min_narrow_length = minimum;
    fixture.config.slice_resolution = 0.1;
    fixture.config.enter_confirm_frames = 1;
    fixture.SetCorridor(10.0, static_cast<int>(minimum * 10));
    SliceBasedNarrowPassageDetector detector(fixture.config);
    const auto result = fixture.Detect(detector);
    EXPECT_TRUE(result.is_narrow_passage);
    EXPECT_NEAR(minimum, result.narrow_length, 1e-6);
  }
}

TEST(NarrowStabilityTest, ShortCandidateCannotAccumulateEntryConfirmation) {
  StabilityFixture fixture;
  fixture.SetCorridor(10.0, 1);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  for (int i = 0; i < 8; ++i) {
    EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  }
  fixture.SetCorridor(10.0, 2);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, ConfirmedShortCandidateGeneratesAndResetsExitCount) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
  fixture.SetCorridor(10.0, 1);
  for (int cycle = 0; cycle < 2; ++cycle) {
    for (int i = 0; i < 4; ++i) {
      const auto missing = fixture.Missing(detector);
      EXPECT_TRUE(missing.is_narrow_passage);
      EXPECT_TRUE(missing.generated_centerline.empty());
    }
    const auto short_candidate = fixture.Detect(detector);
    EXPECT_TRUE(short_candidate.is_narrow_passage);
    EXPECT_NEAR(0.2, short_candidate.narrow_length, 1e-6);
    EXPECT_TRUE(short_candidate.entry_path_ready);
    EXPECT_FALSE(short_candidate.generated_centerline.empty());
    EXPECT_EQ(3, short_candidate.entry_observation_frames);
  }
  for (int i = 0; i < 4; ++i) EXPECT_TRUE(fixture.Missing(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Missing(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, RealZeroLengthBottleneckHoldsWithoutAgeLimit) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).is_narrow_passage);
  fixture.SetCorridor(10.0, 0);
  for (int i = 0; i < 120; ++i) {
    const auto result = fixture.Detect(detector);
    EXPECT_TRUE(result.is_narrow_passage);
    EXPECT_TRUE(result.entry_path_ready) << "age=" << i + 1;
    EXPECT_FALSE(result.generated_centerline.empty());
    EXPECT_EQ(0, result.entry_observation_frames);
  }
  for (int i = 0; i < 4; ++i) EXPECT_TRUE(fixture.Missing(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
  for (int i = 0; i < 4; ++i) EXPECT_TRUE(fixture.Missing(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Missing(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, ZeroLengthReusesValidatedHistoryAndPositiveEvidenceRecovers) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  const auto original = fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  for (int cycle = 0; cycle < 3; ++cycle) {
    fixture.SetCorridor(10.0, 0);
    const auto held = fixture.Detect(detector);
    ASSERT_TRUE(held.entry_path_ready);
    EXPECT_EQ(0, held.entry_observation_frames);
    ASSERT_EQ(original.generated_centerline.size(), held.generated_centerline.size());
    EXPECT_EQ(held.generated_centerline.size(), held.channel_profile_s.size());
    for (size_t i = 0; i < held.generated_centerline.size(); ++i) {
      EXPECT_DOUBLE_EQ(original.generated_centerline[i].x, held.generated_centerline[i].x);
      EXPECT_DOUBLE_EQ(original.generated_centerline[i].y, held.generated_centerline[i].y);
    }
    fixture.SetCorridor();
    const auto recovered = fixture.Detect(detector);
    ASSERT_TRUE(recovered.entry_path_ready);
    EXPECT_DOUBLE_EQ(original.entry_center_x, recovered.entry_center_x);
    EXPECT_DOUBLE_EQ(original.entry_path_start_s, recovered.entry_path_start_s);
  }
}

TEST(NarrowStabilityTest, ZeroLengthHistoryRejectsUnavailableCoverageAndUnknownCells) {
  for (int invalid = 0; invalid < 3; ++invalid) {
    StabilityFixture fixture;
    fixture.config.centerline_history_max_hold_frames = 1;
    SliceBasedNarrowPassageDetector detector(fixture.config);
    fixture.Detect(detector);
    fixture.Detect(detector);
    ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
    fixture.SetCorridor(10.0, 0);
    for (int i = 0; i < 5; ++i) ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
    if (invalid == 0) fixture.map.width = 0;
    if (invalid == 1) fixture.map.origin.x = 30.0;
    if (invalid == 2) fixture.map.occupancy_grid.assign(50000, -1);
    const auto held = fixture.Detect(detector);
    EXPECT_TRUE(held.is_narrow_passage);
    EXPECT_FALSE(held.entry_path_ready);
  }
}

TEST(NarrowStabilityTest, ZeroLengthReuseReprojectsRollingStationsWithoutMovingGate) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  const auto original = fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  for (auto& point : fixture.route.local_reference_points) point.s -= 3.0;
  fixture.route.matched_s -= 3.0;
  fixture.SetCorridor(10.0, 0);
  const auto held = fixture.Detect(detector);
  ASSERT_TRUE(held.entry_path_ready);
  EXPECT_DOUBLE_EQ(original.entry_center_x, held.entry_center_x);
  EXPECT_DOUBLE_EQ(original.entry_center_y, held.entry_center_y);
  EXPECT_NEAR(original.entry_s - 3.0, held.entry_s, 1e-6);
  EXPECT_NEAR(original.entry_path_start_s - 3.0, held.entry_path_start_s, 1e-6);
  EXPECT_NEAR(original.narrow_start_s - 3.0, held.narrow_start_s, 1e-6);
  EXPECT_EQ(held.generated_centerline.size(), held.channel_profile_s.size());
}

TEST(NarrowStabilityTest, PassedHistoryPrefixIsClippedAlongOriginalCurve) {
  StabilityFixture fixture;
  for (auto& cell : fixture.map.occupied_cells) cell.y += 0.4;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  const auto original = fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  fixture.route.local_reference_points.erase(fixture.route.local_reference_points.begin(),
      fixture.route.local_reference_points.begin() + 31);  // New front at 3.1 m.
  fixture.vehicle.x = fixture.route.matched_s = 6.1;
  fixture.SetCorridor(10.0, 0);
  for (auto& cell : fixture.map.occupied_cells) cell.y += 0.4;
  const auto held = fixture.Detect(detector);
  ASSERT_TRUE(held.entry_path_ready);
  EXPECT_NEAR(3.1, held.generated_centerline.front().s, 1e-6);
  const auto& a = original.generated_centerline[0];
  const auto& b = original.generated_centerline[1];
  const double y = a.y + (3.1 - a.s) / (b.s - a.s) * (b.y - a.y);
  EXPECT_NEAR(y, held.generated_centerline.front().y, 1e-7);
  EXPECT_GT(held.generated_centerline.front().y, 0.0);
  EXPECT_DOUBLE_EQ(original.entry_center_x, held.entry_center_x);
}

TEST(NarrowStabilityTest, RequiredRearHistoryCannotBeClippedAway) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
  fixture.route.local_reference_points.erase(fixture.route.local_reference_points.begin(),
      fixture.route.local_reference_points.begin() + 31);
  fixture.vehicle.x = fixture.route.matched_s = 3.2;
  fixture.SetCorridor(10.0, 0);
  const auto held = fixture.Detect(detector);
  EXPECT_TRUE(held.is_narrow_passage);
  EXPECT_FALSE(held.entry_path_ready);
}

TEST(NarrowStabilityTest, TerminalSamplingSurvivesPhaseChangeAndChecksNewObstacle) {
  StabilityFixture fixture;
  fixture.config.centerline_exit_hold_length = 6.0;  // Deliberately reach route end.
  auto& route = fixture.route.local_reference_points;
  route.erase(std::remove_if(route.begin(), route.end(),
      [](const PathPoint& point) { return point.s > 17.6 + 1e-6; }), route.end());
  PathPoint end;
  end.x = end.s = 17.65;
  route.push_back(end);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  const auto original = fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  EXPECT_NEAR(17.65, original.generated_centerline.back().s, 1e-6);
  route.erase(route.begin());  // Shift the 0.2 m sampling phase by 0.1 m.
  fixture.SetCorridor(10.2, 0);
  const auto held = fixture.Detect(detector);
  ASSERT_TRUE(held.entry_path_ready);
  EXPECT_NEAR(17.65, held.generated_centerline.back().s, 1e-6);
  ObstacleMapCell intruder;
  intruder.has_world_position = intruder.occupied = true;
  intruder.occupancy_probability = 1.0;
  intruder.x = 17.65;
  intruder.y = 0.5;
  fixture.map.occupied_cells.push_back(intruder);
  EXPECT_FALSE(fixture.Detect(detector).entry_path_ready);
}

TEST(NarrowStabilityTest, HistoryLateralInterpolationUsesActualStationsWithoutExtrapolation) {
  std::vector<PathPoint> history(3);
  history[0].s = 17.4; history[0].l = -0.5;
  history[1].s = 17.6; history[1].l = -0.4;
  history[2].s = 17.695440373; history[2].l = -0.3;
  double lateral = 0.0;
  ASSERT_TRUE(detail::InterpolateReferenceL(history, 17.695440373, &lateral));
  EXPECT_DOUBLE_EQ(-0.3, lateral);
  ASSERT_TRUE(detail::InterpolateReferenceL(history, 0.5 * (17.6 + 17.695440373), &lateral));
  EXPECT_NEAR(-0.35, lateral, 1e-12);
  ASSERT_TRUE(detail::InterpolateReferenceL(history, 17.5, &lateral));
  EXPECT_NEAR(-0.45, lateral, 1e-12);
  EXPECT_FALSE(detail::InterpolateReferenceL(history, 17.399, &lateral));
  EXPECT_FALSE(detail::InterpolateReferenceL(history, 17.696, &lateral));
}

TEST(NarrowStabilityTest, GeometryRejectsIncreasingLabelsAtRepeatedWorldStation) {
  std::vector<PathPoint> route(2);
  route[1].x = route[1].s = 2.0;
  std::vector<PathPoint> path(3);
  path[0].x = path[0].s = 1.4;
  path[1].x = path[1].s = 1.6;
  path[2].s = 1.695440373;
  path[2].x = 1.6;  // Old BLEND placed the terminal point at the prior slice.
  path[2].y = path[2].l = 0.0042;
  std::vector<PathPoint> projected;
  EXPECT_STREQ("reference_station_mismatch",
      detail::ProjectAndValidateReferenceGeometry(path, route, 0.2, true, &projected));
  EXPECT_STREQ("reference_discontinuous_or_unordered",
      detail::ProjectAndValidateReferenceGeometry(path, route, 0.2, false, &projected));
  path[2].x = path[2].s;
  EXPECT_STREQ("none",
      detail::ProjectAndValidateReferenceGeometry(path, route, 0.2, true, &projected));
  path[2].l += 0.1;
  EXPECT_STREQ("reference_lateral_mismatch",
      detail::ProjectAndValidateReferenceGeometry(path, route, 0.2, true, &projected));
}

TEST(NarrowStabilityTest, KeepAndBlendPreserveShortTerminalIntervalAcrossZeroLengthReuse) {
  for (double keep_threshold : {10.0, 0.01}) {
    StabilityFixture fixture;
    fixture.config.centerline_exit_hold_length = 6.0;  // Exercise a clipped tail.
    fixture.config.centerline_history_keep_threshold = keep_threshold;
    fixture.config.centerline_history_max_hold_frames = 100;
    auto& route = fixture.route.local_reference_points;
    route.erase(std::remove_if(route.begin(), route.end(),
        [](const PathPoint& point) { return point.s > 17.6 + 1e-6; }), route.end());
    PathPoint end;
    end.x = end.s = 17.695440373;
    route.push_back(end);
    const auto set_corridor = [&](int intervals) {
      fixture.SetCorridor(10.0, intervals);
      for (auto& cell : fixture.map.occupied_cells) cell.y += 0.35;
    };
    set_corridor(4);
    ReferenceDiagnostics diagnostics;
    SliceBasedNarrowPassageDetector detector(fixture.config);
    fixture.Detect(detector);
    fixture.Detect(detector);
    const auto original = fixture.Detect(detector);
    ASSERT_TRUE(original.entry_path_ready);
    for (int cycle = 0; cycle < 4; ++cycle) {
      set_corridor(4);
      diagnostics.Clear();
      const auto current = fixture.Detect(detector);
      ASSERT_TRUE(current.entry_path_ready);
      EXPECT_TRUE(diagnostics.Contains(keep_threshold > 1.0 ? "HISTORY_KEEP" : "HISTORY_BLEND"));
      ASSERT_GE(current.generated_centerline.size(), 2u);
      const auto& tail = current.generated_centerline.back();
      const auto& prior = current.generated_centerline[current.generated_centerline.size() - 2];
      EXPECT_NEAR(17.6, prior.s, 1e-6);
      EXPECT_NEAR(17.695440373, tail.s, 1e-6);
      // Independent straight-route coordinate check: labelled s must equal x.
      for (const auto& point : current.generated_centerline) {
        EXPECT_NEAR(point.s, point.x, 1e-5);
        EXPECT_NEAR(point.l, point.y, 1e-5);
      }
      EXPECT_NEAR(tail.s - prior.s, tail.x - prior.x, 1e-6);
      EXPECT_DOUBLE_EQ(original.entry_center_x, current.entry_center_x);
      EXPECT_DOUBLE_EQ(original.entry_center_y, current.entry_center_y);
      set_corridor(0);
      const auto held = fixture.Detect(detector);
      ASSERT_TRUE(held.entry_path_ready);
      EXPECT_EQ(0, held.entry_observation_frames);
      ASSERT_EQ(current.generated_centerline.size(), held.generated_centerline.size());
      for (size_t i = 0; i < held.generated_centerline.size(); ++i) {
        EXPECT_DOUBLE_EQ(current.generated_centerline[i].x, held.generated_centerline[i].x);
        EXPECT_DOUBLE_EQ(current.generated_centerline[i].y, held.generated_centerline[i].y);
      }
    }
  }
}

TEST(NarrowStabilityTest, ConfirmedPhysicalFacesSurviveNearFieldWithoutTrackedObject) {
  StabilityFixture fixture;
  const auto initial_cells = fixture.map.occupied_cells;
  for (auto cell : initial_cells) {
    cell.x += 0.025;
    fixture.map.occupied_cells.push_back(cell);
  }
  ObstacleInfo unrelated;
  unrelated.obstacle_pose.x = unrelated.obstacle_pose.y = 50.0;
  const std::vector<ObstacleInfo> obstacles{unrelated};
  SliceBasedNarrowPassageDetector detector(fixture.config);
  for (int i = 0; i < 3; ++i)
    detector.Detect(fixture.vehicle, fixture.route, fixture.road, MapElementContext(),
                    fixture.map, obstacles);
  fixture.vehicle.x = fixture.route.matched_s = 8.0;
  for (int i = 0; i < 8; ++i) {
    const auto result = detector.Detect(fixture.vehicle, fixture.route, fixture.road,
                                       MapElementContext(), fixture.map, obstacles);
    EXPECT_TRUE(result.is_narrow_passage);
    EXPECT_TRUE(result.entry_path_ready);
    EXPECT_GT(result.narrow_length, 0.3);
  }
}

TEST(NarrowStabilityTest, NearFieldProtectionCannotCreateSceneOrProtectUnrelatedReturns) {
  for (int mode = 0; mode < 4; ++mode) {
    StabilityFixture fixture;
    const auto initial_cells = fixture.map.occupied_cells;
    for (auto cell : initial_cells) {
      cell.x += 0.025;
      fixture.map.occupied_cells.push_back(cell);
    }
    ObstacleInfo unrelated;
    unrelated.obstacle_pose.x = unrelated.obstacle_pose.y = 50.0;
    const std::vector<ObstacleInfo> obstacles{unrelated};
    SliceBasedNarrowPassageDetector detector(fixture.config);
    if (mode != 0) for (int i = 0; i < 3; ++i)
      detector.Detect(fixture.vehicle, fixture.route, fixture.road, MapElementContext(),
                      fixture.map, obstacles);
    fixture.vehicle.x = fixture.route.matched_s = 8.0;
    if (mode == 1) for (auto& cell : fixture.map.occupied_cells) cell.y *= 1.5;
    if (mode == 2) fixture.map.occupied_cells = initial_cells;  // One return per slice.
    if (mode == 3) for (auto& cell : fixture.map.occupied_cells) cell.x -= 1.0;
    NarrowPassageInfo result;
    for (int i = 0; i < 6; ++i)
      result = detector.Detect(fixture.vehicle, fixture.route, fixture.road,
                               MapElementContext(), fixture.map, obstacles);
    EXPECT_FALSE(result.is_narrow_passage) << "mode=" << mode;
    EXPECT_FALSE(result.entry_path_ready) << "mode=" << mode;
  }
}

TEST(NarrowStabilityTest, ZeroLengthHistoryRejectsNewIntrusionOutsidePinch) {
  StabilityFixture fixture;
  fixture.config.centerline_history_max_hold_frames = 1;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
  fixture.SetCorridor(10.0, 0);
  for (int i = 0; i < 5; ++i) ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
  ObstacleMapCell intruder;
  intruder.has_world_position = intruder.occupied = true;
  intruder.occupancy_probability = 1.0;
  intruder.x = 14.0;
  intruder.y = 0.5;
  fixture.map.occupied_cells.push_back(intruder);
  const auto held = fixture.Detect(detector);
  EXPECT_TRUE(held.is_narrow_passage);
  EXPECT_FALSE(held.entry_path_ready);
  EXPECT_TRUE(held.generated_centerline.empty());
}

TEST(NarrowStabilityTest, ZeroLengthReuseDoesNotRefreshHistoryAge) {
  StabilityFixture fixture;
  fixture.config.centerline_history_max_hold_frames = 3;
  ReferenceDiagnostics diagnostics;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  const auto original = fixture.Detect(detector);
  ASSERT_TRUE(original.entry_path_ready);
  fixture.SetCorridor(10.0, 0);
  for (int age = 1; age <= 5; ++age) {
    diagnostics.Clear();
    const auto held = fixture.Detect(detector);
    ASSERT_TRUE(held.entry_path_ready);
    EXPECT_EQ(0, held.entry_observation_frames);
    EXPECT_TRUE(diagnostics.Contains("history_reused=1 history_age_frames=" + std::to_string(age)));
  }
  fixture.SetCorridor();
  diagnostics.Clear();
  const auto refreshed = fixture.Detect(detector);
  ASSERT_TRUE(refreshed.entry_path_ready);
  EXPECT_TRUE(diagnostics.Contains("history_age_frames=6"));
  EXPECT_TRUE(diagnostics.Contains("history_reused=0 history_age_frames=0 history_refresh_due=1 history_refresh_succeeded=1"));
  EXPECT_DOUBLE_EQ(original.entry_center_x, refreshed.entry_center_x);
  EXPECT_DOUBLE_EQ(original.entry_center_y, refreshed.entry_center_y);
  EXPECT_DOUBLE_EQ(original.entry_path_start_s, refreshed.entry_path_start_s);
  fixture.SetCorridor(10.0, 0);
  diagnostics.Clear();
  EXPECT_TRUE(fixture.Detect(detector).entry_path_ready);
  EXPECT_TRUE(diagnostics.Contains("history_reused=1 history_age_frames=1"));
}

TEST(NarrowStabilityTest, PositiveReferenceRefreshesAtConfiguredAge) {
  for (int limit : {1, 3}) {
    StabilityFixture fixture;
    fixture.config.centerline_history_max_hold_frames = limit;
    ReferenceDiagnostics diagnostics;
    SliceBasedNarrowPassageDetector detector(fixture.config);
    fixture.Detect(detector);
    fixture.Detect(detector);
    ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
    for (int cycle = 0; cycle < 2; ++cycle) {
      for (int age = 1; age <= limit; ++age) {
        diagnostics.Clear();
        ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
        if (age < limit) {
          EXPECT_TRUE(diagnostics.Contains("HISTORY_KEEP"));
          EXPECT_TRUE(diagnostics.Contains("history_reused=1 history_age_frames=" +
              std::to_string(age) + " history_refresh_due=0 history_refresh_succeeded=0"));
        } else {
          EXPECT_TRUE(diagnostics.Contains("history_reused=0 history_age_frames=0 history_refresh_due=1 history_refresh_succeeded=1"));
          EXPECT_FALSE(diagnostics.Contains("HISTORY_KEEP"));
          EXPECT_FALSE(diagnostics.Contains("HISTORY_BLEND"));
        }
      }
    }
  }
}

TEST(NarrowStabilityTest, PositiveRecoveryCannotKeepOrBlendThroughNewIntrusion) {
  StabilityFixture fixture;
  fixture.config.centerline_history_max_hold_frames = 1;
  ReferenceDiagnostics diagnostics;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).entry_path_ready);
  ObstacleMapCell intruder;
  intruder.has_world_position = intruder.occupied = true;
  intruder.occupancy_probability = 1.0;
  intruder.x = 14.0;
  intruder.y = 0.95;  // One observed point, only 5 cm inside required clearance.
  fixture.map.occupied_cells.push_back(intruder);
  diagnostics.Clear();
  const auto changed = fixture.Detect(detector);
  EXPECT_TRUE(changed.is_narrow_passage);
  EXPECT_TRUE(diagnostics.Contains("reference_validation_result=reference_current_boundary_intrusion"));
  // A constrained replacement may now move away from the intruder. It must
  // never reuse the invalid history, and every emitted point must respect
  // the measured body-clearance interval.
  EXPECT_TRUE(diagnostics.Contains("history_reused=0"));
  if (changed.entry_path_ready) {
    ASSERT_FALSE(changed.generated_centerline.empty());
    for (size_t i = 0; i < changed.generated_centerline.size(); ++i) {
      const auto& p = changed.generated_centerline[i];
      if (p.s < changed.entry_s) continue;
      EXPECT_LE(p.l + 0.5*changed.geometry_required_width,
                changed.channel_profile_left_width[i] + 1e-6);
      EXPECT_GE(p.l - 0.5*changed.geometry_required_width,
                -changed.channel_profile_right_width[i] - 1e-6);
    }
    double l = 0.0;
    ASSERT_TRUE(detail::InterpolateReferenceL(changed.generated_centerline, 14.0, &l));
    EXPECT_LE(l + 0.5*fixture.vehicle.vehicle_width + 0.05, intruder.y);
  } else {
    EXPECT_TRUE(changed.generated_centerline.empty());
  }
}

TEST(NarrowStabilityTest, UnrelatedZeroLengthBottleneckDoesNotHoldPassage) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).is_narrow_passage);
  fixture.SetCorridor(20.0, 0);
  for (int i = 0; i < 4; ++i) EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, ZeroLengthBottleneckReportsCurrentBlockage) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).is_narrow_passage);
  fixture.SetCorridor(10.0, 0, 0.9);
  const auto result = fixture.Detect(detector);
  EXPECT_TRUE(result.is_narrow_passage);
  EXPECT_FALSE(result.geometry_passable);
  EXPECT_FALSE(result.passable);
  EXPECT_TRUE(result.need_stop);
  EXPECT_TRUE(result.generated_centerline.empty());
}

TEST(NarrowStabilityTest, UnrelatedShortCandidateCannotInheritConfirmation) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).is_narrow_passage);
  fixture.SetCorridor(20.0, 1);
  for (int i = 0; i < 5; ++i) {
    const auto result = fixture.Detect(detector);
    // Old scene may debounce exit, but never publish the unrelated short
    // candidate or let it inherit the old entrance/reference.
    EXPECT_EQ(i<fixture.config.exit_confirm_frames-1,result.is_narrow_passage);
    EXPECT_FALSE(result.entry_path_ready);
  }
}

TEST(NarrowStabilityTest, ClassificationLengthDoesNotFollowAdmissionLength) {
  StabilityFixture fixture;
  fixture.config.enter_confirm_frames = 1;
  fixture.SetCorridor(10.0, 6);
  SliceBasedNarrowPassageDetector detector(fixture.config);
  EXPECT_EQ(NarrowReason::SCATTERED_OBSTACLE_NARROW, fixture.Detect(detector).narrow_reason);
  fixture.config.short_segment_classification_length = 1.0;
  SliceBasedNarrowPassageDetector configured(fixture.config);
  EXPECT_EQ(NarrowReason::CONTINUOUS_OBSTACLE_NARROW, fixture.Detect(configured).narrow_reason);
}

TEST(NarrowStabilityTest, FiveMissingFramesPauseEntryAndDoNotConfirmEntrance) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  for (int i = 0; i < 5; ++i) EXPECT_FALSE(fixture.Missing(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  fixture.Missing(detector);
  const auto third = fixture.Detect(detector);
  EXPECT_TRUE(third.is_narrow_passage);
  EXPECT_EQ(1, third.entry_observation_frames);
  EXPECT_FALSE(third.entry_path_ready);
}

TEST(NarrowStabilityTest, SixthMissingFrameClearsCandidate) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  for (int i = 0; i < 6; ++i) EXPECT_FALSE(fixture.Missing(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, EntryCountAndMissingLimitAreConfigurable) {
  StabilityFixture fixture;
  fixture.config.enter_confirm_frames = 2;
  fixture.config.enter_max_missing_frames = 0;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  fixture.Missing(detector);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, DifferentSegmentsCannotShareConfirmationCount) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  fixture.SetCorridor(20.0);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, RouteIdAndGeometryChangesResetPendingEvidence) {
  for (bool change_id : {true, false}) {
    StabilityFixture fixture;
    SliceBasedNarrowPassageDetector detector(fixture.config);
    fixture.Detect(detector);
    fixture.Detect(detector);
    if (change_id) fixture.route.global_path_id = "another_route";
    else {
      for (auto& point : fixture.route.local_reference_points) point.y += 2.0;
      for (auto& cell : fixture.map.occupied_cells) cell.y += 2.0;
      fixture.vehicle.y += 2.0;
    }
    EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
    EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
    EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
  }
}

TEST(NarrowStabilityTest, RollingStationOriginPreservesWorldAssociation) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  for (auto& point : fixture.route.local_reference_points) point.s -= 3.0;
  fixture.route.matched_s = 0.0;
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, ExplicitObservedFreeSpaceClearsPendingCandidate) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  fixture.map.width = 400;
  fixture.map.height = 100;
  fixture.map.resolution = 0.1;
  fixture.map.origin.y = -5.0;
  fixture.map.occupancy_grid.assign(40000, 0);
  EXPECT_FALSE(fixture.Missing(detector).is_narrow_passage);
  fixture.map.occupancy_grid.clear();
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_FALSE(fixture.Detect(detector).is_narrow_passage);
  EXPECT_TRUE(fixture.Detect(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, HeldBoundariesExpireAndNeverBecomeNewObservations) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  const auto observed = fixture.Detect(detector);
  for (int i = 0; i < 3; ++i) {
    const auto held = fixture.Missing(detector);
    EXPECT_FALSE(held.is_narrow_passage);
    EXPECT_FALSE(held.entry_path_ready);
    EXPECT_NEAR(observed.available_width, held.available_width, 1e-6);
  }
  const auto expired = fixture.Missing(detector);
  EXPECT_NEAR(6.0, expired.available_width, 1e-6);
  EXPECT_FALSE(expired.is_narrow_passage);
}

TEST(NarrowStabilityTest, ConfirmedExitUsesItsOwnConsecutiveFrameLimit) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Detect(detector);
  ASSERT_TRUE(fixture.Detect(detector).is_narrow_passage);
  fixture.map.width = 400;
  fixture.map.height = 100;
  fixture.map.resolution = 0.1;
  fixture.map.origin.y = -5.0;
  fixture.map.occupancy_grid.assign(40000, 0);
  for (int i = 0; i < 4; ++i) {
    const auto missing = fixture.Missing(detector);
    EXPECT_TRUE(missing.is_narrow_passage);
    EXPECT_FALSE(missing.entry_path_ready);
    EXPECT_TRUE(missing.generated_centerline.empty());
  }
  EXPECT_FALSE(fixture.Missing(detector).is_narrow_passage);
}

TEST(NarrowStabilityTest, CurrentTighterObstaclesOverrideBoundaryHistory) {
  StabilityFixture fixture;
  SliceBasedNarrowPassageDetector detector(fixture.config);
  fixture.Detect(detector);
  fixture.Missing(detector);
  fixture.SetCorridor(10.0, 4, 0.7);
  const auto blocked = fixture.Detect(detector);
  EXPECT_FALSE(blocked.passable);
  EXPECT_TRUE(blocked.need_stop);
  EXPECT_LT(blocked.available_width, blocked.vehicle_required_width);
}
}  // namespace
}  // namespace local_decision
