"""Read-only P1/P2 common-window analysis. Never rerun the vehicle or alter a verdict."""
from contextlib import ExitStack
import fcntl
import math
from pathlib import Path
import re
import sys
import threading

from .contract import ensure, stamp, token

# Keep this potentially expensive computation separate from normal playback.
# Recheck the original files on every request, never accept a path or a comparison
# result from the renderer, and never run it during an exclusive measurement.
_BUSY = threading.Lock()
_STEP = 50
_FIELDS = {"world", "decision", "plan"}
_METRICS = {"collision", "clearance", "accel", "jerk", "lat_acc", "steer_jitter", "curvature_change"}


def _finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def _tick(ms):
    return stamp(ms) and ms % _STEP == 0


def _gate(pair, row):
    """A common physical window does not establish full outcome comparability."""
    a, b = pair["p1"], pair["p2"]
    ensure(pair["status"] == "同窗观测" and b == row and row["scheduled"] is True
           and row["complete"] is True and row["supplement"] is None
           and row["category"] in ("S01", "S02", "S03")
           and row["safety"]["known"] is True and a["platform"] == "通过"
           and a["kind"] == "original" and a["mode"] == "固定世界" and a["triggered"] is True
           and token(a["run_id"]) and token(b["run_id"]) and a["run_id"] != b["run_id"]
           and a["slot"] == b["slot"] == pair["slot"]
           and a["cid"] == b["cid"] == pair["cid"] and a["repeat"] == b["repeat"] == pair["repeat"]
           and a["category"] == b["category"] and a["clause"] == b["clause"]
           and pair["evidence"]["control"]["version"] == "C1.0.0", "同窗原位、触发或版本证据不符")
    w = pair["window"]
    ensure(w["anchor"] == "first_received_objects" and w["objects"]
           and type(w["samples"]) is int and w["samples"] >= 2
           and _tick(w["duration_ms"]) and w["duration_ms"] == (w["samples"] - 1) * _STEP
           and all(_tick(w[k]) for k in ("p1_start_ms", "p2_start_ms")), "同窗锚点或时间轴不完整")
    ensure(set(pair["metrics"]) == _METRICS, "同窗指标集合不符")
    for k, v in pair["metrics"].items():
        for key, item in (("p1", v["p1"]), ("p2", v["p2"])):
            start = w[key + "_start_ms"]
            ensure(type(item["samples"]) is int and 0 <= item["samples"] <= w["samples"],
                   "同窗样本数异常")
            if item["value"] is None:
                ensure(item["ms"] is None and item["samples"] == 0, "缺值样本矛盾")
            else:
                ensure(_finite(item["value"]) and item["samples"] > 0 and _tick(item["ms"])
                       and start <= item["ms"] <= start + w["duration_ms"], "指标引用了窗外样本")
        x, y = v["p1"]["value"], v["p2"]["value"]
        if x is None or y is None:
            ensure(v["delta"] is None, "缺少观测却存在差值")
        else:
            ensure(_finite(v["delta"]) and y - x == v["delta"], "指标差值与同窗观测不符 " + k)


def _trajectory(frame):
    # These are actual planning samples, selected by index, never interpolated.
    # Do not draw a stale/missing plan as a fresh one.
    points = frame.get("trajectory")
    t = frame.get("plan_ms")
    if (frame.get("plan_valid") is not True or not _finite(t) or t < 0 or t > frame["sim_ms"]
            or not isinstance(points, list) or len(points) < 2
            or not all(isinstance(p, (list, tuple)) and len(p) >= 2 and
                       _finite(p[0]) and _finite(p[1]) for p in points)):
        return None
    step = max(1, math.ceil((len(points)-1) / 24))
    ids = [*range(0, len(points)-1, step), len(points)-1]
    return dict(ms=t, total=len(points), points=[points[i][:2] for i in ids])


def _decision(frame, p2):
    if p2:
        parts = (frame["p2"].get("product") or {})
        result = {}
        for name in ("ld", "lp"):
            item = parts.get(name) or {}
            result[name] = {k: item.get(k) for k in ("state", "reason", "source_ms")}
    else:
        ld = frame["outputs"].get("ld") or {}
        result = dict(ld=dict(state=ld.get("behavior"), reason=ld.get("reason"),
                              source_ms=ld.get("sdk_ms"), valid=ld.get("valid")),
                      lp=dict(state=frame.get("plan_status"), reason=None, source_ms=frame.get("plan_ms")))
    return result


def _samples(run, start, count, p2, routes=None):
    fields = _FIELDS
    if routes is not None and not p2:
        from view_messages import GP
        fields = fields | {"navigation", "wire:" + GP}
    data = []
    for f in run.frames(fields):
        t = f["sim_ms"]
        gp = routes.sample(f) if routes is not None else {}
        if t < start:
            continue
        ensure(_tick(t) and t == f["sdk_ms"] == start + len(data) * _STEP,
               "实录不连续，停止同窗显示")
        vals = {k: f[k] for k in ("x", "y", "yaw", "speed", "acceleration", "clearance")}
        ensure(all(_finite(v) for v in vals.values()), "运动样本不完整")
        # The sample preceding the first visible frame lies outside the window.
        jerk = None if not data else (f["acceleration"] - data[-1]["acceleration"]) * (1000 / _STEP)
        data.append(dict(ms=t, **vals, jerk=jerk, plan=_trajectory(f), **_decision(f, p2), **gp))
        if len(data) == count:
            break
    ensure(len(data) == count, "同窗实录被截断")
    return data


