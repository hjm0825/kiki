"""Reconcile a pinned campaign set without running a vehicle or modifying any recording.

Run from the repository root. The manifest and CSV digests are part of each
candidate's own evidence. Interrupted or unqualified campaigns stay in their
own partition. By default this program verifies the CSV files byte for byte.
"""
import argparse
import csv
from collections import Counter
from pathlib import Path
import hashlib
import io
import json
import math
import re


ROOT = Path.cwd().resolve()
HOME = Path.home()
PROOF = ROOT / "openspec/changes/implement-p2-product/evidence"


def check(ok, where):
    if not ok:
        raise ValueError(str(where))


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verified_file(parent, name, expected=None):
    path = parent / name
    check(not Path(name).is_absolute() and not path.is_symlink()
          and path.resolve(strict=True).is_relative_to(parent.resolve(strict=True))
          and path.is_file(), path)
    if expected is not None:
        check(sha(path) == expected, path)
    return path


def digest(obj):
    data = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def ui_proof(path, rows, required):
    seen = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        rid = e["run_id"]
        check(rid not in seen and rid in rows and e["historical"] is False, rid)
        r = rows[rid]
        check(r["complete"] and e["case_id"] == r["case_id"] and e["repeat"] == r["repeat"], rid)
        ent = e["entries"]
        check(set(ent) == {"report", "playlist"}, rid)
        for name, entry in ent.items():
            v = entry["view"]
            check(entry["initial_ms"] == entry["at_ms"] == v["t"] == r["focus_ms"]
                  and v["run_id"] == rid and v["status"] == "ok" and v["visible"] is True
                  and type(v["error_m"]) in (float, int) and 0 <= v["error_m"] <= 1e-6,
                  (rid, name, "原生定位"))
        a, b = ent["report"], ent["playlist"]
        lanes = a.get("lanes")
        check(lanes == b.get("lanes"), (rid, "双入口轨道不符"))
        if lanes is not None or required:
            check(lanes and len(lanes) == len({t["label"] for t in lanes}) == 7, (rid, "七轨"))
        seen[rid] = a["initial_ms"], b["initial_ms"], len(lanes) if lanes else None
    check(set(seen) == {k for k, r in rows.items() if r["complete"]}, path)
    return seen


def verify_record(state, r, p, versions):
    rid = r["run_id"]
    folder = state / "runs" / rid
    check(re.fullmatch(r"[a-f0-9]{32}", rid) and not folder.is_symlink()
          and folder.resolve(strict=True).is_relative_to(state.resolve()), rid)
    check(p["archive_sha256"] == digest(r["archive"]), (rid, "原件摘要"))
    for path, fingerprint in r["archive"].items():
        verified_file(folder, path, fingerprint)
    if "permit_sha256" in r:
        verified_file(folder, "permits.json", r["permit_sha256"])
    manifest = read(folder / "manifest.json")
    check(manifest["frame_count"] == p["frames"] == r["frames"] and manifest["outcome"] == r["outcome"]
          and manifest["p2_context"]["task"] == rid and manifest["condition"]["slot"] == r["slot"]
          and manifest["condition"]["cid"] == r["cid"] and manifest["condition"]["rep"] == r["repeat"]
          and all(versions[k] == manifest["binding"][k]["identity"] for k in ("planning", "control")),
          (rid, "封存输入"))
    check(p["raw_metrics"] == r["metrics"]["metrics"] and len(p["raw_metrics"]) == 33
          and p["focus_ms"] == r["focus_ms"] and p["safety"] == r["safety"], (rid, "测量"))
    check(not r["passed"] or (r["safety"]["known"] and not r["safety"]["observed"]
          and r["audit"]["ok"] and not r["findings"] and r["verdict"] == "符合"), (rid, "通过判据"))


def values(key, pair, r, section):
    p, old = pair["p2"], pair.get("p1") or {}
    window = pair.get("window") or {}
    baseline = old.get("raw_metrics") or {}
    controls = r["metrics"].get("supplementary", {}).get("point_to_point_budget") or {}
    for k, v in sorted(p["raw_metrics"].items()):
        metric = pair["metrics"].get(k) or {}
        previous = baseline.get(k) or {}
        first, second = (metric.get(a, {}).get("value") for a in ("p1", "p2"))
        delta = metric.get("delta")
        raw = controls.get("raw", {}).get(k, {})
        if metric:
            check(window and pair["status"] == "同窗观测" and not p["supplement"] and
                  p["cid"] == old["cid"] and old["repeat"] == r["repeat"] and old["slot"] == r["slot"],
                  (key, r["slot"], "同窗身份"))
        if delta is not None:
            check(math.isclose(second - first, delta, rel_tol=1e-12, abs_tol=1e-12),
                  (key, r["slot"], k, "同窗差值"))
        yield [key, r["slot"], p["supplement"], r["repeat"], p["clause"], r["cid"], r["run_id"],
               r["verdict"], v["dimension"], k, v["unit"], v["limit"], v["direction"],
               v["tolerance"], v["value"], v["verdict"], v["reason"], v["ms"], v["samples"],
               v["method"], old.get("run_id"), old.get("algorithm"), previous.get("value"),
               (old.get("verdicts") or {}).get(k), previous.get("method"), window.get("p1_start_ms"),
               window.get("p2_start_ms"), window.get("duration_ms"), first, second, delta,
               metric.get("comparison"), pair["reason"], section, raw.get("value"), raw.get("verdict"),
               controls.get("scope") if raw else None]


