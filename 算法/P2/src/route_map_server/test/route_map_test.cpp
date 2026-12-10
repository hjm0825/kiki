#include <gtest/gtest.h>
#include "route_map.h"
#include <cstdlib>
#include <fstream>

static std::string fixture(const char *name)
{
    return (std::filesystem::path(__FILE__).parent_path() / name).string();
}

class RouteMapTest : public ::testing::Test
{
protected:
    std::filesystem::path temporary_directory_;
    void SetUp() override
    {
        std::string pattern = (std::filesystem::temp_directory_path() / "et8-route-map-XXXXXX").string();
        char *directory = mkdtemp(pattern.data());
        ASSERT_NE(directory, nullptr);
        temporary_directory_ = directory;
    }

    void TearDown() override
    {
        // Only files created by this fixture, never the source map assets.
        if (!temporary_directory_.empty()) {
            std::filesystem::remove(temporary_directory_ / "temp.json");
            std::filesystem::remove(temporary_directory_ / "invalid.txt");
            std::filesystem::remove(temporary_directory_);
        }
    }
};

TEST_F(RouteMapTest, test1)
{
    RouteMap route_map1("test1", fixture("map1.json"));
    ASSERT_TRUE(route_map1.isLoaded()) << route_map1.getError();
    auto route1 = route_map1.getMapData().graph;
    ASSERT_EQ(route1.nodes.size(), 91u);
    
    for (auto node : route1.nodes)
    {
        if (node.id == "p_357")
        {
            EXPECT_EQ(node.point.x, 22.843);
            EXPECT_EQ(node.point.y, 7.355);
        }
    }
    for (auto edge : route1.edges)
    {
        if (edge.id == "l_211")
        {
            EXPECT_STREQ(edge.start_id.c_str(), "p_350");
            EXPECT_STREQ(edge.end_id.c_str(), "p_288");
            EXPECT_EQ(edge.limit.direct, 108);
            EXPECT_EQ(edge.limit.maxspeed, 2.0);
            EXPECT_EQ(edge.points.size(), 2);
            EXPECT_EQ(edge.points[0].x, 71.95);
            EXPECT_EQ(edge.points[0].y, 68.602);
            EXPECT_EQ(edge.points[1].x, 53.973);
            EXPECT_EQ(edge.points[1].y, 50.895);
        }
        if (edge.id == "b_97")
        {
            EXPECT_STREQ(edge.start_id.c_str(), "p_334");
            EXPECT_STREQ(edge.end_id.c_str(), "p_335");
            EXPECT_EQ(edge.limit.direct, 102);
            EXPECT_EQ(edge.limit.maxspeed, 1.0);
        }
    }

    EXPECT_STREQ(route_map1.getMapName().c_str(), "test1");
}

TEST_F(RouteMapTest, test2)
{
    RouteMap route_map2("test2", fixture("map2.json"));
    auto route2 = route_map2.getMapData().graph;
    EXPECT_EQ(route2.nodes.size(), 0);
    std::ofstream(temporary_directory_ / "invalid.txt") << "not JSON";
    RouteMap route_map3("test3", (temporary_directory_ / "invalid.txt").string());
    auto route3 = route_map3.getMapData().graph;
    EXPECT_EQ(route3.nodes.size(), 0);
}

TEST_F(RouteMapTest, test3)
{
    std::string map1 = fixture("map1.json");
    std::string map4 = fixture("map4.json");
    std::string temp = (temporary_directory_ / "temp.json").string();

    std::filesystem::remove(temp);
    RouteMap route_map4("test4", (temporary_directory_ / "temp.json").string());
    auto route4 = route_map4.getMapData().graph;
    EXPECT_EQ(route4.nodes.size(), 0);
    std::filesystem::copy_file(map1, temp, std::filesystem::copy_options::overwrite_existing);
    route_map4.checkFileChange();
    route4 = route_map4.getMapData().graph;
    EXPECT_EQ(route4.nodes.size(), 91);
    std::filesystem::copy_file(map4, temp, std::filesystem::copy_options::overwrite_existing);
    route_map4.checkFileChange();
    route4 = route_map4.getMapData().graph;
    EXPECT_EQ(route4.nodes.size(), 27);

}
