"""Additional Q27.9 stimulus. The original one-second request remains unchanged."""
from .scenarios import STEP

AFTER_STOP = "Q27.9-after-stop-v1"


def allow_attempt(case, ms, frame, previous):
    if not case.get("supplement"):
        return True
    if case["supplement"] != AFTER_STOP:
        raise ValueError("未登记的旧轨迹补充测试")
    receipt = frame.get("execution_receipt") or {}
    h = receipt.get("header") or {}
    p = (previous or {}).get("permission") or {}
    return bool(p.get("phase") == "held" and p.get("move") is False and
                not previous.get("trajectory") and frame["speed"] == 0 and
                receipt.get("accepted") is True and receipt.get("stopped") is True and
                receipt.get("grant") == p.get("grant") and p.get("grant") and
                h.get("context") == p.get("context") and h.get("context") and
                h.get("source") == "c1" and h.get("stamp_ms") == ms - STEP and
                ms < h.get("expires_ms", 0))