HEADERS = {
    "batches": "批次,同版摘要,S 原生批次目录,冻结 SHA-256,验收 SHA-256,回放记录,回放 SHA-256,P1 对照,对照 SHA-256,排入,派发,完整,符合,总帧,成功入口,主机,来源,分册,主机采样,主机 SHA-256,问题",
    "runs": "批次,层,专项,位置,补充编号,重复,条款,P2 编号,原判,原因,帧数,末帧 ms,实测停稳,到达,安全违规,安全可核,主机独占可核,输入可核,报告定位 ms,列表定位 ms,原生轨道数,实录摘要,配对,配对原因,原生入口,分册,相邻控制回读对,回读核验,实录终态",
    "metrics": "批次,位置,补充编号,重复,条款,条件 SHA-256,P2 编号,原判,维度,指标,单位,原始门限,方向,允许波动,P2 全程实测,P2 项判定,判据或原因,P2 帧时刻 ms,P2 样本数,P2 口径,P1 编号,P1 原判,P1 全程实测,P1 项判定,P1 口径,同窗 P1 起时 ms,同窗 P2 起时 ms,共同观察 ms,同窗 P1,同窗 P2,同窗差值 P2-P1,同窗比较,限制,分册,通用预算原值,通用预算原结果,适用范围",
}


