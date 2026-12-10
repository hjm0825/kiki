#ifndef __STRATEGY_H__
#define __STRATEGY_H__

#include <cstdlib>
#include <iostream>
#include <list>
#include <string>

class Strategy {
 public:
  Strategy();
  void reset();
  double steerDeltaByCteIntegral(double pose_x, double pose_y, double cte);
  double steerDeltaByCteProportion(double cte, double vel);
  double steerDeltaByCteDiff(double cte, double vel);
  void setPIDParams(double kp, double ki, double kd);
  void getPIDParams(double& kp, double& ki, double& kd) const;
  double calculateTotalSteerDelta(double pose_x, double pose_y, double speed,
                                  double target_y);
  void getState(double& integral, double& proportion, double& diff,
                double& total) const;
  void clearIntegralWindup(double threshold);

 private:
  bool init_done;

  std::list<double> pid_intergral_array;
  double pid_intergral;
  double pid_intergral_rato;   // 注意：应该是ratio（比例）而不是rato
  double pid_proportion_rato;  // 注意：应该是ratio（比例）而不是rato
  double pid_diff_rato;        // 注意：应该是ratio（比例）而不是rato

  double last_pose_x;
  double last_pose_y;
  double last_cte;
  double last_key;
};

#endif