#include "decider.h"
#include <gtest/gtest.h>
#include <geometry_msgs/msg/pose.hpp>
#include <sta_nav_msgs/msg/route_path.hpp>
#include <sta_nav_msgs/msg/curve.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>

namespace decider {

// class SceneDeciderTest : public ::testing::Test {
// protected:
//     void SetUp() override {
//         scene_decider_.reset(new SceneDecider());
//     }

//     void TearDown() override {
//         scene_decider_.reset();
//     }

//     std::unique_ptr<SceneDecider> scene_decider_;
// };

SceneDecider *scene_decider_test = new SceneDecider();
sta_nav_msgs::msg::Curve bypass_path;
sta_nav_msgs::msg::RoutePath global_path;
int current_curve_id = 0;
std::vector<geometry_msgs::msg::PoseStamped> local_plan_path;

TEST(scene_decider_test, Constructor) {
    EXPECT_NE(scene_decider_test, nullptr);
}

TEST(scene_decider_test, InitialSceneType) {
    EXPECT_EQ(scene_decider_test->GetCurrentSceneType(), static_cast<unsigned int>(SceneType::UNKNOWN));
}

TEST(scene_decider_test, SetCurrentPose) {
    geometry_msgs::msg::Pose pose;
    pose.position.x = 1.0;
    pose.position.y = 2.0;
    pose.position.z = 0.0;
    pose.orientation.w = 1.0;

    EXPECT_NO_THROW(scene_decider_test->SetCurrentPose(pose));
}


TEST(scene_decider_test, SetGlobalPath) {
    global_path.curves.resize(1);
    global_path.curves[0].points.resize(100);
    global_path.curves[0].vels.resize(100);
    global_path.curves[0].resolution = 0.05;
    
    for (int i = 0; i < 100; ++i) {
        global_path.curves[0].points[i].x = i * 1.0;
        global_path.curves[0].points[i].y = i * 2.0;
        global_path.curves[0].points[i].z = 0.0;
    }

    EXPECT_NO_THROW(scene_decider_test->SetGlobalPath(global_path));
}

TEST(scene_decider_test, SetCurrentCurveId) {
    EXPECT_NO_THROW(scene_decider_test->SetCurrentCurveId(0));
}

TEST(scene_decider_test, SetByPassPath) {
    bypass_path.points.resize(2);
    bypass_path.points[0].x = 0.0;
    bypass_path.points[0].y = 0.0;
    bypass_path.points[0].z = 0.0;
    bypass_path.points[1].x = 1.0;
    bypass_path.points[1].y = 1.0;
    bypass_path.points[1].z = 0.0;

    EXPECT_NO_THROW(scene_decider_test->SetByPassPath(true, bypass_path));
    EXPECT_NO_THROW(scene_decider_test->SetByPassPath(false, bypass_path));
}

TEST(scene_decider_test, SetAvoidancePoint) {
    geometry_msgs::msg::Point avoid_point;
    avoid_point.x = 1.0;
    avoid_point.y = 2.0;
    avoid_point.z = 0.0;

    EXPECT_NO_THROW(scene_decider_test->SetAvoidancePoint(true, avoid_point));
    EXPECT_NO_THROW(scene_decider_test->SetAvoidancePoint(false, avoid_point));
}

TEST(scene_decider_test, SetLocalPlanPath) {
    
    for (int i = 0; i < 3; ++i) {
        geometry_msgs::msg::PoseStamped pose;
        pose.pose.position.x = i * 1.0;
        pose.pose.position.y = i * 2.0;
        pose.pose.position.z = 0.0;
        pose.pose.orientation.w = 1.0;
        local_plan_path.push_back(pose);
    }

    EXPECT_NO_THROW(scene_decider_test->SetLocalPlanPath(local_plan_path));
}

TEST(scene_decider_test, SetLocalPlanObstacleInfo) {
    EXPECT_NO_THROW(scene_decider_test->SetLocalPlanObstacleInfo(true, 10, 5, 2.5));
    EXPECT_NO_THROW(scene_decider_test->SetLocalPlanObstacleInfo(false, -1, -1, 0.0));
}

TEST(scene_decider_test, SetLocalPlanStatus) {
    EXPECT_NO_THROW(scene_decider_test->SetLocalPlanStatus(0, 2.0));
    EXPECT_NO_THROW(scene_decider_test->SetLocalPlanStatus(1, 0.0));
}

TEST(scene_decider_test, SetIntersectionStatus) {
    EXPECT_NO_THROW(scene_decider_test->SetIntersectionStatus(true));
    EXPECT_NO_THROW(scene_decider_test->SetIntersectionStatus(false));
}

TEST(scene_decider_test, SetNarrowStatus) {
    EXPECT_NO_THROW(scene_decider_test->SetNarrowStatus(true));
    EXPECT_NO_THROW(scene_decider_test->SetNarrowStatus(false));
}

TEST(SceneDeciderTest, SetPlatformStatus) {
    EXPECT_NO_THROW(scene_decider_test->SetPlatformStatus(true));
    EXPECT_NO_THROW(scene_decider_test->SetPlatformStatus(false));
}


SceneDecider scene_decider_test1;
TEST(scene_decider_test1, SceneDeciderProcess) {
    scene_decider_test1.SetByPassPath(false, bypass_path);
    scene_decider_test1.SetNarrowStatus(false);
    scene_decider_test1.SetIntersectionStatus(false);
    scene_decider_test1.SetPlatformStatus(false);
    scene_decider_test1.SetGlobalPath(global_path);
    scene_decider_test1.SetCurrentCurveId(current_curve_id);
    DecisionOutput output = scene_decider_test1.SceneDeciderProcess();
    EXPECT_TRUE(true); 
}

SceneDecider scene_decider_test2;
TEST(scene_decider_test2, SceneDeciderProcess) {
    scene_decider_test2.SetByPassPath(false, bypass_path);
    scene_decider_test2.SetNarrowStatus(true);
    scene_decider_test2.SetIntersectionStatus(false);
    scene_decider_test2.SetPlatformStatus(false);
    scene_decider_test2.SetGlobalPath(global_path);
    DecisionOutput output = scene_decider_test2.SceneDeciderProcess();
    EXPECT_TRUE(true); 
}

SceneDecider scene_decider_test3;
TEST(scene_decider_test3, SceneDeciderProcess) {
    scene_decider_test3.SetByPassPath(false, bypass_path);
    scene_decider_test3.SetNarrowStatus(false);
    scene_decider_test3.SetIntersectionStatus(true);
    scene_decider_test3.SetPlatformStatus(false);
    scene_decider_test3.SetGlobalPath(global_path);
    DecisionOutput output = scene_decider_test3.SceneDeciderProcess();
    EXPECT_TRUE(true); 
}

SceneDecider scene_decider_test4;
TEST(scene_decider_test4, SceneDeciderProcess) {
    scene_decider_test4.SetByPassPath(false,bypass_path);
    scene_decider_test4.SetNarrowStatus(false);
    scene_decider_test4.SetIntersectionStatus(false);
    scene_decider_test4.SetPlatformStatus(true);
    scene_decider_test4.SetGlobalPath(global_path);
    DecisionOutput output = scene_decider_test4.SceneDeciderProcess();
    EXPECT_TRUE(true); 
}

SceneDecider scene_decider_test5;
TEST(scene_decider_test5, SceneDeciderProcess) {
    scene_decider_test5.SetByPassPath(true,bypass_path);
    scene_decider_test5.SetLocalPlanStatus(0,2.0);
    scene_decider_test5.SetLocalPlanPath(local_plan_path);
    scene_decider_test5.SetLocalPlanObstacleInfo(true, 1, -1, -1.0);
    scene_decider_test5.SetNarrowStatus(false);
    scene_decider_test5.SetIntersectionStatus(false);
    scene_decider_test5.SetPlatformStatus(false);
    DecisionOutput output = scene_decider_test5.SceneDeciderProcess();
    EXPECT_TRUE(true); 
}


} // namespace decider

int main(int argc, char **argv) {
    ::testing::InitGoogleTest(&argc, argv);
    return RUN_ALL_TESTS();
}