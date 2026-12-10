#include <local_path_planner/object_collision.h>
#include <tf2/utils.h>  // 新增：tf2工具函数

#include <cmath>     // 新增：数学函数
#include <iostream>  // 修改：保留标准输出
#include <glog/logging.h>
#include <iomanip>

namespace local_path_planner {
ObjectCollision::ObjectCollision() {
  // 修改：删除ROS1的NodeHandle初始化
  // 使用默认参数值
  vehicle_config_.robot_length = 1.2;
  vehicle_config_.first_width = 0.8;
  vehicle_config_.second_width = 0.8;
  vehicle_config_.robot_cg2back = 0.5;
  vehicle_config_.front_safe = 0.0;
  vehicle_config_.rear_safe = 0.0;
  vehicle_config_.lateral_safe = 0.0;

  grid_map_res_ = 0.1;
  foot_print_res_ = 0.8 * std::fabs(grid_map_res_);  // 修改：使用std::fabs

  // 修改：发布器在带节点的构造函数中初始化
  // 这里保持默认值
  reSetVehicleWidth();
}

// 新增：带节点的构造函数
ObjectCollision::ObjectCollision(std::shared_ptr<rclcpp::Node> node)
    : node_(node)  // 初始化节点指针
{
  // 从参数服务器获取参数
  if (node_) {
    // 修改：使用ROS2参数声明和获取
    node_->declare_parameter<double>("vehicle.chassis_length", 1.2);
    node_->declare_parameter<double>("vehicle.chassis_width", 0.8);
    node_->declare_parameter<double>("vehicle.chassis_2_width", 0.8);
    node_->declare_parameter<double>("vehicle.base_link2back", 0.5);
    node_->declare_parameter<double>("vehicle.front_safe", 0.0);
    node_->declare_parameter<double>("vehicle.rear_safe", 0.0);
    node_->declare_parameter<double>("vehicle.lateral_safe", 0.0);
    node_->declare_parameter<double>("gridmap_generator.grid_resolution", 0.1);

    vehicle_config_.robot_length =
        node_->get_parameter("vehicle.chassis_length").as_double();
    vehicle_config_.first_width =
        node_->get_parameter("vehicle.chassis_width").as_double();
    vehicle_config_.second_width =
        node_->get_parameter("vehicle.chassis_2_width").as_double();
    vehicle_config_.robot_cg2back =
        node_->get_parameter("vehicle.base_link2back").as_double();
    vehicle_config_.front_safe =
        node_->get_parameter("vehicle.front_safe").as_double();
    vehicle_config_.rear_safe =
        node_->get_parameter("vehicle.rear_safe").as_double();
    vehicle_config_.lateral_safe =
        node_->get_parameter("vehicle.lateral_safe").as_double();
    grid_map_res_ =
        node_->get_parameter("gridmap_generator.grid_resolution").as_double();

    // 创建发布器
    pub_footprint = node_->create_publisher<geometry_msgs::msg::PolygonStamped>(
        "foot_print", 1);  // 修改：使用create_publisher

    pub_footprint_obs =
        node_->create_publisher<geometry_msgs::msg::PolygonStamped>(
            "foot_print_obs", 1);

	LOG(INFO) << "ObjectCollision initialized with ROS2 node";
  }

  foot_print_res_ = 0.8 * std::fabs(grid_map_res_);  // 修改：使用std::fabs
  reSetVehicleWidth();
}

ObjectCollision::~ObjectCollision() {}

// robot footprint
void ObjectCollision::setFootprint() {
  footprint_full_.clear();
  footprint_front_.clear();
  footprint_rear_.clear();

  // ------ robot config ----
  const auto xfront = vehicle_config_.robot_length -
                      vehicle_config_.robot_cg2back +
                      vehicle_config_.front_safe;
  const auto xrear = vehicle_config_.robot_cg2back + vehicle_config_.rear_safe;
  const auto yhalf =
      0.5 * vehicle_config_.robot_width + vehicle_config_.lateral_safe;

  setFootprintFront(xfront, xrear, yhalf);
  setFootprintRear(xfront, xrear, yhalf);
  setFootprintFull(xfront, xrear, yhalf);
}

void ObjectCollision::setVehicleWidth() {
  vehicle_config_.robot_width = vehicle_config_.second_width;
  setFootprint();
}

void ObjectCollision::reSetVehicleWidth() {
  vehicle_config_.robot_width = vehicle_config_.first_width;
  setFootprint();
}

void ObjectCollision::setFootprintFront(const float& xfront, const float& xrear,
                                        const float& yhalf) {
  geometry_msgs::msg::Point pt;  // 修改：消息类型
  //  ------ down point ------
  for (unsigned int i = 0;; i++) {
    float point_x =
        0.1f * static_cast<float>(i) - xrear;  // 修改：使用static_cast
    if (point_x >= xfront) {
      break;
    }
    pt.x = point_x;
    pt.y = -yhalf;
    pt.z = 0.0;
    footprint_front_.push_back(pt);
  }

  //  ------ front point ------
  for (unsigned int i = 0;; i++) {
    float point_y =
        0.05f * static_cast<float>(i) - yhalf;  // 修改：使用static_cast
    if (point_y >= yhalf) {
      pt.x = xfront;
      pt.y = yhalf;
      pt.z = 0.0;
      footprint_front_.push_back(pt);
      break;
    }
    pt.x = xfront;
    pt.y = point_y;
    pt.z = 0.0;
    footprint_front_.push_back(pt);
  }

  //  ------ up point ------
  for (unsigned int i = 1;; i++) {
    float point_x =
        xfront - 0.1f * static_cast<float>(i);  // 修改：使用static_cast
    if (point_x <= -xrear) {
      pt.x = -xrear;
      pt.y = yhalf;
      pt.z = 0.0;
      footprint_front_.push_back(pt);
      break;
    }
    pt.x = point_x;
    pt.y = yhalf;
    pt.z = 0.0;
    footprint_front_.push_back(pt);
  }
}

void ObjectCollision::setFootprintRear(const float& xfront, const float& xrear,
                                       const float& yhalf) {
  geometry_msgs::msg::Point pt;  // 修改：消息类型
  //  ------ up point ------
  for (unsigned int i = 0;; i++) {
    float point_x =
        xfront - 0.1f * static_cast<float>(i);  // 修改：使用static_cast
    if (point_x <= -xrear) {
      break;
    }
    pt.x = point_x;
    pt.y = yhalf;
    pt.z = 0.0;
    footprint_rear_.push_back(pt);
  }
  //  ------ rear point ------
  for (unsigned int i = 0;; i++) {
    float point_y =
        yhalf - 0.05f * static_cast<float>(i);  // 修改：使用static_cast
    if (point_y <= (-yhalf)) {
      pt.x = -xrear;
      pt.y = -yhalf;
      pt.z = 0.0;
      footprint_rear_.push_back(pt);
      break;
    }
    pt.x = -xrear;
    pt.y = point_y;
    pt.z = 0.0;
    footprint_rear_.push_back(pt);
  }

  //  ------ down point ------
  for (unsigned int i = 1;; i++) {
    float point_x =
        0.1f * static_cast<float>(i) - xrear;  // 修改：使用static_cast
    if (point_x >= xfront) {
      pt.x = xfront;
      pt.y = -yhalf;
      pt.z = 0.0;
      footprint_rear_.push_back(pt);
      break;
    }
    pt.x = point_x;
    pt.y = -yhalf;
    pt.z = 0.0;
    footprint_rear_.push_back(pt);
  }
}

void ObjectCollision::setFootprintFull(const float& xfront, const float& xrear,
                                       const float& yhalf) {
  geometry_msgs::msg::Point pt;  // 修改：消息类型
  footprint_full_.insert(footprint_full_.end(), footprint_front_.begin(),
                         footprint_front_.end());
  //  ------ rear point ------
  for (unsigned int i = 1;; i++) {
    float point_y =
        yhalf - 0.05f * static_cast<float>(i);  // 修改：使用static_cast
    if (point_y <= (-yhalf)) {
      break;
    }
    pt.x = -xrear;
    pt.y = point_y;
    pt.z = 0.0;
    footprint_full_.push_back(pt);
  }
}

// compute a bounding box of a given vehicle model for given states.
void ObjectCollision::transformFootprint(
    const geometry_msgs::msg::Pose& pose,  // 修改：消息类型
    const std::vector<geometry_msgs::msg::Point>&
        footprint_spec,  // 修改：消息类型
    std::vector<geometry_msgs::msg::Point>&
        oriented_footprint)  // 修改：消息类型
{
  // build the oriented footprint at a given location
  oriented_footprint.clear();

  // 修改：使用tf2::getYaw替代tf::getYaw
  double theta = tf2::getYaw(pose.orientation);
  double x = pose.position.x;
  double y = pose.position.y;
  double cos_th = std::cos(theta);  // 修改：使用std::cos
  double sin_th = std::sin(theta);  // 修改：使用std::sin

  for (size_t i = 0; i < footprint_spec.size(); ++i)  // 修改：使用size_t
  {
    geometry_msgs::msg::Point new_pt;  // 修改：消息类型
    new_pt.x =
        x + (footprint_spec[i].x * cos_th - footprint_spec[i].y * sin_th);
    new_pt.y =
        y + (footprint_spec[i].x * sin_th + footprint_spec[i].y * cos_th);
    new_pt.z = 0.0;
    oriented_footprint.push_back(new_pt);
  }
}

bool ObjectCollision::isCollision(
    const bool& is_forward,
    const geometry_msgs::msg::Pose& pose,  // 修改：消息类型
    const double& vehicle_width,
    const nav_msgs::msg::OccupancyGrid& occ_map)  // 修改：消息类型
{
  if (vehicle_width != vehicle_config_.robot_width) {
    vehicle_config_.robot_width = vehicle_width;
    setFootprint();
  }

  std::vector<geometry_msgs::msg::Point> oriented_footprint;  // 修改：消息类型
  if (is_forward) {
    transformFootprint(pose, footprint_front_, oriented_footprint);
  } else {
    transformFootprint(pose, footprint_rear_, oriented_footprint);
  }

  // 检查发布器是否存在
  if (pub_footprint) {
    geometry_msgs::msg::PolygonStamped foot_print;  // 修改：消息类型
    foot_print.header.stamp =
        (node_) ? node_->now() : rclcpp::Time(0);  // 修改：使用ROS2时间
    foot_print.header.frame_id = "base_link";

    for (size_t i = 0; i < oriented_footprint.size(); i++)  // 修改：使用size_t
    {
      geometry_msgs::msg::Point32 new_pt;  // 修改：消息类型
      new_pt.x = oriented_footprint[i].x;
      new_pt.y = oriented_footprint[i].y;
      new_pt.z = oriented_footprint[i].z;
      foot_print.polygon.points.push_back(new_pt);
    }
    pub_footprint->publish(foot_print);  // 修改：使用->操作符
  }

  for (const auto& it : oriented_footprint)  // 修改：使用const引用
  {
    unsigned int x_index = 0;
    unsigned int y_index = 0;
    position2index(occ_map, it, x_index, y_index);

    if (isOutOfRange(occ_map, x_index, y_index)) {
      if (node_) {
		  LOG(INFO) << "Robot is out of gridmap.";
      }
      return false;  // true ?
    } else {
      if (occ_map.data[x_index + y_index * occ_map.info.width] == 100) {
        // 发布碰撞足迹
        if (pub_footprint_obs) {
          geometry_msgs::msg::PolygonStamped foot_print;  // 修改：消息类型
          foot_print.header.stamp = (node_) ? node_->now() : rclcpp::Time(0);
          foot_print.header.frame_id = "base_link";

          for (size_t i = 0; i < oriented_footprint.size();
               i++)  // 修改：使用size_t
          {
            geometry_msgs::msg::Point32 new_pt;  // 修改：消息类型
            new_pt.x = oriented_footprint[i].x;
            new_pt.y = oriented_footprint[i].y;
            new_pt.z = oriented_footprint[i].z;
            foot_print.polygon.points.push_back(new_pt);
          }
          pub_footprint_obs->publish(foot_print);  // 修改：使用->操作符
        }
        return true;
      }
    }
  }
  return false;
}

void ObjectCollision::position2index(
    const nav_msgs::msg::OccupancyGrid& costmap,  // 修改：消息类型
    const geometry_msgs::msg::Point& position,    // 修改：消息类型
    unsigned int& x_index, unsigned int& y_index) {
  // position frame : base_link -> OccupancyGrid
  double grid_x = position.x - costmap.info.origin.position.x;
  double grid_y = position.y - costmap.info.origin.position.y;
  if (grid_x < 0.0 || grid_y < 0.0) {
    if (node_) {
		LOG(WARNING) << "Position x or y is negative.";
    } else {
		LOG(INFO) << "Position x or y is negative.";
    }
    return;
  }
  const auto resolution = static_cast<double>(costmap.info.resolution);
  x_index = static_cast<unsigned int>(std::floor(grid_x / resolution));
  y_index = static_cast<unsigned int>(std::floor(grid_y / resolution));
}

bool ObjectCollision::isOutOfRange(
    const nav_msgs::msg::OccupancyGrid& costmap,  // 修改：消息类型
    const unsigned int& x_index, const unsigned int& y_index) {
  if (x_index >=
      static_cast<unsigned int>(costmap.info.width)) {  // 修改：简化检查
    return true;
  }
  if (y_index >=
      static_cast<unsigned int>(costmap.info.height)) {  // 修改：简化检查
    return true;
  }
  return false;
}

bool ObjectCollision::obstacleInFront(
    const bool& is_forward, const double& distance_threshold,
    const nav_msgs::msg::OccupancyGrid& costmap)  // 修改：消息类型
{
  // check whether there is obstacle in front direction
  for (unsigned int i = 0;; i++) {
    geometry_msgs::msg::Pose pose;  // 修改：消息类型
    double front_length =
        0.05 * static_cast<double>(i);  // 修改：使用static_cast
    if (front_length > distance_threshold) {
      break;
    }
    if (is_forward) {
      pose.position.x = front_length;
    } else {
      pose.position.x = -front_length;
    }
    pose.position.y = 0.0;
    pose.position.z = 0.0;

    // 修改：使用tf2创建四元数
    tf2::Quaternion quat;
    quat.setRPY(0.0, 0.0, 0.0);
    pose.orientation = tf2::toMsg(quat);

    if (isCollision(is_forward, pose, vehicle_config_.robot_width, costmap)) {
      return true;
    }
  }
  return false;
}
}  // namespace local_path_planner
