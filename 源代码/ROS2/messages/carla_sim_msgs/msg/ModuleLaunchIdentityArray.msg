# Complete current launch declaration, published only by the existing supervisor.
uint32 schema_version
string session_id
string authority_instance
uint32 authority_process_id
uint64 authority_process_start_ticks
string host_boot_id
uint64 declaration_sequence
uint64 published_monotonic_ns
carla_sim_msgs/ModuleLaunchIdentity[] identities
