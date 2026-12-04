"""RPO/RTO verdicts from a client ledger: only acknowledged writes count as lost."""
import math
import statistics
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Ack:
    id: int
    t_send: float
    t_ack: float
    server_id: str


@dataclass(frozen=True)
class Err:
    id: int
    t: float
    kind: str  # "unknown" = commit outcome not observed, "refused" = server rejected


def analyze(acks: list[Ack], errors: list[Err], db_ids: set[int], t_fail: float, new_server: str, steady_window_s: int = 60) -> dict:
    after = sorted((a for a in acks if a.t_ack > t_fail), key=lambda a: a.t_ack)
    before = [a.t_ack for a in acks if a.t_ack <= t_fail]
    last_before = max(before) if before else t_fail
    first_new = next((a.t_ack for a in after if a.server_id == new_server), None)
    buckets = Counter(math.floor(a.t_ack) for a in after)
    tps_recover = None
    if buckets:
        lo, hi = math.floor(t_fail), max(buckets)
        series = [(s, buckets.get(s, 0)) for s in range(lo, hi + 1)]
        steady = statistics.median(c for _, c in series[-steady_window_s:])
        tps_recover = next((float(s - lo) for s, c in series if c >= 0.9 * steady), None)
    return {
        "lost_acked": sorted(a.id for a in acks if a.id not in db_ids),
        "unknown": sum(1 for e in errors if e.kind == "unknown"),
        "split_writes": sum(1 for a in after if a.server_id != new_server),
        "write_gap_s": round(after[0].t_ack - last_before, 3) if after else None,
        "first_ack_after_s": round(first_new - t_fail, 3) if first_new is not None else None,
        "tps_recover_s": tps_recover,
    }


def find_t_fail(ack_times: list[float], t_inject: float, gap_s: float = 0.5) -> float:
    """Last ack before the first write gap longer than gap_s at or after the injection."""
    ts = sorted(t for t in ack_times if t >= t_inject - 2 * gap_s)
    for a, b in zip(ts, ts[1:]):
        if a >= t_inject - gap_s and b - a > gap_s:
            return a
    before = [t for t in ack_times if t <= t_inject]
    if not before:
        raise ValueError("no acks before injection: the probe was not healthy, discard this run")
    return max(before)
