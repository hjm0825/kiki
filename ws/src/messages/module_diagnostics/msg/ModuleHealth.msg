# Diagnostic-only interface. Does not grant control or alter business responses.
uint32 schema_version
string session_id
string authority_instance
string operation_id
string launch_id
string process_module
string module_id
uint64 scene_epoch
uint32 process_id
uint64 process_start_ticks
string host_boot_id
string source_instance_id
uint64 snapshot_sequence
uint64 published_monotonic_ns
string work_phase
string health
string request_result
uint64 input_sequence
uint64 work_started_sequence
uint64 work_completed_sequence
uint64 work_started_monotonic_ns
uint64 work_completed_monotonic_ns
uint64 output_sequence
string task_id
string motion_id
uint32 actor_id
string threshold_version
string[] capabilities
string[] limitations
string[] evidence_keys
string[] evidence_values
# Complete active set plus newly recovered events; consumers retain history.
module_diagnostics/DiagnosticIssue[] issues
# For GP: GID read from the existing fault publisher handle inside that process.
string related_publisher_gid
