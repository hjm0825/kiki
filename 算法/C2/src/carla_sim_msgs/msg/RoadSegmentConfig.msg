string edge_id
uint8 left_count
uint8 right_count
float64 lane_width
# Native map properties; readbacks contain actual values, not editor defaults.
uint8 obstype
float64 maxspeed
# Preview requests change these properties only when explicitly requested.
# Get/Preview response snapshots leave both flags false.
bool set_obstype
bool set_maxspeed
