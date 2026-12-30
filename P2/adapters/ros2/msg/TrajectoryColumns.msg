p2_control_interfaces/BusinessHeader header
uint64 grant
string<=32 behavior
string<=512 reason
# Point[i] is (x_m[i], y_m[i], yaw_rad[i], speed_mps[i]); require equal cardinalities.
float64[<=4096] x_m
float64[<=4096] y_m
float64[<=4096] yaw_rad
float64[<=4096] speed_mps
