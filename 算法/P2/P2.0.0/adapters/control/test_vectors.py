"""Deterministic unit inputs only. No S run, recording or vehicle is created."""

def context(task="test-run"):
    return dict(ego="Ego_001", task=task, epoch=1, stage=2, map=3, scene=4, vehicle=5,
                route=6, segment=7, composition=8)


def pose(x=0., y=0., yaw=0.):
    return dict(x=x, y=y, yaw=yaw)


def tick(i, *, phase="running", grant=1, speed=0., x=0., hold="", count=3, run=None):
    run = run or context()
    now = i * 50

    def header(source):
        return dict(context=run.copy(), source=source, instance=run["task"], sequence=i+1,
                    stamp_ms=now, expires_ms=now+100, version=1)

    ego = dict(header=header("vehicle"), pose=pose(x), speed=speed, measured=True)
    authority = dict(context=run.copy(), phase=phase, reason="test_" + phase,
                     grant=grant, move=phase == "running")
    trajectory = None
    if authority["move"]:
        trajectory = dict(header=header("lp"), grant=grant, behavior="stop" if hold else "follow",
                          reason=hold or "route_follow",
                          points=[dict(pose=pose(x+0.2*j), speed=0. if hold else 1.)
                                  for j in range(count)])
    return dict(now_ms=now, ego=ego, permission=authority, trajectory=trajectory)
