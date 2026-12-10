# Decoupling/Coupling command
std_msgs/Header header
uint8 command
uint8 NO_COMMAND = 0
uint8 DECOUPLING = 1
uint8 COUPLING = 2
uint8 PAUSE_TASK = 8
uint8 CANCEL_TASK = 9