def reconcile(registry):
    candidate_file = verified_file(HOME, registry["candidate"], registry["candidate_sha256"])
    build = candidate_file.parent
    candidate = read(candidate_file)
    verified_file(build, "build.log", candidate["log"])
    verified_file(build, "sdk/adapters/simulation/p2_sim", candidate["program"])
    for file, fingerprint in candidate["sources"].items():
        verified_file(build / "source", file, fingerprint)
    for file, fingerprint in candidate["interfaces"].items():
        verified_file(build / "control/install", file, fingerprint)
    result = {k: [h.split(",")] for k, h in HEADERS.items()}
    candidates, ids, positions, batches = set(), set(), set(), set()
    for entry in registry["items"]:
        key = entry["key"]
        qfile = verified_file(HOME, entry["pairs"], entry["pairs_sha256"])
        ufile = verified_file(HOME, entry["ui"], entry["ui_sha256"])
        q = read(qfile)
        b, = q["batches"]
        group = b["campaign"]
        check(re.fullmatch(r"p2-product-batch-[a-z0-9_]{8}", group)
              and group not in batches and key not in candidates and group == entry["campaign"], key)
        candidates.add(key)
        batches.add(group)
        state = ROOT / "S/runs" / group
        check(not state.is_symlink() and state.resolve(strict=True).is_relative_to(ROOT / "S/runs"), key)
        report = read(verified_file(state, "assessment.json", b["assessment_sha256"]))
        frozen = read(verified_file(state, "freeze.json", b["freeze_sha256"]))
        check(report["acceptance"] and frozen["acceptance"] and report["campaign"] == group
              and q["cohort"] == b["cohort"] == registry["cohort"]
              and report["freeze_sha256"] == b["freeze_sha256"]
              and frozen["versions"]["planning"] == b["planning"]
              and frozen["versions"]["control"]["version"] == "C1.0.0"
              and frozen["step_ms"] == 50, key)
        v = frozen["versions"]
        check(digest({k: x for k, x in frozen.items() if k not in ("cases", "supplement")}) == q["cohort"]
              and frozen.get("supplement") == b["supplement"]
              and v["build_record"] == digest(candidate) and v["sources"] == candidate["sources"]
              and v["planning"]["source_sha256"] == digest(v["sources"])
              and v["planning"]["build_sha256"] == candidate["program"]
              and frozen["gates"]["scope"] == "Q28-R1" and frozen["gates"]["zero_safety_violations"] is True
              and frozen["gates"]["exact_replay_required"] is True, (key, "候选版本及批准门槛"))
        host, source = report["host"], report["source"]
        if report["dispatch_sha256"]:
            verified_file(state, "dispatch.jsonl", report["dispatch_sha256"])
        if host.get("sha256"):
            verified_file(state, "host.jsonl", host["sha256"])
        qualified = host["ok"] and source["ok"]
        check(b["host_ok"] == host["ok"] and qualified == entry["qualified"], key)
        section = ("补充专项" if b["supplement"] else "原位") if qualified else "异常附录"
        t = report["totals"]
        rows = {r["run_id"]: r for r in report["runs"]}
        pairs = {a["slot"]: a for a in q["pairs"]}
        check(t["scheduled"] == b["scheduled"] == len(pairs) == len(q["pairs"])
              and len(rows) == len(report["runs"]) == t["dispatched"]
              and t["complete"] == sum(r["complete"] for r in rows.values())
              and t["passed"] == sum(r["passed"] for r in rows.values()), key)
        seen = ui_proof(ufile, rows, qualified)
        frames = sum(r.get("frames", 0) for r in rows.values())
        result["batches"].append([key, q["cohort"], state.relative_to(ROOT), b["freeze_sha256"],
          b["assessment_sha256"], entry["ui"], entry["ui_sha256"], entry["pairs"], entry["pairs_sha256"],
          t["scheduled"], t["dispatched"], t["complete"], t["passed"], frames, 2 * len(seen), host["ok"],
          source["ok"], section, host.get("observations"), host.get("sha256"), "，".join(host.get("issues", []))])
        for slot, pair in sorted(pairs.items()):
            p = pair["p2"]
            rid = p.get("run_id")
            check(p["slot"] == slot and p["campaign"] == group and p["scheduled"], key)
            case, = [c for c in frozen["cases"] if c["slot"] == slot]
            check(p["cid"] == case["cid"] and p["case_id"] == case["case_id"]
                  and p["repeat"] == case["rep"] and p["supplement"] == case.get("supplement")
                  and p["layer"] == case["layer"], (key, slot, "条件身份"))
            unique = p["supplement"], slot
            if qualified:
                check(unique not in positions, (key, unique))
                positions.add(unique)
            if rid is None:
                check(not p["complete"] and not p["passed"] and
                      slot in {u["slot"] for u in report["unrun"]}, key)
                r = p
            else:
                check(rid in rows and rid not in ids, (key, slot))
                ids.add(rid)
                r = rows[rid]
                check(all(r[k] == p[k] for k in ("slot", "cid", "supplement", "repeat", "verdict",
                      "reason", "complete", "passed", "category", "case_id", "layer")), (key, slot))
            if r["complete"]:
                verify_record(state, r, p, frozen["versions"])
                result["metrics"].extend(values(key, pair, r, section))
            else:
                check(not p["passed"] and not p.get("raw_metrics") and rid not in seen, (key, slot))
            safety, audit, end = r.get("safety") or {}, r.get("audit") or {}, r.get("outcome") or {}
            result["runs"].append([key, p["layer"], p["category"], slot, p["supplement"], p["repeat"],
              p["clause"], rid, p["verdict"], p["reason"], r.get("frames"), r.get("last_ms"),
              end.get("measured_stop"), end.get("arrived"), safety.get("observed"), safety.get("known"),
              host["ok"], source["ok"], *seen.get(rid, (None, None, None)), p.get("archive_sha256"),
              pair["status"], pair["reason"], b["open_command"] if rid in seen else None, section,
              audit.get("applied_pairs"), audit.get("ok"), end.get("status")])
    return result


def render(tables):
    output = {}
    for name, rows in tables.items():
        check(all(len(r) == len(rows[0]) for r in rows), (name, "列数"))
        content = io.StringIO(newline="")
        csv.writer(content, lineterminator="\n").writerows(rows)
        output[name] = content.getvalue().encode("utf-8")
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", help="本目录证据前缀，例如 candidate-d")
    p.add_argument("--new", action="store_true", help="只生成尚不存在的新表，不替换任何文件")
    args = p.parse_args()
    check(re.fullmatch(r"candidate-[a-z][a-z0-9-]*", args.name), args.name)
    registry = read(verified_file(PROOF, args.name + "-sources.json"))
    tables = reconcile(registry)
    data = {PROOF / (args.name + "-" + k + ".csv"): v for k, v in render(tables).items()}
    if args.new:
        check(not any(f.exists() or f.is_symlink() for f in data), "目标已存在")
        for f, v in data.items():
            with f.open("xb") as handle:
                handle.write(v)
    for f, v in data.items():
        check(not f.is_symlink() and f.read_bytes() == v, f)
        print(f.name, sha(f))
    print("各分册原判", dict(Counter((r[25], r[8]) for r in tables["runs"][1:])))
    print("同窗差值", dict(Counter(r[8] for r in tables["metrics"][1:] if r[30] is not None)))


if __name__ == "__main__":
    main()