def _with_gp(run, start, count, p2, bundle):
    from .window_gp import Routes
    routes = Routes(run, bundle, p2)
    try:
        samples = _samples(run, start, count, p2, routes)
    except ValueError as exc:
        # Optional GP channel corruption must not suppress a valid physical
        # observation. The second read still requires every original field.
        if p2 or "录制缺失" not in str(exc):
            raise
        samples = _samples(run, start, count, p2)
        for frame in samples:
            frame.update(gp=None, gp_issue="P1 导航或 GP 录制通道损坏")
        return samples, []
    return samples, routes.routes


def _signatures(dirs, stamp_file):
    return tuple((p, stamp_file(p)) for d in dirs for p in sorted(d.iterdir()) if p.is_file())


def _read(cat, ident):
    # Delayed imports leave historical playback and the normal report untouched.
    from p2_product import scenarios
    tools = str(scenarios.ROOT / "tools")
    if tools not in sys.path:
        sys.path.append(tools)
    from p2_product import ledger, paired
    from p2_product.catalog import secure, hash_file, stamp as stamp_file
    from history import read_run
    ensure(Path(sys.modules["scope"].__file__).resolve() == Path(tools) / "scope.py", "原始条件工具来源不符")
    state, runs = cat.state, scenarios.S / "runs"
    ensure(state.parent == runs.resolve() and re.fullmatch("p2-product-batch-[a-z0-9_]+", state.name)
           and cat.freeze.get("acceptance") is True and not cat.freeze.get("supplement"),
           "仅支持正式原位批次，补充和工程录制不能代入")
    with ExitStack() as stack:
        def hold(path):
            lock = stack.enter_context(path.open("rb"))
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)

        hold(secure(runs / ".p2-performance.lock", runs))
        hold(secure(runs / ".p2-mvp.lock", runs))
        for marker in (*state.glob("runs/*/.writer"), *state.glob("runs/.diagnostics-*")):
            hold(secure(marker, state))
        found = [n for n, rid in cat.dispatched().items() if rid == ident]
        ensure(len(found) == 1, "找不到唯一的当前批次原位录制")
        slot, = found
        used = {}
        batch = ledger.batch(cat, ledger._rows(), used, set(), None)
        row = used[None, slot]
        ensure(row["run_id"] == ident and row["complete"], "该位置无完整实录")
        if not batch["host_ok"]:
            return dict(status="缺证", reason="本批没有独占测量证据", run_id=ident)
        prior, _ = paired._inventory(scenarios.PROJECT)
        if slot not in prior:
            return dict(status="缺证", reason="P1 没有本位置的封存原始实录", run_id=ident)
        old, _, _, origin = prior[slot]
        p1 = runs / origin["source"] / "S/runs/tad-sim/runs" / old["run_id"]
        p2 = state / "runs" / ident
        ensure(p1.resolve(strict=True).is_relative_to(runs.resolve()) and
               p2.resolve(strict=True).is_relative_to(state), "原始位置对应关系不完整")
        dirs = (p1, p2, state)
        before = _signatures(dirs, stamp_file)
        pair = paired.inspect(cat, row, prior)
        if pair["status"] != "同窗观测":
            return dict(status=pair["status"], reason=pair["reason"], run_id=ident)
        _gate(pair, row)
        w = pair["window"]
        baseline = read_run(p1.parent, old["run_id"])
        candidate = cat.get(ident)
        samples, gp_paths = {}, {}
        for key, run in (("p1", baseline), ("p2", candidate)):
            samples[key], gp_paths[key] = _with_gp(
                run, w[key + "_start_ms"], w["samples"], key == "p2", pair["evidence"]["scene"]["bundle"])
        ensure(_signatures(dirs, stamp_file) == before and
               hash_file(secure(state / "assessment.json", state)) == batch["assessment_sha256"]
               and hash_file(cat.file) == batch["freeze_sha256"], "读取中实录或判定变化，请重新核验")
        obstacles = [e["command"] for e in cat.cases[slot]["objects"]]
        return dict(status=pair["status"], reason=pair["reason"], run_id=ident, slot=slot, repeat=row["repeat"],
                    case_id=row["case_id"], cid=row["cid"], p1_id=old["run_id"], p1_result=old["algorithm"],
                    p2_result=row["verdict"], sample_ms=_STEP, window=w, samples=samples, gp_paths=gp_paths,
                    metrics=pair["metrics"], control="C1.0.0", limits=paired.LIMITS,
                    envelope=scenarios.SPEC["envelope_m"], obstacles=[
                        {k: o[k] for k in ("x", "y", "yaw", "width", "length")} for o in obstacles],
                    proof=dict(cohort=batch["cohort"], assessment=batch["assessment_sha256"],
                               freeze=batch["freeze_sha256"], comparison=pair["evidence"]))


def read_window(cat, ident):
    ensure(token(ident), "运行号无效")
    ensure(_BUSY.acquire(blocking=False), "另一条同窗观测正在核验，请稍后重试")
    try:
        from .archive import FinalCatalog
        ensure(getattr(cat, "freeze", {}).get("acceptance") is True, "只允许核验正式批次")
        if isinstance(cat, FinalCatalog):
            # Preserve the desktop's pre-opened identity before and after a fresh
            # ledger scan. Never treat a changed snapshot as the selected report.
            cat.get(ident)
            result = _read(cat.inner, ident)
            cat.get(ident)
            return result
        return _read(cat, ident)
    except (AttributeError, IndexError, ImportError, ArithmeticError) as exc:
        raise ValueError("同窗工具或实录证据不完整") from exc
    except BlockingIOError as exc:
        raise ValueError("采集或写入期间不开放同窗复算") from exc
    finally:
        _BUSY.release()
