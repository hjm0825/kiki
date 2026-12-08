if(USE_ROS2)
endif()
set(MODULE_DEPENDENCIES
)

set(MODULE_SOURCES
	src/mpc_base.cpp
	src/goal_module.cpp
	src/ellipsoid_constraints.cpp
	src/linearized_constraints.cpp
)
