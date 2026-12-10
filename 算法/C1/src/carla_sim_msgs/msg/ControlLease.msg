# Short-lived task permission; publisher must renew at 10 Hz.
std_msgs/Header header
uint64 scene_epoch
string task_id
uint64 sequence
bool enabled
# While held, deny control but allow the same task to resume on a fresh enabled lease.
bool suspended
