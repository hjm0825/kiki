uint8 EXECUTING=1
uint8 WAYPOINT_REACHED=2
uint8 COMPLETED=3
uint8 FAILED=4
uint8 REPLACED=5

time stamp
uint64 goal_id
uint8 mode
# Zero-based index of the waypoint associated with this status.
uint32 waypoint_index
uint32 waypoint_count
uint8 status
string message
