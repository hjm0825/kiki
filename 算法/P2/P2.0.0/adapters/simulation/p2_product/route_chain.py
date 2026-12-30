"""Archived GP versions must follow a continuous chain of authorized NAV handoffs."""
import math
from itertools import groupby

from .rebind_audit import verify, _same


def require(value, reason):
    if not value:
        raise ValueError(reason)


def _finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def route_proof(previous, frame, target):
    """Only a fully committed path may replace the currently displayed GP polyline."""
    p = frame["p2"]
    decision = p["decision"]
    route = decision["route"]
    h, samples = route["header"], route["samples"]
    summary = decision["summary"]
    proposal = previous["p2"]["decision"]["product"]["reroute"]["candidate"]
    owner = target["task"]
    moment = frame["sim_ms"]
    require(_same(h["context"], target) and h["instance"] == owner and h["source"] == "gp"
            and type(h["version"]) is int and h["version"] == 1
            and type(h["sequence"]) is int and h["sequence"] == target["route"]
            and type(h["stamp_ms"]) is int and type(h["expires_ms"]) is int
            and 0 <= h["stamp_ms"] < moment < h["expires_ms"]
            and h["stamp_ms"] % 50 == 0 and h["stamp_ms"] <= previous["sim_ms"],
            "GP 改路来源、时间或版本不符")
    require(len(samples) >= 2 and route["edges"] == proposal["edges"] == p["gp"]["edges"]
            and [k for k, _ in groupby(x["edge"] for x in samples)] == route["edges"]
            and _finite(summary["distance_m"]) and _finite(summary["duration_s"]) and summary["duration_s"] > 0
            and summary["distance_m"] == proposal["distance_m"] == samples[-1]["s"]
            and summary["duration_s"] == proposal["duration_s"] and samples[0]["s"] == 0.
            and all(_finite(a["s"]) and a["s"] < b["s"] for a, b in zip(samples, samples[1:]))
            and _finite(samples[-1]["s"]) and _same(samples[-1]["pose"], route["goal"])
            and all(_finite(pt["pose"][axis]) for pt in samples for axis in ("x", "y", "yaw")),
            "GP 改路几何、候选摘要或目标不符")
    return dict(ms=moment, context=target, route=route, digest=summary["digest"])


def trace(frames, manifest):
    """Rebuild S08 route history. Never infer a change from final route numbers."""
    initial = manifest["p2_context"]
    case = manifest["condition"]
    context = initial
    previous = None
    chain = []
    n = 0
    for frame in frames:
        tick = frame["sim_ms"]
        p = frame["p2"]
        require(type(tick) is int and tick == 50*n and p["case_id"] == case["case_id"],
                "改路录制存在断帧或跨场景")
        target = verify(previous, frame, context, case)
        if target is not None:
            chain.append(route_proof(previous, frame, target))
            context = target
        require(_same(p["context"], context) and
                _same(p["decision"]["permission"]["context"], context), "未授权的路线或执行上下文变化")
        if chain:
            gp = p["gp"]
            require(gp["ok"] is True and _same(gp["route_rev"], context["route"])
                    and gp["edges"] == chain[-1]["route"]["edges"], "移交后 GP 仍指向其他路线")
        previous = frame
        n += 1
    require(n == manifest["frame_count"] and n > 0 and (n-1)*50 == manifest["last_ms"],
            "路线交接档案时长不完整")
    return tuple(chain)


def active(chain, context, ms):
    selected = next((s for s in reversed(chain) if s["ms"] <= ms), None)
    if selected is None:
        return None
    require(_same(selected["context"], context), "定位时刻不属于本次已提交路线")
    return selected["route"]
