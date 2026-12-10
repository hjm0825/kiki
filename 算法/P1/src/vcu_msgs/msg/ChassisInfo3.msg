# optimized_message.msg

# Standard ROS2 header with timestamp and frame_id
std_msgs/Header header

# Transmit control commands
float64 tx_vel          # Target velocity [m/s]
float64 tx_angle        # Steering angle [rad]
uint8 tx_brake          # Brake command (0-100%)

# Receive vehicle states
float64 rx_vel          # Current velocity [m/s]
float64 rx_angle        # Current steering angle [rad]
float64 rx_left_vel     # Left wheel velocity [m/s]
float64 rx_right_vel    # Right wheel velocity [m/s]

# Battery and power system
float64 total_voltage   # Total battery voltage [V]
float64 soc             # State of Charge [%]
float64 current         # Current draw [A]
float64 charge_current  # Charging current [A]
uint16 battery_state    # Battery state flags

# Device and system states
uint32 device_state     # Device operational state
uint32 alarm_state      # Alarm status flags
uint32 error_state      # Error code flags
uint32 sensor_state     # Sensor status flags

# Autonomous driving states
uint8 autodrive_state   # Autonomous driving mode
uint8 pns_ctrl_state    # PNS control state

# System information
string mcu_version      # MCU firmware version
uint32 motor_error_code # Motor controller error code