#include <local_path_planner/velocity_set.h>

#include <algorithm>          // 新增：算法库
#include <cmath>              // 修改：添加C++数学库
#include <rclcpp/rclcpp.hpp>  // 修改：替换ros/ros.h
#include <glog/logging.h>
#include <iomanip>
namespace local_path_planner {

VelocitySet::VelocitySet()
    : current_vel_(0.0),
      start_vel_(0.2),
      start_vel_distance_(1.0),
      max_vel_(8.0),
      goal_vel_(0.2),
      goal_vel_distance_(0.2),
      restart_delay_(0.0),
      deceleration_range_(2.0),
      stop_distance_obstacle_(2.5),
      buffer_distance_(0.0),
      acceleration_(0.8),
      deceleration_stop_(2.0),
      deceleration_decelerate_(0.6),
      decelerate_vel_min_(0.5),
      lateral_acceleration_(0.6),
      decelerate_stop_distance_(0.5) {
  velocity_change_limit_ = 0.2 * acceleration_;
  detection_result_ = EControl::KEEP;
  prev_detection_result_ = EControl::KEEP;
  prev_obstacle_waypoint_ = -1;
}

VelocitySet::~VelocitySet() {}

void VelocitySet::changeStartVelocity(Curve& lane, const int& start_idx,
                                      int& end_idx,  // 修改：使用类型别名
                                      const double& distance,
                                      const double& velocity) {
  if (start_idx < 0 ||
      start_idx >=
          static_cast<int>(lane.points.size())) {  // 修改：添加边界检查
	  LOG(WARNING) << "Invalid start index in changeStartVelocity";
    end_idx = start_idx;
    return;
  }

  double distance_sum = 0.0;
  for (size_t i = start_idx; i < lane.points.size(); ++i) {
    if (lane.vels[i] > velocity) {
      lane.vels[i] = velocity;
    }

    if (i + 1 < lane.points.size()) {  // 修改：添加边界检查
      distance_sum += std::hypot(lane.points[i + 1].x - lane.points[i].x,
                                 lane.points[i + 1].y - lane.points[i].y);
    }
    end_idx = i;
    if (distance_sum > distance) {
      break;
    }
  }
}

void VelocitySet::applyCurvature(Curve& lane, const double& v_max,
                                 const double& ay)  // 修改：使用类型别名
{
  double mu = 0.2;  // road friction coefficient
  // double slop = 0.1;                                       // road cross fall

  double wheel_track = 0.8;  // vehicle wheel track
  double height = 0.5;       // vehicle height of gravitational center

  double ay_roll = 0.6 * wheel_track /
                   (2.0 * height);  // lateral acceleration: ay_roll =
                                    // wheel_track / (2.0 * height) + slop
  double gravity = 9.80665;
  double ay_max = std::fmin(std::fmin(ay_roll, mu) * gravity, ay);

  if ((lane.points.size() == lane.curs.size()) &&
      (lane.points.size() == lane.vels.size())) {
    for (size_t i = 0; i < lane.points.size(); ++i) {
      lane.vels[i] = fabs(lane.vels[i]);  // velocity is not negative;
      double kappa = std::fmax(std::fabs(lane.curs[i]), 0.0001);

      double v = std::sqrt(ay_max / kappa);
      if (v_max < lane.vels[i]) {
        lane.vels[i] = v_max;
      }
      if (v < lane.vels[i]) {
        lane.vels[i] = v;
      }
    }
  } else {
	  LOG(INFO) << "lane element number is not equal";
    return;
  }
}

void VelocitySet::applyAcceleration(
    Curve& lane, const double& acceleration)  // 修改：使用类型别名
{
  // *****************************************************************************************
  // ****************** SEARCH START POINTS FOR ACCELERATION PHASES
  // **************************
  //******************************************************************************************
  std::vector<double> vx_diffs;
  if ((lane.points.size() == lane.curs.size()) &&
      (lane.points.size() == lane.vels.size())) {
    if (lane.points.size() > 2) {
      for (size_t i = 1; i < lane.points.size(); ++i) {
        double vx_delta = lane.vels[i] - lane.vels[i - 1];
        vx_diffs.push_back(vx_delta);
      }
    }
  }

  // indices of points with positive acceleration
  std::vector<size_t> acc_inds;
  if (vx_diffs.size() > 2) {
    for (size_t i = 0; i < vx_diffs.size(); ++i) {
      if (vx_diffs[i] > 0.0) {
        acc_inds.push_back(i);
      }
    }
  }

  // *****************************************************************************************
  // ****************** CALCULATE VELOCITY PROFILE **************************
  //******************************************************************************************

  while (!acc_inds.empty()) {
    unsigned int i = acc_inds[0];
    acc_inds.erase(acc_inds.begin());

    while (i < (lane.points.size() - 1)) {
      double delta_length = std::hypot(lane.points[i + 1].x - lane.points[i].x,
                                       lane.points[i + 1].y - lane.points[i].y);
      double vx_possible_next = std::sqrt(std::pow(lane.vels[i], 2.0) +
                                          2.0 * acceleration * delta_length);

      // save possible next velocity if it is smaller than the current value
      if (vx_possible_next < lane.vels[i + 1]) {
        lane.vels[i + 1] = vx_possible_next;
      }
      i += 1;

      // break current acceleration phase  if we are at the next acceleration
      // phase start index
      if (!acc_inds.empty()) {
        if (i >= acc_inds[0]) {
          break;
        }
      }
    }
  }
}

void VelocitySet::velocityPlan(Curve& lane)  // 修改：使用类型别名
{
  if (lane.points.empty()) {  // 修改：添加空检查
	  LOG(WARNING) << "Empty lane provided to velocityPlan";
    return;
  }

  // *****************************************************************************************
  // ******************  PLAN VELOCITY FOR CURVATURE
  // ****************************************
  //******************************************************************************************
  applyCurvature(lane, max_vel_, lateral_acceleration_);
  raw_velocity_plan_ = lane;
  int end_index = 0;
  changeStartVelocity(lane, 0, end_index, start_vel_distance_, start_vel_);

  // *****************************************************************************************
  // ******************  PLAN VELOCITY FOR ACCELERATION PHASES
  // ******************************
  //******************************************************************************************
  const double acceleration = acceleration_;
  const double deceleration = deceleration_decelerate_;
  applyAcceleration(lane, acceleration);

  // *****************************************************************************************
  // ******************  PLAN VELOCITY FOR DECELERATION PHASES
  // ******************************
  //******************************************************************************************
  std::reverse(lane.vels.begin(), lane.vels.end());
  std::reverse(lane.points.begin(), lane.points.end());
  changeStartVelocity(lane, 0, end_index, goal_vel_distance_, goal_vel_);

  applyAcceleration(lane, deceleration);
  std::reverse(lane.vels.begin(), lane.vels.end());
  std::reverse(lane.points.begin(), lane.points.end());
}

// check if waypoint number is valid
bool VelocitySet::checkWaypoint(const int num) const {
  if (num < 0 ||
      num >= static_cast<int>(
                 prev_velocity_plan_.points.size()))  // 修改：使用static_cast
  {
    return false;
  }
  return true;
}

void VelocitySet::changeVelocityForStopping(const int& stop_waypoint,
                                            const int& obstacle_waypoint,
                                            const int& closest_waypoint,
                                            const double& deceleration) {
  if (closest_waypoint < 0) {
    return;
  }

  // decelerate with constant deceleration
  for (int index = stop_waypoint; index >= closest_waypoint; index--) {
    if (!checkWaypoint(index)) {
      continue;
    }

    // v = (v0)^2 + 2ax, and v0 = 0
    double changed_vel =
        std::sqrt(2.0 * deceleration * calcInterval(index, stop_waypoint));

    double prev_vel = prev_velocity_plan_.vels[index];
    if (changed_vel > prev_vel) {
      new_velocity_plan_.vels[index] = prev_vel;
    } else {
      new_velocity_plan_.vels[index] = changed_vel;
    }

    if (new_velocity_plan_.vels[index] < goal_vel_) {
      new_velocity_plan_.vels[index] = goal_vel_;
    }
  }

  // fill velocity with 0 for stopping
  for (int i = stop_waypoint;
       i < static_cast<int>(new_velocity_plan_.vels.size());
       i++)  // 修改：使用static_cast
  {
    new_velocity_plan_.vels[i] = 0;
  }
}

void VelocitySet::changeVelocityForDeceleration(const double& deceleration,
                                                const int& closest_waypoint,
                                                const int& obstacle_waypoint) {
  double square_vel_min = decelerate_vel_min_ * decelerate_vel_min_;
  double square_current_vel = current_vel_ * current_vel_;
  for (int index = closest_waypoint; index < obstacle_waypoint; index++) {
    if (!checkWaypoint(index)) return;

    // sqrt(v^2 - 2ax)
    double square_changed_vel =
        square_current_vel -
        2 * deceleration * calcInterval(closest_waypoint, index);
    if (new_velocity_plan_.vels[index] > decelerate_vel_min_) {
      if (square_changed_vel < square_vel_min) {
        new_velocity_plan_.vels[index] = decelerate_vel_min_;
      } else {
        new_velocity_plan_.vels[index] = std::sqrt(square_changed_vel);
      }
    }
  }
}

void VelocitySet::avoidSuddenAcceleration(const double& velocity_change_limit,
                                          const double& acceleration,
                                          const int& closest_waypoint) {
  if (closest_waypoint < 0) return;

  int end_index = closest_waypoint;
  if (std::fabs(current_vel_) < 0.1)  // 修改：使用std::fabs
  {
    changeStartVelocity(new_velocity_plan_, closest_waypoint, end_index,
                        start_vel_distance_, start_vel_);
  } else {
    if ((new_velocity_plan_.vels[closest_waypoint] - std::fabs(current_vel_)) <
        velocity_change_limit)  // 修改：使用std::fabs
    {
      return;
    }
  }

  double square_current_vel = current_vel_ * current_vel_;
  if (current_vel_ < start_vel_) {
    square_current_vel = start_vel_ * start_vel_;
  }

  for (int i = 1;; i++) {
    if (!checkWaypoint(end_index + i)) return;

    // accelerate with constant acceleration
    // v = root((v0)^2 + 2ax)
    double changed_vel =
        std::sqrt(square_current_vel +
                  2 * acceleration * calcInterval(end_index, end_index + i));

    // Don't exceed original velocity
    if (changed_vel > new_velocity_plan_.vels[end_index + i]) return;
    new_velocity_plan_.vels[end_index + i] = changed_vel;
  }
}

// add decider speed
void VelocitySet::avoidSuddenAcceleration(const double& velocity_change_limit,
                                          const double& acceleration,
                                          const int& closest_waypoint,
                                          const double& decider_speed) {
  if (closest_waypoint < 0) return;

  // 使用类内日志函数
  if (node_) {
	  LOG(INFO) << "current_vel_: " << std::fixed << std::setprecision(6) << current_vel_;
	  LOG(INFO) << "closest_waypoint: " << closest_waypoint;
  }

  double square_current_vel = 0.0;
  int end_index = closest_waypoint;
  if (std::fabs(current_vel_) < 0.1)  // 修改：使用std::fabs
  {
    changeStartVelocity(new_velocity_plan_, closest_waypoint, end_index,
                        start_vel_distance_, start_vel_);
  } else {
    // if ((new_velocity_plan_.vels[closest_waypoint] - std::fabs(current_vel_))
    // < velocity_change_limit)  // 修改：使用std::fabs
    // {
    //     //LOG(INFO) << "new_velocity_plan_.vels[closest_waypoint]:"<<
    //     new_velocity_plan_.vels[closest_waypoint]; square_current_vel =
    //     current_vel_ * current_vel_;
    // }
    // else{
    //     square_current_vel = new_velocity_plan_.vels[closest_waypoint] *
    //     new_velocity_plan_.vels[closest_waypoint];
    // }
    square_current_vel = current_vel_ * current_vel_;
  }

  if (node_) {
	  LOG(INFO) << "end_index: " << end_index;
  }

  // double square_current_vel = current_vel_ * current_vel_;
  if (std::fabs(current_vel_) < start_vel_)  // 修改：使用std::fabs
  {
    square_current_vel = start_vel_ * start_vel_;
  }

  for (int i = 1;; i++) {
    if (!checkWaypoint(end_index + i)) {
      if (node_) {
		  LOG(INFO) << "return end_index+i: " << (end_index + i);
      }
      return;
    }

    if (i >= 200) {  // local 10m speed planning
      if (node_) {
		  LOG(INFO) << "i: " << i;
      }
      return;
    }

    // accelerate with constant acceleration
    // v = root((v0)^2 + 2ax)
    double changed_vel =
        std::sqrt(square_current_vel +
                  2 * acceleration * calcInterval(end_index, end_index + i));

    // Don't exceed original velocity
    double limit_speed = new_velocity_plan_.vels[end_index + i];

    if ((changed_vel > new_velocity_plan_.vels[end_index + i])) {
      // add decider speed limit
      if ((decider_speed <= new_velocity_plan_.vels[end_index + i]) &&
          (decider_speed > 0.0)) {
        new_velocity_plan_.vels[end_index + i] = decider_speed;
      }
    } else {
      new_velocity_plan_.vels[end_index + i] = changed_vel;
      if ((decider_speed <= changed_vel) && (decider_speed > 0.0)) {
        new_velocity_plan_.vels[end_index + i] = decider_speed;
      }
    }
  }
}

void VelocitySet::avoidSuddenDeceleration(const double& velocity_change_limit,
                                          const double& deceleration,
                                          const int& closest_waypoint) {
  if (closest_waypoint < 0) return;

  double square_current_vel = current_vel_ * current_vel_;
  for (int i = 1;; i++) {
    if (!checkWaypoint(closest_waypoint + i)) return;

    // sqrt(v^2 - 2ax)
    double square_changed_vel =
        square_current_vel -
        2 * deceleration * calcInterval(closest_waypoint, closest_waypoint + i);

    if (square_changed_vel < 0) break;

    // Don't exceed original velocity
    double changed_vel = std::sqrt(square_changed_vel);
    if (changed_vel < new_velocity_plan_.vels[closest_waypoint + i]) return;
    new_velocity_plan_.vels[closest_waypoint + i] = changed_vel;

    if (new_velocity_plan_.vels[closest_waypoint + i] < goal_vel_) {
      new_velocity_plan_.vels[closest_waypoint + i] = 0.0;
    }
  }
}

void VelocitySet::initializeNewVelocity() {
  new_velocity_plan_ = prev_velocity_plan_;
  prev_detection_result_ = EControl::KEEP;
}

double VelocitySet::calcInterval(const int begin, const int end) const {
  // check index
  if (begin < 0 ||
      begin >=
          static_cast<int>(
              prev_velocity_plan_.points.size()) ||  // 修改：使用static_cast
      end < 0 ||
      end >= static_cast<int>(
                 prev_velocity_plan_.points.size()))  // 修改：使用static_cast
  {
	  LOG(WARNING) << "Invalid index";
    return 0;
  }

  // Calculate the interval of waypoints
  double dist_sum = 0;
  for (int i = begin; i < end; i++) {
    dist_sum += std::hypot(
        prev_velocity_plan_.points[i + 1].x - prev_velocity_plan_.points[i].x,
        prev_velocity_plan_.points[i + 1].y - prev_velocity_plan_.points[i].y);
  }

  return dist_sum;
}

// Calculate waypoint index corresponding to distance from begin_waypoint
int VelocitySet::calcWaypointIndexReverse(
    const Curve& lane,  // 修改：使用类型别名
    const int begin_waypoint, const double distance) {
  double dist_sum = 0;
  if (begin_waypoint <
      static_cast<int>(lane.points.size()))  // 修改：使用static_cast
  {
    for (int i = begin_waypoint; i > 0; i--) {
      dist_sum += std::hypot(lane.points[i].x - lane.points[i - 1].x,
                             lane.points[i].y - lane.points[i - 1].y);

      if (dist_sum > distance) return i;
    }
  } else {
	  LOG(INFO) << "invalid begin point index.";
  }
  // reach the first waypoint
  return 0;
}

void VelocitySet::changeVelocity(const int& closest_waypoint,
                                 const int& obstacle_waypoint,
                                 const double& obstacle_distance,
                                 bool& is_stop) {
  detection_result_ = EControl::KEEP;
  static double delay = 0.0;
  const double acceleration = acceleration_;
  double deceleration = deceleration_stop_;
  double stop_distance_min =
      current_vel_ * current_vel_ / (2.0 * deceleration_decelerate_) +
      stop_distance_obstacle_;
  double decelerate_distance = obstacle_distance - stop_distance_obstacle_;

  if ((obstacle_waypoint != -1) && (obstacle_distance <= stop_distance_min)) {
    detection_result_ = EControl::STOP;

    if (decelerate_distance > 0.0) {
      deceleration =
          1.2 * current_vel_ * current_vel_ / (2.0 * decelerate_distance);
      deceleration =
          std::fmin(deceleration, deceleration_stop_);  // 修改：使用std::fmin
    } else {
      deceleration = deceleration_stop_;
    }
    is_stop = true;
  } else  // no obstacle
  {
    detection_result_ = EControl::KEEP;
    deceleration = deceleration_stop_;
    is_stop = false;
  }

  double delta_obstacle_distance = 0.0;
  if (prev_obstacle_waypoint_ != -1 && obstacle_waypoint != -1) {
    delta_obstacle_distance =
        static_cast<double>(obstacle_waypoint - prev_obstacle_waypoint_) *
        0.05;  // 修改：使用static_cast
  }
  prev_obstacle_waypoint_ = obstacle_waypoint;

  if (detection_result_ == EControl::STOP) {  // STOP for obstacle
    // stop_waypoint is about stop_distance meter away from obstacles
    delay = 0.0;
    if (prev_detection_result_ == EControl::KEEP ||
        (delta_obstacle_distance > 0.8 || delta_obstacle_distance < -0.8)) {
      int stop_waypoint = calcWaypointIndexReverse(
          prev_velocity_plan_, obstacle_waypoint, stop_distance_obstacle_);
      // change waypoints to stop by the stop_waypoint
      changeVelocityForStopping(stop_waypoint, obstacle_waypoint,
                                closest_waypoint, deceleration_decelerate_);
      avoidSuddenDeceleration(velocity_change_limit_, deceleration,
                              closest_waypoint);
    } else {
      if (obstacle_waypoint != -1 &&
          obstacle_distance < stop_distance_obstacle_) {
        for (int i = closest_waypoint;
             i < static_cast<int>(new_velocity_plan_.vels.size());
             i++)  // 修改：使用static_cast
        {
          new_velocity_plan_.vels[i] = 0;
        }
      }
    }
    prev_detection_result_ = EControl::STOP;
  } else {  // ACCELERATE or KEEP
    // there are no obstacles, but wait a little for safety
    if (prev_detection_result_ == EControl::STOP ||
        std::fabs(current_vel_) <= 0.01)  // 修改：使用std::fabs
    {
      delay += 0.1;
      if (delay < restart_delay_) {
        return;
      }

      initializeNewVelocity();
      avoidSuddenAcceleration(velocity_change_limit_, acceleration,
                              closest_waypoint);
      prev_detection_result_ = EControl::KEEP;
      delay = 0.0;
    }
  }
}

void VelocitySet::changeVelocity(const int& closest_waypoint,
                                 const int& obstacle_waypoint,
                                 const double& obstacle_distance,
                                 const double& decider_speed, bool& is_stop) {
  detection_result_ = EControl::KEEP;
  static double delay = 0.0;
  const double acceleration = acceleration_;
  double deceleration = deceleration_stop_;
  double decelerate_stop_distance =
      current_vel_ * current_vel_ / (2.0 * deceleration_decelerate_);
  if (decelerate_stop_distance <= decelerate_stop_distance_) {
    decelerate_stop_distance = decelerate_stop_distance_;
  }

  double stop_distance_min = decelerate_stop_distance + stop_distance_obstacle_;
  double decelerate_distance = obstacle_distance - stop_distance_obstacle_;

  if (node_) {
	  LOG(INFO) << "is_stop: " << is_stop;
  }

  // decider emergency
  if (is_stop) {
    prev_detection_result_ = EControl::STOP;
    for (int i = closest_waypoint;
         i < static_cast<int>(new_velocity_plan_.vels.size());
         i++)  // 修改：使用static_cast
    {
      new_velocity_plan_.vels[i] = 0;
    }
    if (node_) {
		LOG(INFO) << "return decider emergency";
    }
    return;
  }

  if ((obstacle_waypoint != -1) && (obstacle_distance <= stop_distance_min)) {
    detection_result_ = EControl::STOP;

    if (decelerate_distance > 0.0) {
      deceleration =
          1.2 * current_vel_ * current_vel_ / (2.0 * decelerate_distance);
      deceleration =
          std::fmin(deceleration, deceleration_stop_);  // 修改：使用std::fmin
    } else {
      deceleration = deceleration_stop_;
    }
    is_stop = true;
  } else  // no obstacle
  {
    detection_result_ = EControl::KEEP;
    deceleration = deceleration_stop_;
    is_stop = false;
  }

  double delta_obstacle_distance = 0.0;
  if (prev_obstacle_waypoint_ != -1 && obstacle_waypoint != -1) {
    delta_obstacle_distance =
        static_cast<double>(obstacle_waypoint - prev_obstacle_waypoint_) *
        0.05;  // 修改：使用static_cast
  }
  prev_obstacle_waypoint_ = obstacle_waypoint;

  if (detection_result_ == EControl::STOP) {  // STOP for obstacle
    // stop_waypoint is about stop_distance meter away from obstacles
    delay = 0.0;
    if (prev_detection_result_ == EControl::KEEP ||
        (delta_obstacle_distance > 0.8 || delta_obstacle_distance < -0.8)) {
      int stop_waypoint = calcWaypointIndexReverse(
          prev_velocity_plan_, obstacle_waypoint, stop_distance_obstacle_);
      // change waypoints to stop by the stop_waypoint
      changeVelocityForStopping(stop_waypoint, obstacle_waypoint,
                                closest_waypoint, deceleration_decelerate_);
      avoidSuddenDeceleration(velocity_change_limit_, deceleration,
                              closest_waypoint);
    } else {
      if (obstacle_waypoint != -1 &&
          obstacle_distance < stop_distance_obstacle_) {
        for (int i = closest_waypoint;
             i < static_cast<int>(new_velocity_plan_.vels.size());
             i++)  // 修改：使用static_cast
        {
          new_velocity_plan_.vels[i] = 0;
        }
      }
    }
    prev_detection_result_ = EControl::STOP;
  } else {  // ACCELERATE or KEEP
    if (prev_detection_result_ == EControl::STOP ||
        std::fabs(current_vel_) <= 0.01)  // 修改：使用std::fabs
    {
      delay += 0.1;
      if (delay < restart_delay_) {
        if (node_) {
			LOG(INFO) << "delay: " << std::fixed << std::setprecision(6) << delay << ", restart_delay_: " << restart_delay_;
        }
        return;
      }
    }

    initializeNewVelocity();
    avoidSuddenAcceleration(velocity_change_limit_, acceleration,
                            closest_waypoint, decider_speed);
    prev_detection_result_ = EControl::KEEP;
    delay = 0.0;
  }
}
size_t VelocitySet::getSize() const { return new_velocity_plan_.vels.size(); }

double VelocitySet::getVelocity(size_t index) const {
  if (index < new_velocity_plan_.vels.size()) {
    return new_velocity_plan_.vels[index];
  }
  return 0.0;
}

}  // namespace local_path_planner
