# GP display fault state. Success clears this state, never backend safety locks.
uint32 schema_version
string source_instance_id
uint64 scene_epoch
string boot_id
uint64 source_started_monotonic_ns
uint64 snapshot_sequence
uint64 published_monotonic_ns
bool has_fault
uint64 state_sequence
int32 fault_code
string reason_cn
string stage
int64 fault_unix_ns
int64 fault_ros_ns
string[] evidence_keys
string[] evidence_values
