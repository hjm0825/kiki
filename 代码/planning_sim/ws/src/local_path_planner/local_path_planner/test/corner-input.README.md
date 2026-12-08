# Native avoidance corner regression

`corner-input.csv` is a 300-point geometry fixture from planning_sim record
ET8-IMPLEMENTATION-20261104-01, static-04 (2026-11-04). The original native LP
commit was b3b20889666c0c47077cb7f0ac9bef4622385b17 plus integration patches;
the exact pre-repair local_path_planner.cpp SHA256 was
`c52dcbf5b40d83d4a878dabf97c9e08634339b8a37f195f109bdf978246dbe38`.

Columns: reference map x/y/yaw (metres/radians), original raw lateral offset
(metres), and recorded faulty output map x/y. The reference was taken from
native PlanningResult message40; the old candidate came from message7070,
and the resulting corner appeared in message7110 at simulation time
41.332854172 seconds. Native selected offset was +2.4m, obstacle start index
180, local size300, old intersection index78. Prefix indices0..78 retain
the old offset. Beyond78 the fixture contains the original linear candidate;
the repaired connector obtains its starting derivatives only from the
unchanged prefix. The recorded old output is provenance, not desired output.

The original native method reproduced all300 output points exactly and
accepted a24.876-degree corner (discrete curvature8.117762/m). This fixture
and its mirror now test the real replacement connection and original
collision checker on a declared finite grid. It is portable with this module
and does not require pending or the original full recording.

These are geometry/method regressions, not physical obstacle traversal or
proof of rolling-horizon integration. The original recording and independent
review remain indexed by the planning_sim record above.
