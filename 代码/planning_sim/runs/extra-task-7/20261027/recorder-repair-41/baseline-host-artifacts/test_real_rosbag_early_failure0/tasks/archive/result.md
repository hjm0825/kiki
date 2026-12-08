# Task archive

- Outcome: CANCELED
- Scenario: goal_reach
- Evidence complete: yes
- Automated scenario result: NOT PASSED
- First failure: rosbag_complete
- Detail: actual bag refused output directory
- Non-ignored collisions: 0
- Dropped structured records: 0

## Automated checks

- [PASS] structured_evidence_complete: writer_error='', dropped=0
- [FAIL] rosbag_complete: {"duration_wall_seconds": 0.5650319520000266, "enabled": true, "return_code": 1, "started": true}
- [PASS] no_collision: non_ignored=0
- [FAIL] cross_track_error: max=None, limit=0.5
- [FAIL] final_stop: speed=None, limit=0.05
- [PASS] sim_time_monotonic: sim_regressions=0, nonpositive_wall=0
- [FAIL] terminal_semantics: outcome=CANCELED
- [FAIL] final_position: error=None, limit=0.3
- [FAIL] final_heading: error=None, limit=0.17453292519943295

This automatically evaluates one task. Final S8 acceptance also requires
three consecutive passes per scenario and the ten-minute stability run.
