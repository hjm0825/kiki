#include <gtest/gtest.h>
#include "map_server.h"
#include <cstdlib>
#include <chrono>
#include <thread>

// Exercise the supported explicit-file startup and actual file reload.
// The former external cloudmap fixture required an absent developer deployment.
class MapServerTest : public ::testing::Test
{
protected:
    std::filesystem::path directory_;
    std::shared_ptr<MapServer> server_;
    std::shared_ptr<rclcpp::Node> client_node_;
    rclcpp::Client<route_map_srvs::srv::GetRouteMap>::SharedPtr client_;
    std::unique_ptr<rclcpp::executors::SingleThreadedExecutor> executor_;

    static std::filesystem::path fixture(const char *name)
    {
        return std::filesystem::path(__FILE__).parent_path() / name;
    }

    void SetUp() override
    {
        std::string pattern = (std::filesystem::temp_directory_path() / "et8-map-server-XXXXXX").string();
        char *directory = mkdtemp(pattern.data());
        ASSERT_NE(directory, nullptr);
        directory_ = directory;
        std::filesystem::copy_file(fixture("map1.json"), directory_ / "map.json");
        const std::string parameter = "map_file:=" + (directory_ / "map.json").string();
        const char *args[] = {"map_server_test", "--ros-args", "-p", parameter.c_str()};
        rclcpp::init(4, args);
        executor_ = std::make_unique<rclcpp::executors::SingleThreadedExecutor>();
        server_ = std::make_shared<MapServer>();
        client_node_ = std::make_shared<rclcpp::Node>("map_server_test_client");
        client_ = client_node_->create_client<route_map_srvs::srv::GetRouteMap>("/callroutemap");
        executor_->add_node(server_);
        executor_->add_node(client_node_);
    }

    void TearDown() override
    {
        if (server_) executor_->remove_node(server_);
        if (client_node_) executor_->remove_node(client_node_);
        client_.reset();
        server_.reset();
        client_node_.reset();
        executor_.reset();
        if (rclcpp::ok()) rclcpp::shutdown();
        if (!directory_.empty()) {
            std::filesystem::remove(directory_ / "map.json");
            std::filesystem::remove(directory_);
        }
    }

    size_t requestedNodeCount()
    {
        auto request = std::make_shared<route_map_srvs::srv::GetRouteMap::Request>();
        auto future = client_->async_send_request(request);
        const auto result = executor_->spin_until_future_complete(future, std::chrono::seconds(3));
        EXPECT_EQ(result, rclcpp::FutureReturnCode::SUCCESS);
        return result == rclcpp::FutureReturnCode::SUCCESS ? future.get()->routemap.nodes.size() : 0;
    }
};

TEST_F(MapServerTest, ExplicitFileLoadsAndActualFileReplacementReloads)
{
    ASSERT_TRUE(client_->wait_for_service(std::chrono::seconds(3)));
    ASSERT_EQ(requestedNodeCount(), 91u);
    const auto previous = std::filesystem::last_write_time(directory_ / "map.json");
    std::filesystem::copy_file(fixture("map4.json"), directory_ / "map.json",
                               std::filesystem::copy_options::overwrite_existing);
    std::filesystem::last_write_time(directory_ / "map.json", previous + std::chrono::seconds(1));
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(4);
    size_t count = 0;
    while (std::chrono::steady_clock::now() < deadline) {
        count = requestedNodeCount();
        if (count == 27u) break;
        executor_->spin_some();
        std::this_thread::sleep_for(std::chrono::milliseconds(25));
    }
    EXPECT_EQ(count, 27u);
}
