# Task s8-2-123-4

- Outcome: SUCCEEDED
- Scenario: goal_reach
- Evidence complete: yes
- Automated scenario result: PASS
- First failure: none
- Detail: goal stop verified
- Non-ignored collisions: 0
- Dropped structured records: 0

## Automated checks

- [PASS] structured_evidence_complete: writer_error='', dropped=0
- [PASS] rosbag_complete: {"return_code": 0, "started": true}
- [PASS] no_collision: non_ignored=0
- [PASS] cross_track_error: max=0.2, limit=0.5
- [PASS] final_stop: speed=0.0, limit=0.05
- [PASS] sim_time_monotonic: sim_regressions=0, nonpositive_wall=0
- [PASS] terminal_semantics: outcome=SUCCEEDED
- [PASS] final_position: error=0.1, limit=0.3
- [PASS] final_heading: error=0.01, limit=0.17453292519943295

This automatically evaluates one task. Final S8 acceptance also requires
three consecutive passes per scenario and the ten-minute stability run.
