#ifndef PLANNING_FAULT_PLAN_FAULT_H_
#define PLANNING_FAULT_PLAN_FAULT_H_

#include <map>
#include <sstream>
#include <string>

namespace planning_fault {

enum class PlanErrorCode : int {
  OK = 0,

  GP1001_ROUTE_MAP_SERVICE_FAILED = 1001,
  GP1002_TF_FAILED = 1002,
  GP1003_RULE_FILE_FAILED = 1003,

  GP2001_INVALID_START_POSE = 2001,
  GP2002_INVALID_GOAL_POSE = 2002,
  GP2003_INVALID_WAYPOINT_POSE = 2003,
  GP2004_UNSUPPORTED_PLAN_TYPE = 2004,
  GP2005_UNSUPPORTED_CHASSIS_TYPE = 2005,
  GP2006_INVALID_TURN_THRESHOLD = 2006,
  GP2007_INVALID_START_YAW_THRESHOLD = 2007,
  GP2008_TOO_FEW_WAYPOINTS = 2008,
  GP2009_NO_PARK_NODE = 2009,
  GP2010_REPLAN_WITHOUT_HISTORY = 2010,
  GP2011_INVALID_PLANNER_PARAMETER = 2011,

  GP3001_EMPTY_MAP_NODES = 3001,
  GP3002_EMPTY_MAP_EDGES = 3002,
  GP3003_TOO_MANY_MAP_NODES = 3003,
  GP3004_INVALID_NODE_POSE = 3004,
  GP3005_EDGE_ENDPOINT_OUT_OF_RANGE = 3005,
  GP3006_INVALID_EDGE_WEIGHT = 3006,
  GP3007_INVALID_EDGE_DIRECT = 3007,
  GP3008_INVALID_EDGE_TYPE = 3008,
  GP3009_TYPE1_TOO_FEW_POINTS = 3009,
  GP3010_TYPE1_SIZE_MISMATCH = 3010,
  GP3011_TYPE1_INVALID_SAMPLE = 3011,
  GP3012_TYPE2_ZERO_LENGTH = 3012,
  GP3013_TYPE3_TOO_FEW_PARAMS = 3013,
  GP3014_TYPE3_INVALID_PARAM = 3014,

  GP3015_INVALID_ROAD_WIDTH = 3015,
  GP3016_DEGENERATE_ROAD_GEOMETRY = 3016,

  GP4001_START_OFF_GRAPH = 4001,
  GP4002_GOAL_OFF_GRAPH = 4002,
  GP4003_WAYPOINT_OFF_GRAPH = 4003,
  GP4004_REPLAN_POSE_OFF_GRAPH = 4004,

  GP5001_SOURCE_HAS_NO_OUT_EDGE = 5001,
  GP5002_TARGET_HAS_NO_IN_EDGE = 5002,
  GP5003_TOPOLOGY_UNREACHABLE = 5003,
  GP5004_SEARCH_NOT_INITIALIZED = 5004,
  GP5005_SEARCH_NODE_OUT_OF_RANGE = 5005,
  GP5006_ALL_PATHS_BLOCKED_BY_OBSTACLES = 5006,

  GP6001_ACKERMANN_SOURCE_HAS_NO_FIRST_EDGE = 6001,
  GP6002_ACKERMANN_TOPOLOGY_UNREACHABLE = 6002,
  GP6003_ACKERMANN_TURN_CONSTRAINT_BLOCKED = 6003,
  GP6004_ACKERMANN_START_YAW_MISMATCH = 6004,
  GP6005_ACKERMANN_RECONSTRUCTION_FAILED = 6005,

  GP7001_RULE_PATH_EDGE_MISSING = 7001,
  GP7002_RULE_ADD_NODE_MISSING = 7002,
  GP7003_POINTCLOUD_PROCESS_FAILED = 7003,

  GP8001_INVALID_PATH_SIZE = 8001,
  GP8002_PATH_NODE_OUT_OF_RANGE = 8002,
  GP8003_PATH_EDGE_MISSING = 8003,
  GP8004_PATH_CONTAINS_BLOCKED_EDGE = 8004,
  GP8005_PATH_RECONSTRUCTION_FAILED = 8005,

  GP8999_UNCLASSIFIED_FAILURE = 8999
};

const char* planErrorReason(PlanErrorCode code);

class PlanFault {
public:
  using Evidence = std::map<std::string, std::string>;

  PlanFault();

  bool ok() const;
  void clear();

  bool trySet(PlanErrorCode code, const std::string& stage);
  bool trySet(PlanErrorCode code, const std::string& stage,
              const Evidence& evidence);

  bool adopt(const PlanFault& child_fault,
             const std::string& caller_stage = std::string());

  template <typename T>
  void addEvidence(const std::string& key, const T& value) {
    std::ostringstream out;
    out << value;
    evidence_[key] = out.str();
  }

  void addEvidence(const std::string& key, char value) {
    addEvidence(key, static_cast<int>(value));
  }

  void addEvidence(const std::string& key, signed char value) {
    addEvidence(key, static_cast<int>(value));
  }

  void addEvidence(const std::string& key, unsigned char value) {
    addEvidence(key, static_cast<unsigned int>(value));
  }

  template <typename T>
  void put(const std::string& key, const T& value) {
    addEvidence(key, value);
  }

  PlanErrorCode code() const;
  const std::string& reason() const;
  const std::string& stage() const;
  const Evidence& evidence() const;

  std::string label() const;
  std::string format() const;

private:
  PlanErrorCode code_;
  std::string reason_cn_;
  std::string stage_;
  Evidence evidence_;
};

}  // namespace planning_fault

#endif  // PLANNING_FAULT_PLAN_FAULT_H_
