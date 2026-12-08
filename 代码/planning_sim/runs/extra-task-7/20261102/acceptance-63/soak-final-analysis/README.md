# Final soak independent health/lease/exit audit

The audit was prepared without reading intermediate soak data, then executed once after root confirmed completion and shutdown. The executed command was:

    python3 runs/extra-task-7/20261102/acceptance-63/soak-final-analysis/audit-health-lease-exit.py --run runs/extra-task-7/20261102/acceptance-63/soak-final-01 --out runs/extra-task-7/20261102/acceptance-63/soak-final-analysis

The script requires final result and formal window end. It reads existing evidence and local process/port state, never creates a ROS node, invokes a control service, or modifies the frozen plan/production. Existing output is not overwritten. Expected output: `health-lease-exit-audit.json`; `REQUIRES_REVIEW` preserves unknown issues for bounded manual classification rather than making exemptions.

Startup warnings require original pre-first-lease gate evidence and later history retirement. Idle closed/disabled gates are kept separate from closed gates when control is expected. Eleven logical sources must map to eight stable process hosts. Active/history issues and owned launch/process exit facts remain explicit. Resource metrics, archives and physical task causality belong to companion reviews.

This lightweight script/report stays with batch63. Source raw run remains in its original location; old dynamic02 interruption remains unresolved independent of this run. No source/raw migration or deletion.

Completed once after normal shutdown. Authoritative final independent review: [independent-final-review.json](independent-final-review.json). Raw audit and bounded manual event/UNKNOWN classification are retained separately; all checks pass for this finite scope. Historical dynamic02 actual motion interruption remains unresolved.
